"""Going through folders by conversation: open, look inside, drill down, open a file."""
from agent.actions import DryRunSystem, Tools
from agent.core import Agent
from tests.test_setup_mode import Script


def make_drive(tmp_path):
    drive = tmp_path / "P"
    ui = drive / "Android" / "loadkom" / "webApp" / "ui-console"
    ui.mkdir(parents=True)
    (ui / "package.json").write_text("{}", encoding="utf-8")
    (drive / "Android" / "loadkom" / "backend").mkdir()
    (drive / "Android" / "loadkom" / "README.md").write_text("hi", encoding="utf-8")
    (drive / "Android" / "App").mkdir()
    (drive / "Tools").mkdir()
    (drive / "Tools" / "setup.exe").write_text("x", encoding="utf-8")
    return drive


def make(settings, tmp_path, script):
    system = DryRunSystem(echo=False)
    tools = Tools(settings, system=system, confirm=script.confirm, ask=script.ask, choose=script.choose, root=tmp_path)
    return tools, system


def test_walk_down_to_a_file(settings, tmp_path):
    drive = make_drive(tmp_path)
    script = Script(
        1,          # Found P:\Android. What would you like? -> Look inside it here
        4,          # In Android: [Explorer, VS Code, Terminal, App\, loadkom\, Up] -> loadkom
        4,          # In loadkom: [Explorer, VS Code, Terminal, backend\, webApp\, README.md, Up] -> webApp
        3,          # In webApp: [Explorer, VS Code, Terminal, ui-console\, Up] -> ui-console
        3,          # In ui-console: [Explorer, VS Code, Terminal, package.json, Up] -> package.json
    )
    tools, system = make(settings, tmp_path, script)
    tools.permissions.grant(drive)
    result = tools.call("open_folder", {"path": "android"})
    assert script.questions[0] == (f"Found {drive / 'Android'}. What would you like?",
                                   ["Open it in File Explorer", "Look inside it here", "Open it in VS Code"])
    assert script.questions[2] == (f"In {drive / 'Android' / 'loadkom'}:",
                                   ["📂 Open this folder in File Explorer", "💻 Open this folder in VS Code",
                                    "🖥 Open a terminal here", "backend\\", "webApp\\", "README.md", "⬆ Up one level"])
    target = drive / "Android" / "loadkom" / "webApp" / "ui-console" / "package.json"
    assert result.text == f"Opening {target}."
    assert system.done == [("open", str(target))]


def test_stop_then_continue_with_in_that(settings, tmp_path):
    drive = make_drive(tmp_path)
    script = Script(1, None,   # look inside Android, then press Enter: stay there
                    0)         # "open loadkom in that": Found … What would you like? -> File Explorer
    tools, system = make(settings, tmp_path, script)
    tools.permissions.grant(drive)
    assert "I'm in" in tools.call("open_folder", {"path": "android"}).text
    assert tools.current_folder == drive / "Android"
    assert tools.call("open_folder", {"path": "loadkom", "inside": "that"}).ok
    assert system.done == [("open", str(drive / "Android" / "loadkom"))]


def test_typo_inside_the_current_folder(settings, tmp_path):
    drive = make_drive(tmp_path)
    script = Script(True, 0)   # Found …/webApp (a near match). Is that it? -> yes; then open in File Explorer
    tools, system = make(settings, tmp_path, script)
    tools.permissions.grant(drive)
    tools.current_folder = drive / "Android" / "loadkom"
    assert tools.call("open_folder", {"path": "WenApp", "inside": "that"}).ok
    assert system.done == [("open", str(drive / "Android" / "loadkom" / "webApp"))]


def test_parent_slash_child(settings, tmp_path):
    drive = make_drive(tmp_path)
    tools, system = make(settings, tmp_path, Script(0))
    tools.permissions.grant(drive)
    assert tools.call("open_folder", {"path": "Android/loadkom"}).ok
    assert system.done == [("open", str(drive / "Android" / "loadkom"))]
    listing = tools.call("list_folder", {"path": "android/loadkom"})
    assert listing.text == f"In {drive / 'Android' / 'loadkom'}: 2 folders: backend, webApp; 1 file: README.md."


def test_not_found_offers_ways_forward(settings, tmp_path):
    drive = make_drive(tmp_path)
    script = Script(0,    # I couldn't find 'website'. -> Look inside P:\Android and pick it from a list
                    4,    # In Android: [Explorer, VS Code, Terminal, App\, loadkom\, Up] -> loadkom
                    0)    # In loadkom -> Open this folder in File Explorer
    tools, system = make(settings, tmp_path, script)
    tools.permissions.grant(drive)
    tools.current_folder = drive / "Android"
    result = tools.call("open_folder", {"path": "website"})
    assert script.questions[0][0] == "I couldn't find 'website'. What would you like?"
    assert script.questions[0][1][0] == f"Look inside {drive / 'Android'} and pick it from a list"
    assert system.done == [("open", str(drive / "Android" / "loadkom"))] and result.ok


def test_programs_ask_before_running(settings, tmp_path):
    drive = make_drive(tmp_path)
    script = Script(1, 3, False, None)   # look inside Tools, pick setup.exe, "Run it?" no, then stop
    tools, system = make(settings, tmp_path, script)
    tools.permissions.grant(drive)
    tools.call("open_folder", {"path": "tools"})
    assert script.questions[2] == "setup.exe is a program. Run it?"
    assert system.done == []


def test_up_one_level(settings, tmp_path):
    drive = make_drive(tmp_path)
    script = Script(1, 3, 0)   # look inside backend: [Explorer, VS Code, Terminal, Up] -> Up; in loadkom -> Explorer
    tools, system = make(settings, tmp_path, script)
    tools.permissions.grant(drive)
    tools.call("open_folder", {"path": "backend"})          # backend: [Explorer, VS Code, Up]
    assert system.done == [("open", str(drive / "Android" / "loadkom"))]


def test_model_and_guardrail_allow_in_that(settings, tmp_path):
    from tests.test_agent import ScriptedOllama, tool_call
    drive = make_drive(tmp_path)
    tools, system = make(settings, tmp_path, Script(0))
    tools.permissions.grant(drive)
    tools.current_folder = drive / "Android"
    agent = Agent(settings, tools, ScriptedOllama(("", [tool_call("open_folder", path="loadkom", inside="that")])))
    agent.handle("could you please open loadkom in there")
    assert system.done == [("open", str(drive / "Android" / "loadkom"))]



def test_run_project_and_terminal_from_navigation(settings, tmp_path):
    import json
    drive = make_drive(tmp_path)
    ui = drive / "Android" / "loadkom" / "webApp" / "ui-console"
    (ui / "package.json").write_text(json.dumps({"scripts": {"dev": "vite", "start": "ng serve"}}), encoding="utf-8")
    script = Script(1, 3)   # look inside ui-console: [Explorer, VS Code, Terminal, Run npm run dev, Run npm start, …] -> npm run dev
    tools, system = make(settings, tmp_path, script)
    tools.permissions.grant(drive)
    result = tools.call("open_folder", {"path": "ui-console"})
    assert script.questions[1][1][:5] == ["📂 Open this folder in File Explorer", "💻 Open this folder in VS Code",
                                          "🖥 Open a terminal here", "▶ Run npm run dev", "▶ Run npm start"]
    assert result.text == "Running npm run dev in ui-console."
    assert system.done == [("terminal", f"{ui} > npm run dev")]


def test_run_this_and_terminal_here(settings, tmp_path):
    import json
    drive = make_drive(tmp_path)
    ui = drive / "Android" / "loadkom" / "webApp" / "ui-console"
    (ui / "package.json").write_text(json.dumps({"scripts": {"dev": "vite", "start": "ng serve"}}), encoding="utf-8")
    script = Script(1)   # two start commands: pick "npm start"
    tools, system = make(settings, tmp_path, script)
    tools.permissions.grant(drive)
    assert not tools.call("run_project", {"path": "this"}).ok          # nowhere yet
    tools.current_folder = ui                                           # after navigating there
    assert tools.call("run_project", {"path": "this"}).text == "Running npm start in ui-console."
    assert tools.call("open_terminal", {"path": "here"}).ok
    assert system.done == [("terminal", f"{ui} > npm start"), ("terminal", f"{ui} > ")]


def test_run_this_is_not_start_work(settings, tmp_path):
    from agent.fastpath import match
    from agent.__main__ import pick_by_words
    assert match("run this as this is node project", settings) == ("run_project", {"path": "this"})
    assert match("run terminal here", settings) == ("open_terminal", {"path": "this"})
    assert match("start work", settings) == ("run_mode", {"mode": "Work"})
    options = ["📂 Open this folder in File Explorer", "💻 Open this folder in VS Code", "🖥 Open a terminal here",
               "▶ Run npm run dev", "src\\", "package.json", "⬆ Up one level"]
    assert pick_by_words("run terminal here", options) == 2
    assert pick_by_words("terminal", options) == 2
    assert pick_by_words("run npm", options) == 3
    assert pick_by_words("src", options) == 4
    assert pick_by_words("open", options) is None                      # unclear: ask again
