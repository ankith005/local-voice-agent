import json
import time

from agent.actions import DryRunSystem, Tools, lookup


def make_tools(settings, tmp_path, answer=False):
    system = DryRunSystem(echo=False)
    asked = []

    def confirm(question):
        asked.append(question)
        return answer

    return Tools(settings, system=system, confirm=confirm, root=tmp_path), system, asked


def test_lookup_finds_spoken_names(settings):
    games = settings["games"]
    assert lookup("Counter-Strike 2", games) == "counter strike 2"
    assert lookup("counter strike", games) == "counter strike 2"
    assert lookup("the valorant game", games) == "valorant"
    assert lookup("spotfy", settings["apps"]) == "spotify"
    assert lookup("Code", settings["apps"]) == "vs code"
    assert lookup("minecraft", games) is None
    assert lookup("", games) is None


def test_actions_use_the_right_kind_of_launch(settings, tmp_path):
    tools, system, _ = make_tools(settings, tmp_path)
    assert tools.call("run_mode", {"mode": "work"}).ok
    assert tools.call("run_mode", {"mode": "Games"}).ok
    assert tools.call("launch_game", {"game": "Counter-Strike 2"}).ok
    assert tools.call("open_app", {"app": "VS Code"}).ok
    assert tools.call("open_app", {"app": "Spotify"}).ok
    assert system.done == [
        ("run", 'node "C:\\x\\launcher.js" --mode Work'),   # command → run
        ("open", "steam://open/games"),                     # link → open
        ("open", "steam://rungameid/730"),
        ("run", "code"),
        ("open", "spotify:"),
    ]


def test_unknown_names_are_refused_with_help(settings, tmp_path):
    tools, system, _ = make_tools(settings, tmp_path)
    result = tools.call("launch_game", {"game": "minecraft"})
    assert not result.ok
    assert "config.local.yaml" in result.text and "valorant" in result.text
    assert system.done == []


def test_websites_listed_or_plain_addresses(settings, tmp_path):
    tools, system, _ = make_tools(settings, tmp_path)
    assert tools.call("open_website", {"site": "Claude"}).ok
    assert tools.call("open_website", {"site": "wikipedia dot org"}).ok
    assert not tools.call("open_website", {"site": "my favourite site"}).ok
    assert system.done == [("open", "https://claude.ai"), ("open", "https://wikipedia.org")]


def test_web_search_asks_first(settings, tmp_path):
    tools, system, asked = make_tools(settings, tmp_path, answer=False)
    assert "won't" in tools.call("web_search", {"query": "node 22 release", "reason": "latest version"}).text
    assert asked == ['Can I search the web for "node 22 release"?']
    assert system.done == []

    # approved, but the results can't be read (offline): opens the search in the browser instead
    tools, system, asked = make_tools(settings, tmp_path, answer=True)
    result = tools.call("web_search", {"query": "node 22 release"})
    assert "opened the search" in result.text
    assert system.done[-1] == ("open", "https://duckduckgo.com/?q=node+22+release")


def test_timer_fires_and_validates(settings, tmp_path):
    tools, system, _ = make_tools(settings, tmp_path)
    assert tools.call("set_timer", {"minutes": 0.001, "label": "tea"}).ok   # 0.06 seconds
    time.sleep(0.3)
    assert system.done and system.done[0][0] == "notify" and "tea" in system.done[0][1]
    assert not tools.call("set_timer", {"minutes": "ten"}).ok
    assert not tools.call("set_timer", {"minutes": 0}).ok
    assert not tools.call("set_timer", {"minutes": 5000}).ok


def test_notes_search(settings, tmp_path):
    tools, _, _ = make_tools(settings, tmp_path)
    empty = tools.call("search_notes", {"query": "backend port"})
    assert empty.info and "empty" in empty.text

    notes = tmp_path / "teach"
    notes.mkdir()
    (notes / "projects.md").write_text("# Projects\nBackend runs on port 4000\nUI runs on port 3000\n", encoding="utf-8")
    found = tools.call("search_notes", {"query": "backend port"})
    assert found.info and "projects.md:2: Backend runs on port 4000" in found.text.splitlines()[1]


def test_bad_calls_fail_safely_and_everything_is_logged(settings, tmp_path):
    tools, system, _ = make_tools(settings, tmp_path)
    assert not tools.call("delete_everything", {}).ok
    assert not tools.call("open_app", "spotify").ok
    assert not tools.call("open_app", {"name": "spotify"}).ok   # wrong argument name
    assert system.done == []
    log = [json.loads(line) for line in (tmp_path / "logs" / "actions.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [entry["tool"] for entry in log] == ["delete_everything", "open_app", "open_app"]
    assert all(entry["dry_run"] and not entry["ok"] for entry in log)


def test_launch_errors_are_explained(settings, tmp_path):
    from agent.actions import explain

    class NoSteam(DryRunSystem):
        def open(self, target):
            error = OSError("Application not found")
            error.winerror = -2147221003
            raise error

    tools = Tools(settings, system=NoSteam(echo=False), root=tmp_path)
    result = tools.call("launch_game", {"game": "counter strike 2"})
    assert not result.ok
    assert result.text == ("I couldn't open counter strike 2: nothing on this PC opens Steam links "
                           "(is Steam installed?). If it moved or was removed, say 'add game counter strike 2' "
                           "to give its new location.")
    assert explain(FileNotFoundError("x"), "C:/gone.exe") == "the file isn't there any more."


def test_open_folder(settings, tmp_path, monkeypatch):
    from agent.fastpath import match
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    (tmp_path / "Downloads").mkdir()
    tools, system, _ = make_tools(settings, tmp_path)
    assert tools.call("open_folder", {"path": "downloads"}).ok
    assert tools.call("open_folder", {"path": str(tmp_path)}).ok
    assert not tools.call("open_folder", {"path": "Q:\\nowhere"}).ok
    assert system.done == [("open", str(tmp_path / "Downloads")), ("open", str(tmp_path))]
    assert match("open P:", settings) == ("open_folder", {"path": "P:"})
    assert match("open my downloads folder", settings) == ("open_folder", {"path": "downloads"})
    assert match("open spotify", settings) == ("open_app", {"app": "spotify"})


def test_folders_by_name_and_this_drive(settings, tmp_path):
    from agent.fastpath import match
    drive = tmp_path / "P"
    (drive / "Android" / "App").mkdir(parents=True)
    (drive / "Android" / "loadkom").mkdir()
    (drive / "Android" / "notes.txt").write_text("x", encoding="utf-8")
    (drive / "Games" / "android").mkdir(parents=True)                  # a second, deeper "android"
    tools, system, asked = make_tools(settings, tmp_path, answer=True)
    tools.permissions.grant(drive)                                     # P: was allowed earlier

    assert tools.call("open_folder", {"path": str(drive)}).ok
    listing = tools.call("list_folder", {"path": "this drive"})        # "this drive" = the one just opened
    assert listing.text == f"In {drive}: 2 folders: Android, Games."

    # two "android" folders: asks which, then what to do with it (0 = open in File Explorer)
    tools.choose = lambda q, options: options.index(str(drive / "Android")) if str(drive / "Android") in options else 0
    assert tools.call("open_folder", {"path": "android folder"}).ok
    assert system.done[-1] == ("open", str(drive / "Android"))
    assert tools.call("list_folder", {"path": "here"}).text == \
        f"In {drive / 'Android'}: 2 folders: App, loadkom; 1 file: notes.txt."

    assert match("open android folder", settings) == ("open_folder", {"path": "android"})
    assert match("search Android folder", settings) == ("open_folder", {"path": "Android"})
    assert match("find my backend folder", settings) == ("open_folder", {"path": "backend"})
    assert match("list P:", settings) == ("list_folder", {"path": "P:"})
    assert match("what's in the android folder", settings) == ("list_folder", {"path": "android folder"})


def test_unknown_folder_asks_where_to_look(settings, tmp_path):
    (tmp_path / "D" / "Work" / "android").mkdir(parents=True)
    tools, system, asked = make_tools(settings, tmp_path, answer=True)
    tools.ask = lambda question: (asked.append(question), str(tmp_path / "D"))[1]
    assert tools.call("open_folder", {"path": "android"}).ok
    assert asked[0] == "I don't know where 'android' is. Which folder or drive should I look in? (e.g. P:)"
    assert asked[1].startswith(f"It stays on this PC. May I look inside {tmp_path / 'D'},")
    assert system.done == [("open", str(tmp_path / "D" / "Work" / "android"))]
