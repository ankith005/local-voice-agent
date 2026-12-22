"""The "set up work" conversation, with scripted answers."""
import json

import pytest
import yaml

from agent.actions import Tools
from agent.fastpath import match
from tests.test_adding import RecordingSystem
from tests.test_projects import make_project


SCRIPTS = []


class Script:
    """Answers questions in order: confirm -> bool, ask -> str, choose -> index.
    Every answer must be used: leftovers mean the conversation went differently than expected."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.questions = []
        SCRIPTS.append(self)

    def _next(self, question):
        self.questions.append(question)
        return self.answers.pop(0)

    def confirm(self, q):
        return self._next(q)

    def ask(self, q):
        return self._next(q)

    def choose(self, q, options):
        return self._next((q, options))


@pytest.fixture(autouse=True)
def every_answer_used():
    SCRIPTS.clear()
    yield
    for script in SCRIPTS:
        assert not script.answers, f"unused answers {script.answers}; questions were {script.questions}"


def make(settings, tmp_path, script):
    settings["modes"] = {}
    system = RecordingSystem()
    tools = Tools(settings, system=system, confirm=script.confirm, ask=script.ask, choose=script.choose, root=tmp_path)
    return tools, system


def test_start_work_with_no_setup_builds_one(settings, tmp_path):
    projects_dir = tmp_path / "code"
    ui = make_project(projects_dir / "loadkom" / "ui-console", scripts={"dev": "vite", "start": "node ."},
                      git_remote="git@github.com:me/ui-console.git", commit=(1_700_000_000, "commit: Fix login"))
    api = make_project(projects_dir / "loadkom" / "backend", scripts={"start": "node server.js"})
    script = Script(
        True,                       # I don't have a Work setup yet. Set one up?
        "ui console",               # Which project folder? (a name)
        str(projects_dir),          # Couldn't find it in allowed folders: which folder are your projects in?
        True,                       # May I look inside that folder? (to search)
        True,                       # Found …/ui-console. Is that it?
                                    # (no "May I look inside ui-console?": its parent folder is allowed)
        0,                          # How should ui-console start? -> npm run dev
        True,                       # Open in VS Code too?
        2,                          # It's on github.com … Also: Both
        str(api),                   # Add another project? (a typed path)
        1,                          # How should backend start? -> Type a different command  (options: npm start, type, open)
        "npm run start:dev",        # the command
        False,                      # VS Code? no
        "",                         # Add another project? -> done
        "claude, notion.so",        # Anything else to open?
        True,                       # Saved. Start it now?
    )
    tools, system = make(settings, tmp_path, script)
    result = tools.call("run_mode", {"mode": "work"})

    assert result.ok and result.text == "Saved your Work setup with ui-console, backend. Starting it."
    assert not script.answers, script.questions
    ui_question = script.questions[5]
    assert ui_question == ("It's a Node project. How should ui-console start?",
                           ["npm run dev", "npm start", "Type a different command", "Just open the folder"])
    git_question = script.questions[7][0]
    assert git_question.startswith("It's on github.com (last commit ") and '"Fix login"' in git_question

    assert system.done == [
        ("terminal", f"{ui} > git status & npm run dev"),
        ("run", f'code "{ui}"'),
        ("open", "https://github.com/me/ui-console"),
        ("terminal", f"{api} > npm run start:dev"),
        ("open", "https://claude.ai"),
        ("open", "https://notion.so"),
    ]
    saved = yaml.safe_load((tmp_path / "added.local.yaml").read_text(encoding="utf-8"))
    assert saved["modes"]["Work"]["steps"][0] == {"project": str(ui), "title": "ui-console", "command": "npm run dev",
                                                  "editor": True, "git_status": True}
    perms = (tmp_path / "permissions.local.yaml").read_text(encoding="utf-8")
    assert str(projects_dir) in perms                                 # the user allowed this folder

    # Next time: no questions, it just runs.
    again = Script()
    tools2, system2 = make(settings, tmp_path, again)
    tools2.settings["modes"] = saved["modes"]
    assert tools2.call("run_mode", {"mode": "Work"}).text == "Starting Work."
    assert again.questions == [] and system2.done == system.done


def test_refusing_the_folder_reads_only_the_named_files(settings, tmp_path):
    app = make_project(tmp_path / "app", scripts={"dev": "vite"}, git_remote="https://github.com/me/app.git")
    script = Script(str(app), False, "package.json", 0, False, "", "", False)
    tools, system = make(settings, tmp_path, script)
    result = tools.call("setup_mode", {"name": "study"})
    assert result.text.startswith("Saved your Study setup with app.")
    assert script.questions[1].startswith(f"It stays on this PC. May I look inside {app},")   # typing the path isn't enough
    assert "Which files or folders inside" in script.questions[2]
    assert not any("git" in str(q).lower() for q in script.questions[3:])   # .git wasn't allowed: no git question


def test_declining_or_adding_nothing(settings, tmp_path):
    tools, system = make(settings, tmp_path, Script(False))
    assert not tools.call("run_mode", {"mode": "work"}).ok
    tools, system = make(settings, tmp_path, Script("", ""))
    assert tools.call("setup_mode", {"name": "work"}).text == "Nothing added, so no Work setup yet."
    assert system.done == []


def test_unknown_project_type_asks_for_the_command(settings, tmp_path):
    folder = tmp_path / "scripts"
    folder.mkdir()
    script = Script(str(folder), True, "python run.py", True, "", "", False)
    tools, system = make(settings, tmp_path, script)
    tools.call("setup_mode", {"name": "work"})
    assert script.questions[2].startswith("How do you start scripts?")
    saved = json.dumps(yaml.safe_load((tmp_path / "added.local.yaml").read_text(encoding="utf-8")))
    assert "python run.py" in saved


def test_setup_phrases(settings):
    assert match("set up work", settings) == ("setup_mode", {"name": "work"})
    assert match("setup my study mode", settings) == ("setup_mode", {"name": "study"})
    assert match("configure work setup please", settings) == ("setup_mode", {"name": "work"})


def test_finds_projects_in_vscode_recent_folders(settings, tmp_path):
    import sqlite3
    app = make_project(tmp_path / "somewhere" / "ui-console", scripts={"dev": "vite"})
    db = tmp_path / "state.vscdb"
    with sqlite3.connect(db) as con:
        con.execute("CREATE TABLE ItemTable (key TEXT, value TEXT)")
        con.execute("INSERT INTO ItemTable VALUES ('history.recentlyOpenedPathsList', ?)",
                    (json.dumps({"entries": [{"folderUri": app.as_uri()}]}),))
    con.close()
    settings["agent"]["vscode_state"] = str(db)
    script = Script("ui console", True, True, True, 0, False, "", "", False)
    tools, _ = make(settings, tmp_path, script)
    assert tools.call("setup_mode", {"name": "work"}).text.startswith("Saved your Work setup with ui-console.")
    assert "VS Code's list of recently opened folders" in script.questions[1]   # asked before reading it
    assert script.questions[2] == f"Found {app}. Is that it?"


def _vscode_db(tmp_path, folders):
    import sqlite3
    db = tmp_path / "state.vscdb"
    with sqlite3.connect(db) as con:
        con.execute("CREATE TABLE ItemTable (key TEXT, value TEXT)")
        con.execute("INSERT INTO ItemTable VALUES ('history.recentlyOpenedPathsList', ?)",
                    (json.dumps({"entries": [{"folderUri": f.as_uri()} for f in folders]}),))
    con.close()
    return db


def test_searches_inside_recent_vscode_folders(settings, tmp_path):
    loadkom = tmp_path / "Android" / "loadkom"
    app = make_project(loadkom / "webApp" / "ui-console", scripts={"dev": "vite"})
    settings["agent"]["vscode_state"] = str(_vscode_db(tmp_path, [loadkom]))   # the parent was opened, not ui-console
    notes = []
    script = Script("ui-console", True, True, True, 0, False, "", "", False)
    tools, _ = make(settings, tmp_path, script)
    tools.inform = notes.append
    assert tools.call("setup_mode", {"name": "work"}).text.startswith("Saved your Work setup with ui-console.")
    assert notes == ["'ui-console' isn't one of the 1 folders you opened recently in VS Code."]
    assert script.questions[2] == "It stays on this PC. May I search inside those 1 recent folders for 'ui-console'?"
    assert script.questions[3] == f"Found {app}. Is that it?"


def test_natural_answer_for_where_to_search(settings, tmp_path):
    app = make_project(tmp_path / "code" / "ui-console", scripts={"dev": "vite"})
    script = Script("ui-console",                          # which project?
                    f"search in {tmp_path / 'code'}",      # where are your projects? (a sentence, not a path)
                    True,                                  # may I look inside …/code?
                    True,                                  # found …/ui-console, is that it?
                    0, False, "", "", False)               # npm run dev, no VS Code, no more, no extras, don't start
    tools, _ = make(settings, tmp_path, script)
    assert tools.call("setup_mode", {"name": "work"}).text.startswith("Saved your Work setup with ui-console.")
    assert not script.answers                                         # every answer used, none left over
    assert script.questions[2].startswith(f"It stays on this PC. May I look inside {tmp_path / 'code'},")
    assert tools.settings["modes"]["Work"]["steps"][0]["command"] == "npm run dev"


def test_replay_search_p_session(settings, tmp_path, monkeypatch):
    """The real session: 'search P:' then 'search backend'. tmp/P stands in for drive P:."""
    drive = tmp_path / "P"
    ui = make_project(drive / "Android" / "loadkom" / "webApp" / "ui-console", scripts={"dev": "vite"})
    api = make_project(drive / "Android" / "loadkom" / "backend", scripts={"dev": "x", "start": "node ."})
    (drive / "Android" / "node_modules BE" / "rc").mkdir(parents=True)      # the odd folder that matched before
    monkeypatch.setattr(Tools, "_too_broad", staticmethod(lambda folder: folder == drive))

    script = Script(
        True,                   # I don't have a Work setup yet. Set one up now?
        f"search {drive}",      # Which project folder?  (only a place)
        "ui-console",           # What's the project folder called? I'll look for it in P:
        True,                   # May I look inside P:? (to search it)
        True,                   # Found …/ui-console. Is that it?
        0, False,               # npm run dev, no VS Code
        "search backend",       # Add another project?  ("search" isn't part of the name)
        True,                   # Found …/backend. Is that it?   (P: is allowed now, searched first)
        1, True,                # npm start, VS Code
        "", "", True,           # no more projects, no extras, start now
    )
    tools, system = make(settings, tmp_path, script)
    result = tools.call("run_mode", {"mode": "work"})
    assert result.text == "Saved your Work setup with ui-console, backend. Starting it."
    assert script.questions[2] == f"What's the project folder called? I'll look for it in {drive}."
    assert script.questions[8] == f"Found {api}. Is that it?"
    assert [s.get("project") for s in tools.settings["modes"]["Work"]["steps"]] == [str(ui), str(api)]


def test_a_whole_drive_is_never_a_project(settings, tmp_path, monkeypatch):
    drive = tmp_path / "P"
    app = make_project(drive / "code" / "app", scripts={"dev": "vite"})
    monkeypatch.setattr(Tools, "_too_broad", staticmethod(lambda folder: folder == drive))
    script = Script(str(drive), "app", True, True, 0, False, "", "", False)   # typed just "P:\"
    tools, _ = make(settings, tmp_path, script)
    tools.call("setup_mode", {"name": "work"})
    assert script.questions[1] == f"What's the project folder called? I'll look for it in {drive}."
    assert tools.settings["modes"]["Work"]["steps"][0]["project"] == str(app)



def test_browse_to_pick_a_folder(settings, tmp_path):
    drive = tmp_path / "P"
    ui = make_project(drive / "Android" / "loadkom" / "webApp" / "ui-console", scripts={"dev": "vite"})
    (drive / "Auto Run").mkdir()
    script = Script(
        f"list folders in {drive}",   # Which project folder?  -> browse
        True,                         # May I look inside P? (to list folders)
        1,                            # In P: [Use this folder, Android, Auto Run, Up, Type] -> Android
        1,                            # In Android: [Use, loadkom, Up, Type] -> loadkom
        1,                            # In loadkom: [Use, webApp, Up, Type] -> webApp
        1,                            # In webApp: [Use, ui-console, Up, Type] -> ui-console
        0,                            # In ui-console: Use this folder
        0, False, "", "", False,      # npm run dev, no VS Code, done, no extras, don't start
    )
    tools, _ = make(settings, tmp_path, script)
    tools.call("setup_mode", {"name": "work"})
    assert script.questions[2] == (f"In {drive}:", ["✓ Use this folder (P)", "Android", "Auto Run",
                                                     "⬆ Up one level", "Type a name instead"])
    assert tools.settings["modes"]["Work"]["steps"][0]["project"] == str(ui)


def test_container_folder_offers_to_browse_inside(settings, tmp_path):
    android = tmp_path / "Android"
    app = make_project(android / "loadkom" / "backend", scripts={"start": "node ."})
    script = Script(
        str(android),                 # a folder that only contains projects
        True,                         # May I look inside Android?
        0,                            # doesn't look like a project -> Browse inside it
        1, 1, 0,                      # loadkom -> backend -> Use this folder
        0, False, "", "", False,      # npm start, no VS Code, done, no extras, don't start
    )
    tools, _ = make(settings, tmp_path, script)
    tools.call("setup_mode", {"name": "work"})
    assert script.questions[2][0].startswith("Android doesn't look like a project")
    assert tools.settings["modes"]["Work"]["steps"][0]["project"] == str(app)


def test_vscode_reason_and_storage_json_fallback(tmp_path):
    from agent import projects
    broken = tmp_path / "state.vscdb"
    broken.write_text("not a database", encoding="utf-8")
    folders, why = projects.vscode_recent(broken)
    assert folders == [] and "DatabaseError" in why
    app = tmp_path / "code" / "app"
    app.mkdir(parents=True)
    (tmp_path / "storage.json").write_text(json.dumps({"profileAssociations": {"workspaces": {app.as_uri(): "x"}}}),
                                           encoding="utf-8")
    folders, why = projects.vscode_recent(broken)
    assert folders == [app] and why is None


def test_list_folders_in_this_drive_uses_the_allowed_place(settings, tmp_path):
    drive = tmp_path / "P"
    api = make_project(drive / "backend", scripts={"start": "node ."})
    script = Script("list folders in this drive", 1, 0, 0, False, "", "", False)
    tools, _ = make(settings, tmp_path, script)
    tools.permissions.grant(drive)                     # allowed earlier in the session
    tools.call("setup_mode", {"name": "work"})
    assert script.questions[1][0] == f"In {drive}:"   # no new permission question, starts in P
    assert tools.settings["modes"]["Work"]["steps"][0]["project"] == str(api)
