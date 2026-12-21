"""Opening something that isn't listed yet: find it or ask, save it, open it."""
import yaml

from agent import discover
from agent.actions import DryRunSystem, Tools
from agent.fastpath import match
from agent.settings import load_settings


class RecordingSystem(DryRunSystem):
    """Records actions like a dry run, but counts as real, so settings get saved."""
    dry_run = False

    def __init__(self):
        super().__init__(echo=False)


def make_tools(settings, tmp_path, answers=(), choices=(), yes=False, system=None, shortcuts=None):
    answers, choices = list(answers), list(choices)
    asked = []
    settings["agent"]["shortcut_folders"] = [str(shortcuts)] if shortcuts else []

    def ask(question):
        asked.append(question)
        return answers.pop(0) if answers else ""

    def choose(question, options):
        asked.append((question, options))
        return choices.pop(0) if choices else None

    system = system or RecordingSystem()
    tools = Tools(settings, system=system, confirm=lambda q: (asked.append(q), yes)[1], ask=ask, choose=choose,
                  root=tmp_path)
    return tools, system, asked


def make_file(path, size=10):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    return path


def saved(tmp_path):
    return yaml.safe_load((tmp_path / "added.local.yaml").read_text(encoding="utf-8"))


def test_unknown_game_asks_and_skipping_explains(settings, tmp_path):
    tools, system, asked = make_tools(settings, tmp_path)
    result = tools.call("launch_game", {"game": "Minecraft"})
    assert not result.ok and "add game minecraft" in result.text
    assert "Where is it?" in asked[0]
    assert system.done == [] and not (tmp_path / "added.local.yaml").exists()


def test_answering_with_a_folder_finds_the_program(settings, tmp_path):
    exe = make_file(tmp_path / "Games" / "Minecraft" / "MinecraftLauncher.exe", 3000)
    make_file(tmp_path / "Games" / "Minecraft" / "uninstall.exe", 9000)
    tools, system, _ = make_tools(settings, tmp_path, answers=[f'"{tmp_path / "Games" / "Minecraft"}"'])

    result = tools.call("launch_game", {"game": "minecraft"})
    assert result.ok and result.text == "Added minecraft to your games. Launching it."
    assert system.done == [("open", str(exe))]
    assert saved(tmp_path) == {"games": {"minecraft": str(exe)}}

    # next time it's known: no questions, just opens
    tools2, system2, asked2 = make_tools(settings, tmp_path)
    assert tools2.call("launch_game", {"game": "minecraft"}).text == "Launching minecraft."
    assert asked2 == []


def test_spoken_folder_answer(settings, tmp_path, monkeypatch):
    exe = make_file(tmp_path / "d" / "Games" / "Minecraft" / "Minecraft.exe", 3000)
    monkeypatch.setattr(discover, "_drive_root", lambda letter: tmp_path / letter.lower())
    tools, system, _ = make_tools(settings, tmp_path, answers=["D drive games minecraft"])
    assert tools.call("launch_game", {"game": "minecraft"}).ok
    assert system.done == [("open", str(exe))]


def test_several_programs_asks_which(settings, tmp_path):
    folder = tmp_path / "Tools"
    make_file(folder / "a.exe", 100)
    make_file(folder / "b.exe", 50)
    tools, system, asked = make_tools(settings, tmp_path, answers=[str(folder)], choices=[1])
    assert tools.call("open_app", {"app": "my tool"}).ok
    question, options = asked[1]
    assert "Which program" in question and options == ["a.exe", "b.exe"]
    assert system.done == [("open", str(folder / "b.exe"))]


def test_shortcut_found_before_asking(settings, tmp_path):
    lnk = make_file(tmp_path / "Start" / "OBS Studio" / "OBS Studio (64bit).lnk")
    tools, system, asked = make_tools(settings, tmp_path, yes=True, shortcuts=tmp_path / "Start")
    result = tools.call("open_app", {"app": "obs studio"})
    assert result.ok and "Added obs studio" in result.text
    assert asked == ["May I look at your Start menu and Desktop shortcuts to find it? Nothing leaves this PC.",
                     "I found 'OBS Studio (64bit)' in your shortcuts. Add it as the app 'obs studio'?"]
    assert system.done == [("open", str(lnk))]


def test_declining_the_shortcut_then_asks_for_the_location(settings, tmp_path):
    make_file(tmp_path / "Start" / "OBS Studio.lnk")
    tools, system, asked = make_tools(settings, tmp_path, yes=False, shortcuts=tmp_path / "Start")
    assert not tools.call("open_app", {"app": "obs studio"}).ok   # "no" to the shortcut search
    assert "Where is it?" in asked[1]


def test_shortcut_permission_is_asked_once(settings, tmp_path):
    make_file(tmp_path / "Start" / "OBS Studio.lnk")
    tools, _, asked = make_tools(settings, tmp_path, yes=True, shortcuts=tmp_path / "Start")
    tools.call("open_app", {"app": "obs studio"})
    tools.call("open_app", {"app": "something else"})
    assert sum("Start menu" in q for q in asked if isinstance(q, str)) == 1
    assert "Start" in (tmp_path / "permissions.local.yaml").read_text(encoding="utf-8")


def test_websites(settings, tmp_path):
    tools, system, asked = make_tools(settings, tmp_path, answers=["notion dot so"])
    assert tools.call("open_website", {"site": "wikipedia.org"}).ok          # plain address: just opens
    assert tools.call("open_website", {"site": "my notes"}).ok              # unknown name: asks for the address
    assert "web address" in asked[0]
    assert system.done == [("open", "https://wikipedia.org"), ("open", "https://notion.so")]
    assert saved(tmp_path) == {"sites": {"notes": "https://notion.so"}}


def test_add_command(settings, tmp_path):
    exe = make_file(tmp_path / "OBS" / "obs64.exe")
    tools, system, _ = make_tools(settings, tmp_path)
    result = tools.call("add_item", {"kind": "application", "name": "OBS", "location": str(tmp_path / "OBS")})
    assert result.text == "Added obs to your apps."
    assert system.done == []                                        # adding doesn't open it
    assert saved(tmp_path) == {"apps": {"obs": str(exe)}}
    assert tools.call("add_item", {"kind": "game", "name": "valorant"}).text == "valorant is already in your games."
    assert not tools.call("add_item", {"kind": "movie", "name": "x"}).ok
    assert not tools.call("add_item", {"kind": "game", "name": "x", "location": "Z:\\nowhere"}).ok


def test_dry_run_does_not_save(settings, tmp_path):
    exe = make_file(tmp_path / "Tetris" / "tetris.exe")
    tools, system, _ = make_tools(settings, tmp_path, answers=[str(tmp_path / "Tetris")], system=DryRunSystem(echo=False))
    assert tools.call("launch_game", {"game": "tetris"}).ok
    assert system.done == [("save", f"games: tetris = {exe}"), ("open", str(exe))]
    assert not (tmp_path / "added.local.yaml").exists()


def test_added_items_load_with_settings(tmp_path):
    (tmp_path / "config.yaml").write_text("model: m\nsites:\n  github: https://github.com\n", encoding="utf-8")
    (tmp_path / "config.local.yaml").write_text("games:\n  valorant: v.exe\n", encoding="utf-8")
    (tmp_path / "added.local.yaml").write_text("games:\n  minecraft: m.exe\n", encoding="utf-8")
    s = load_settings(tmp_path)
    assert s["games"] == {"valorant": "v.exe", "minecraft": "m.exe"}
    assert s["sites"] == {"github": "https://github.com"} and s["apps"] == {}


def test_add_phrases(settings):
    assert match("add game minecraft", settings) == ("add_item", {"kind": "game", "name": "minecraft"})
    assert match(r"Add app OBS at D:\Tools\OBS", settings) == (
        "add_item", {"kind": "app", "name": "OBS", "location": r"D:\Tools\OBS"})
    assert match("add game minecraft in d drive games minecraft", settings) == (
        "add_item", {"kind": "game", "name": "minecraft", "location": "d drive games minecraft"})
    assert match("add game alice in wonderland", settings) == (
        "add_item", {"kind": "game", "name": "alice in wonderland"})
    assert match("please add a website notion at https://notion.so", settings) == (
        "add_item", {"kind": "website", "name": "notion", "location": "https://notion.so"})


def test_add_then_launch_if_wanted(settings, tmp_path):
    exe = make_file(tmp_path / "ES2" / "EndlessSpace2.exe")
    tools, system, asked = make_tools(settings, tmp_path, yes=True)
    result = tools.call("add_item", {"kind": "game", "name": "endless space 2", "location": str(tmp_path / "ES2")})
    assert result.text == "Added endless space 2 to your games. Launching it."
    assert asked == ["Launch endless space 2 now?"]
    assert system.done == [("open", str(exe))]
