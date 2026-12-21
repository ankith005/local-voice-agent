import json
import sqlite3

from agent import projects


def make_project(folder, scripts=None, lock=None, git_remote=None, commit=None):
    folder.mkdir(parents=True, exist_ok=True)
    if scripts is not None:
        (folder / "package.json").write_text(json.dumps({"scripts": scripts}), encoding="utf-8")
    if lock:
        (folder / lock).write_text("", encoding="utf-8")
    if git_remote or commit:
        git = folder / ".git"
        (git / "logs").mkdir(parents=True)
        (git / "config").write_text(f'[core]\n\tbare = false\n[remote "origin"]\n\turl = {git_remote}\n', encoding="utf-8")
        if commit:
            stamp, message = commit
            (git / "logs" / "HEAD").write_text(
                f"0000 1111 Me <me@x> {stamp - 999} +0530\tcommit (initial): First\n"
                f"1111 2222 Me <me@x> {stamp} +0530\t{message}\n", encoding="utf-8")
    return folder


def everything(path):
    return True


def test_node_project_commands(tmp_path):
    app = make_project(tmp_path / "ui", scripts={"build": "vite build", "dev": "vite", "start": "node ."})
    assert projects.detect(app, everything) == {"type": "Node", "commands": ["npm run dev", "npm start"], "git": None}
    pnpm = make_project(tmp_path / "api", scripts={"dev": "x"}, lock="pnpm-lock.yaml")
    assert projects.detect(pnpm, everything)["commands"] == ["pnpm run dev"]


def test_other_project_types(tmp_path):
    (tmp_path / "dj").mkdir()
    (tmp_path / "dj" / "manage.py").write_text("", encoding="utf-8")
    assert projects.detect(tmp_path / "dj", everything)["commands"] == ["python manage.py runserver"]
    (tmp_path / "plain").mkdir()
    assert projects.detect(tmp_path / "plain", everything) == {"type": None, "commands": [], "git": None}


def test_only_reads_allowed_files(tmp_path):
    app = make_project(tmp_path / "ui", scripts={"dev": "vite"}, git_remote="git@github.com:me/ui.git")
    info = projects.detect(app, lambda path: path.name == "package.json")
    assert info["commands"] == ["npm run dev"] and info["git"] is None   # .git wasn't allowed


def test_git_info(tmp_path):
    app = make_project(tmp_path / "ui", git_remote="git@github.com:ankith005/local-voice-agent.git",
                       commit=(1_000_000, "commit: Phase 1: text agent"))
    info = projects.git_info(app / ".git", now=1_000_000 + 2 * 3600 + 5)
    assert info == {"url": "https://github.com/ankith005/local-voice-agent", "host": "github.com",
                    "last_commit": {"ago": "2 hours ago", "message": "Phase 1: text agent"}}


def test_web_url():
    assert projects.web_url("https://github.com/me/repo.git") == "https://github.com/me/repo"
    assert projects.web_url("https://token@gitlab.com/team/app") == "https://gitlab.com/team/app"
    assert projects.web_url("ssh://git@bitbucket.org/me/x.git") == "https://bitbucket.org/me/x"
    assert projects.web_url("") is None


def test_find_folders_by_name(tmp_path):
    (tmp_path / "Android" / "loadkom" / "webApp" / "ui-console").mkdir(parents=True)
    (tmp_path / "Android" / "loadkom" / "backend").mkdir(parents=True)
    (tmp_path / "Android" / "loadkom" / "node_modules" / "backend").mkdir(parents=True)  # skipped
    found = projects.find_folders("ui console", [tmp_path])
    assert found == [tmp_path / "Android" / "loadkom" / "webApp" / "ui-console"]
    assert projects.find_folders("backend", [tmp_path]) == [tmp_path / "Android" / "loadkom" / "backend"]
    assert projects.find_folders("nothing here", [tmp_path]) == []


def test_vscode_recent_folders(tmp_path):
    db = tmp_path / "state.vscdb"
    entries = {"entries": [{"folderUri": "file:///p%3A/Personal%20project/local-voice-agent"},
                           {"fileUri": "file:///c%3A/notes.txt"},
                           {"folderUri": "file:///home/me/app"}]}
    with sqlite3.connect(db) as con:
        con.execute("CREATE TABLE ItemTable (key TEXT, value TEXT)")
        con.execute("INSERT INTO ItemTable VALUES ('history.recentlyOpenedPathsList', ?)", (json.dumps(entries),))
    con.close()
    folders = projects.vscode_recent_folders(db)
    assert [str(f).replace("\\", "/") for f in folders] == ["p:/Personal project/local-voice-agent", "/home/me/app"]


def test_exact_names_beat_fuzzy_ones(tmp_path):
    (tmp_path / "a" / "backend").mkdir(parents=True)
    (tmp_path / "b" / "backends").mkdir(parents=True)
    assert projects.find_folders("backend", [tmp_path]) == [tmp_path / "a" / "backend"]
