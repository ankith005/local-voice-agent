"""Routines: your own named lists of commands, run by saying the name."""
import pytest

from agent import fastpath
from agent.actions import DryRunSystem, Tools, split_steps
from agent.core import Agent
from agent.understand import Cancelled
from agent.voice.loop import VoiceIO


def settings():
    return {"apps": {"notepad": "notepad.exe"}, "games": {}, "sites": {"youtube": "https://www.youtube.com"},
            "modes": {}, "routines": {}, "model": "x", "agent": {"vscode_state": "", "shortcut_folders": []}}


def make(tmp_path, answers=(), confirm=True):
    answers = list(answers)
    system = DryRunSystem(echo=False)
    tools = Tools(settings(), system=system, confirm=lambda q: confirm,
                  ask=lambda q: answers.pop(0) if answers else "", root=tmp_path)
    agent = Agent(tools.settings, tools, client=None)
    return agent, tools, system


def test_steps_are_split_on_commas_and_then():
    assert split_steps("open YouTube, then set a timer for 25 minutes and then wait 5 seconds") == \
        ["open YouTube", "set a timer for 25 minutes", "wait 5 seconds"]
    assert split_steps("open notepad") == ["open notepad"]


def test_create_a_routine_by_answering_step_by_step(tmp_path):
    agent, tools, system = make(tmp_path, ["open notepad", "open YouTube", "done"], confirm=False)
    reply = agent.handle("Create a routine called morning")
    assert tools.settings["routines"]["Morning"] == {"steps": ["open notepad", "open YouTube"]}
    assert ("save", "routines: Morning = {'steps': ['open notepad', 'open YouTube']}") in system.done
    assert "Say 'morning'" in reply.text


def test_create_in_one_sentence_and_run_it_by_its_name(tmp_path):
    agent, tools, system = make(tmp_path, confirm=False)
    agent.handle("Create a routine called study: open notepad, then wait 2 seconds, then open YouTube")
    assert tools.settings["routines"]["Study"]["steps"] == ["open notepad", "wait 2 seconds", "open YouTube"]
    tools.confirm = lambda q: True
    reply = agent.handle("Study.")                  # just the name
    assert reply.text.startswith("Done with your Study routine")
    done = [what for what, _ in system.done if what != "save"]
    assert done == ["run", "wait", "open"]          # notepad, the wait, then YouTube (once)
    for phrase in ("start my study routine", "run the study routine", "study routine", "start study"):
        assert fastpath.match(phrase, tools.settings)[0] == "run_routine", phrase


def test_an_unknown_routine_offers_to_make_one(tmp_path):
    agent, tools, _ = make(tmp_path, ["open notepad", ""], confirm=True)
    reply = agent.handle("start my evening routine")
    assert "Evening" in tools.settings["routines"] and "Done with your Evening routine" in reply.text


def test_a_routine_never_starts_itself(tmp_path):
    agent, tools, _ = make(tmp_path, confirm=False)
    agent.handle("create a routine called focus: open notepad, start focus routine")
    assert tools.settings["routines"]["Focus"]["steps"] == ["open notepad"]


def test_leave_it_stops_the_routine(tmp_path):
    agent, tools, system = make(tmp_path)
    tools.settings["routines"]["Night"] = {"steps": ["empty the recycle bin", "open YouTube"]}
    def leave_it(_):
        raise Cancelled()
    tools.confirm = leave_it
    reply = agent.handle("night routine")
    assert reply.text.startswith("Stopped the Night routine")


def test_failed_steps_are_reported_and_the_rest_still_run(tmp_path):
    agent, tools, system = make(tmp_path)
    tools.settings["routines"]["Mixed"] = {"steps": ["open notepad", "close the moon", "open YouTube"]}
    reply = agent.handle("mixed routine")
    assert "didn't work" in reply.text and "close the moon" in reply.text
    assert ("open", "https://www.youtube.com") in system.done or any(w == "open" for w, _ in system.done)


def test_list_show_add_and_delete(tmp_path):
    agent, tools, system = make(tmp_path)
    assert "don't have any routines" in agent.handle("list my routines").text
    tools.settings["routines"]["Morning"] = {"steps": ["open notepad"]}
    assert agent.handle("what routines do I have").text == "You have 1 routine: Morning."
    assert agent.handle("what's in my morning routine").text == "Your Morning routine: 1. open notepad."
    agent.handle("add open YouTube to my morning routine")
    assert tools.settings["routines"]["Morning"]["steps"] == ["open notepad", "open YouTube"]
    assert agent.handle("delete the morning routine").text == "Deleted the Morning routine."
    assert "Morning" not in tools.settings["routines"]


def test_spoken_steps_are_not_taken_as_new_commands():
    """'open YouTube' answering 'What's the first step?' is the step, not a redirect."""
    io = VoiceIO(lambda t: None, lambda: "open YouTube", show=lambda line: None)
    assert io.ask("What's the first step of Morning?", commands_ok=True) == "open YouTube" and not io.redirect
    assert io.ask("Which folder?") == "" and io.redirect == "open YouTube"


def test_routines_are_loaded_from_added_file(tmp_path):
    from agent.settings import load_settings
    (tmp_path / "config.yaml").write_text("model: x\n", encoding="utf-8")
    (tmp_path / "added.local.yaml").write_text("routines:\n  Morning:\n    steps: [open notepad]\n", encoding="utf-8")
    assert load_settings(tmp_path)["routines"] == {"Morning": {"steps": ["open notepad"]}}
    (tmp_path / "added.local.yaml").unlink()
    assert load_settings(tmp_path)["routines"] == {}


def test_open_youtube_opens_it_once(tmp_path):
    """Found while testing routines: with no YouTube tab, 'open YouTube' opened it twice."""
    agent, tools, system = make(tmp_path)
    agent.handle("open YouTube")
    assert system.done == [("open", "https://www.youtube.com")]


# ---------------------------------------------------------------- the flow: if it works / if it fails

from agent import routines as R  # noqa: E402


def test_saved_shapes_become_full_steps_and_plain_ones_save_as_text():
    steps = R.steps_of({"steps": ["open notepad", {"do": "open zoomy", "if_failed": "go to step 1"},
                                  {"do": "x", "if_ok": 9, "if_failed": "nonsense"}]})
    assert steps[1] == {"do": "open zoomy", "if_ok": "next", "if_failed": 1}
    assert steps[2] == {"do": "x", "if_ok": "next", "if_failed": "ask"}     # bad values fall back to defaults
    assert R.for_saving(steps) == {"steps": ["open notepad", {"do": "open zoomy", "if_ok": "next", "if_failed": 1},
                                             "x"]}


def test_moving_and_deleting_keeps_jumps_on_the_same_step():
    steps = R.steps_of(["a", {"do": "b", "if_failed": 1}, {"do": "c", "if_ok": 2}])
    assert R.remove_step(steps, 0) == [{"do": "b", "if_ok": "next", "if_failed": "next"},
                                       {"do": "c", "if_ok": 1, "if_failed": "ask"}]
    moved = R.move_step(steps, 0, 1)
    assert [s["do"] for s in moved] == ["b", "a", "c"] and moved[0]["if_failed"] == 2 and moved[2]["if_ok"] == 1
    added = R.insert_step(steps, 1, "x")
    assert added[2]["if_failed"] == 1 and added[3]["if_ok"] == 3


def test_what_each_step_means():
    s = settings()
    assert R.describe("open notepad", s) == ("Open notepad.", None)
    meaning, warning = R.describe("open zoomy", s)
    assert "'zoomy'" in meaning and "ask where it is" in warning
    assert R.describe("wait 10 seconds", s)[0] == "Wait 10 seconds."
    assert R.describe("search youtube for lo-fi", s)[0] == "Open youtube and search for 'lo fi'."
    assert "music" in R.describe("play believer", s)[1]                      # not a game: say "on YouTube"
    assert R.describe("open the thing I use", s)[1].startswith("I don't know 'thing i use' yet")
    assert R.describe("", s)[0].startswith("Empty")


def test_a_failed_step_jumps_where_you_said(tmp_path):
    agent, tools, system = make(tmp_path)
    tools.settings["routines"]["Flow"] = {"steps": [{"do": "close the moon", "if_failed": 3}, "open notepad",
                                                    {"do": "open YouTube", "if_ok": "stop"}, "open notepad"]}
    reply = agent.handle("flow routine")
    assert [w for w, _ in system.done] == ["open"]                      # skipped step 2, stopped after 3
    assert "went to step 3" in reply.text and "didn't work:" not in reply.text


def test_if_it_fails_stop(tmp_path):
    agent, tools, system = make(tmp_path)
    tools.settings["routines"]["Careful"] = {"steps": [{"do": "close the moon", "if_failed": "stop"}, "open notepad"]}
    reply = agent.handle("careful routine")
    assert reply.text.startswith("Stopped the Careful routine: step 1") and system.done == []


def test_a_failed_step_asks_and_can_keep_your_fix(tmp_path):
    """'If it doesn't understand what to do at a step, it should ask.'"""
    agent, tools, system = make(tmp_path, ["open notepad"])
    questions = []
    tools.confirm = lambda q: questions.append(q) or True
    tools.settings["routines"]["Fixme"] = {"steps": ["close the moon", "open YouTube"]}
    reply = agent.handle("fixme routine")
    assert reply.text == "Done with your Fixme routine."
    assert any("Use 'open notepad' for step 1" in q for q in questions)
    assert tools.settings["routines"]["Fixme"] == {"steps": ["open notepad", "open YouTube"]}
    assert [w for w, _ in system.done if w != "save"] == ["run", "open"]


def test_skip_or_stop_when_asked(tmp_path):
    agent, tools, system = make(tmp_path, ["skip"])
    tools.settings["routines"]["Alpha"] = {"steps": ["close the moon", "open YouTube"]}
    assert "didn't work" in agent.handle("alpha routine").text and ("open", "https://www.youtube.com") in system.done
    agent, tools, system = make(tmp_path, ["stop"])
    tools.settings["routines"]["Beta"] = {"steps": ["close the moon", "open YouTube"]}
    assert agent.handle("beta routine").text.startswith("Stopped") and system.done == []


def test_a_loop_of_jumps_still_ends(tmp_path):
    agent, tools, system = make(tmp_path)
    tools.settings["routines"]["Loop"] = {"steps": ["open notepad", {"do": "open YouTube", "if_ok": 1}]}
    reply = agent.handle("loop routine")
    assert "loop" in reply.text and len(system.done) == R.MAX_RUNS


def test_the_window_hears_about_each_step(tmp_path):
    agent, tools, _ = make(tmp_path)
    events = []
    tools.on_routine = lambda event, **data: events.append((event, data.get("index"), data.get("status")))
    tools.settings["routines"]["Two"] = {"steps": ["open notepad", "close the moon"]}
    tools.ask = lambda q, **k: "skip"
    agent.handle("two routine")
    assert events == [("start", None, None), ("step", 0, "running"), ("step", 0, "done"),
                      ("step", 1, "running"), ("step", 1, "failed"), ("end", None, None)]


def test_start_routine_opens_the_window(tmp_path):
    agent, tools, _ = make(tmp_path)
    opened = []
    tools.on_routine = lambda event, **data: opened.append((event, data.get("name")))
    tools.settings["routines"]["Morning"] = {"steps": ["open notepad"]}
    for phrase in ("start routine", "new routine", "open routines"):
        assert fastpath.match(phrase, tools.settings) == ("open_routines", {}), phrase
    assert "Pick one" in agent.handle("start routine").text and opened[-1] == ("open", "")
    assert "Here's your Morning routine" in agent.handle("edit my morning routine").text
    assert opened[-1] == ("open", "Morning")
    assert fastpath.match("start my morning routine", tools.settings)[0] == "run_routine"


def test_the_window_saves_renames_and_drops_self_loops(tmp_path):
    _, tools, _ = make(tmp_path)
    label, steps = tools.save_routine("study time", [{"do": "open notepad", "if_ok": "next", "if_failed": "ask"},
                                                     {"do": "start study time routine"}])
    assert label == "Study Time" and [s["do"] for s in steps] == ["open notepad"]
    label, _ = tools.save_routine("focus", steps, old_name="Study Time")
    assert list(tools.settings["routines"]) == ["Focus"]
    assert tools.save_routine("", steps) == (None, "Give the routine a name.")
    assert tools.save_routine("x", [{"do": "  "}]) == (None, "Add at least one step.")


# ---------------------------------------------------------------- links, files, and Daily Launcher

DL_CONFIG = {"modes": [
    {"label": "Work", "actions": [
        {"type": "explorer-tabs", "paths": ["{root}/ui", "{root}/api"]},
        {"type": "project", "title": "UI", "path": "{root}/ui", "command": "npm run dev", "editor": True},
        {"type": "project", "path": "{root}/api", "command": "npm start"},
        {"type": "wait", "seconds": 2},
        {"type": "open", "target": "https://claude.ai"}]},
    {"label": "Games", "prompt": "Which game?", "choices": [
        {"label": "Counter-Strike 2 (Steam)", "actions": [{"type": "open", "target": "steam://rungameid/730"}]}]},
    {"label": "Normal use", "actions": [{"type": "open", "target": "https://www.google.com"},
                                        {"type": "mystery"}]}]}


@pytest.fixture(autouse=True)
def no_real_daily_launcher(monkeypatch):
    """Never find the Daily Launcher on this PC (P:\\Auto Run\\daily-launcher): only the test's own."""
    from agent import daily_launcher
    monkeypatch.setattr(daily_launcher, "DEFAULT_PLACES", [])


def daily_launcher_folder(tmp_path):
    import json
    root = tmp_path / "P"
    for sub in ("ui", "api"):
        (root / sub).mkdir(parents=True)
    folder = tmp_path / "daily-launcher"
    folder.mkdir()
    text = json.dumps(DL_CONFIG).replace("{root}", root.as_posix())
    (folder / "config.json").write_text(text, encoding="utf-8")
    return folder, root


def test_daily_launcher_modes_become_steps(tmp_path):
    from agent import daily_launcher
    folder, root = daily_launcher_folder(tmp_path)
    found, notes = daily_launcher.to_routines(daily_launcher.load(folder / "config.json"))
    r = root.as_posix()
    assert found["Work"] == [f"open {r}/ui", f"open {r}/api", f"run npm run dev in {r}/ui", f"open {r}/ui in vs code",
                             f"run npm start in {r}/api", "wait 2 seconds", "open https://claude.ai"]
    assert found["Games Counter Strike 2 Steam"] == ["open steam://rungameid/730"]
    assert found["Normal Use"] == ["open https://www.google.com"] and "mystery" in notes[0]


def test_daily_launcher_is_found_from_a_mode_that_runs_it(tmp_path):
    from agent import daily_launcher
    folder, _ = daily_launcher_folder(tmp_path)
    s = {"modes": {"Work": f'node "{folder / "launcher.js"}" --mode Work'}}
    assert daily_launcher.find_config(s) == folder / "config.json"
    assert daily_launcher.find_config({"agent": {"daily_launcher": str(folder)}}) == folder / "config.json"


def test_import_daily_launcher_and_run_work(tmp_path):
    folder, root = daily_launcher_folder(tmp_path)
    agent, tools, system = make(tmp_path, [str(folder)])
    tools.settings["agent"]["daily_launcher"] = ""
    reply = agent.handle("import my daily launcher")
    assert reply.text.startswith("Brought in 3 routines: Work, Games Counter Strike 2 Steam, Normal Use.")
    system.done.clear()
    tools.permissions.allow_for_now(root)
    reply = agent.handle("start my work routine")
    assert reply.text == "Done with your Work routine.", reply.text
    kinds = [what for what, _ in system.done]
    assert kinds.count("terminal") == 2 and ("open", "https://claude.ai") in system.done
    assert any(what == "run" and "code" in str(value) for what, value in system.done)     # VS Code


def test_links_files_and_terminals_as_steps(tmp_path):
    agent, tools, system = make(tmp_path)
    (tmp_path / "plan.txt").write_text("x", encoding="utf-8")
    tools.settings["routines"]["Mix"] = {"steps": ["open steam://rungameid/730", f"open {tmp_path / 'plan.txt'}",
                                                   f"run npm start in {tmp_path}"]}
    reply = agent.handle("mix routine")
    assert reply.text == "Done with your Mix routine.", reply.text
    assert ("open", "steam://rungameid/730") in system.done and ("open", str(tmp_path / "plan.txt")) in system.done
    assert any(what == "terminal" for what, _ in system.done)


def test_a_missing_file_asks_where_it_is(tmp_path):
    (tmp_path / "real.txt").write_text("x", encoding="utf-8")
    agent, tools, system = make(tmp_path, [str(tmp_path / "real.txt")])
    assert agent.handle(f"open {tmp_path / 'gone.txt'}").text == "Opening real.txt."
    agent, tools, system = make(tmp_path, [str(tmp_path / "run.bat")], confirm=False)
    (tmp_path / "run.bat").write_text("x", encoding="utf-8")
    assert "didn't run" in agent.handle(f"open {tmp_path / 'run.bat'}").text and system.done == []


# ---------------------------------------------------------------- the window's editing: drag, duplicate, icons

def test_drag_and_drop_keeps_jumps_on_the_same_steps():
    steps = R.steps_of(["a", {"do": "b", "if_failed": 1}, {"do": "c", "if_ok": 2}, "d"])
    moved = R.move_to(steps, 0, 3)                        # drag the first step to the end
    assert [s["do"] for s in moved] == ["b", "c", "d", "a"]
    assert moved[0]["if_failed"] == 4 and moved[1]["if_ok"] == 1
    moved = R.move_to(steps, 3, 0)                        # and the last to the top
    assert [s["do"] for s in moved] == ["d", "a", "b", "c"] and moved[2]["if_failed"] == 2 and moved[3]["if_ok"] == 3
    assert R.move_to(steps, 1, 1) == steps and R.move_to(steps, 0, 9) == steps


def test_duplicate_puts_a_copy_right_below():
    steps = R.steps_of(["a", {"do": "b", "if_failed": 1}, {"do": "c", "if_ok": 2}])
    copied = R.duplicate_step(steps, 1)
    assert [s["do"] for s in copied] == ["a", "b", "b", "c"]
    assert copied[2] == copied[1] and copied[3]["if_ok"] == 2       # c still jumps to the original b
    copied[2]["do"] = "b2"
    assert copied[1]["do"] == "b"                                   # a real copy, not the same step


def test_each_step_has_a_kind_for_its_icon():
    s = settings()
    assert [R.kind(t, s) for t in ("open YouTube", "wait 3 seconds", "", "open steam://rungameid/730",
                                   "set a timer for 5 minutes", "do the thing")] == \
        ["open_website", "wait", "empty", "open_link", "set_timer", "unknown"]


def test_planned_failure_note_reads_well(tmp_path):
    agent, tools, _ = make(tmp_path)
    tools.settings["routines"]["Plan"] = {"steps": [{"do": "close the moon", "if_failed": 2}, "open notepad"]}
    assert agent.handle("plan routine").text == "Done with your Plan routine. (Step 1 didn't work, so I went on.)"


# ---------------------------------------------------------------- 18:23 log: a routine shouldn't ask at every step

def test_a_routine_opens_folders_and_vs_code_without_asking(tmp_path):
    """18:23:55 'Start work.' asked 'Found …ui-console. What would you like?' and the VS Code question at each step."""
    agent, tools, system = make(tmp_path)
    for name in ("ui", "api"):
        (tmp_path / name).mkdir()
    asked = []
    tools.choose = lambda q, options: asked.append(q)
    tools.confirm = lambda q: asked.append(q) or False          # outside a routine, these would be asked
    system.windows = lambda: [{"hwnd": 1, "pid": 2, "process": "Code", "title": "x - Visual Studio Code"}]
    tools.settings["routines"]["Work"] = {"steps": [f"open {tmp_path / 'ui'}", f"open {tmp_path / 'api'} in vs code",
                                                    f"run npm start in {tmp_path / 'api'}", "close notepad"]}
    reply = agent.handle("start work")
    assert asked == [], asked
    assert ("open", str(tmp_path / "ui")) in system.done
    assert ("run", f'code -n "{tmp_path / "api"}"') in system.done                # its own VS Code window
    assert any(what == "terminal" for what, _ in system.done)
    assert tools.confirm.__name__ == "<lambda>" and tools.confirm("x") is False       # normal again afterwards
    assert "Done with your Work routine" in reply.text


def test_emptying_the_recycle_bin_still_asks_in_a_routine(tmp_path):
    agent, tools, system = make(tmp_path, confirm=False)
    tools.settings["routines"]["Clean"] = {"steps": ["empty the recycle bin"]}
    agent.handle("clean routine")
    assert ("empty recycle bin", "") not in system.done


def test_one_broken_step_doesnt_stop_the_routine(tmp_path):
    agent, tools, system = make(tmp_path)
    tools.settings["routines"]["Rough"] = {"steps": ["do something only the model knows", "open notepad"]}
    tools.ask = lambda q, **k: "skip"
    reply = agent.handle("rough routine")                       # no model here: step 1 raises
    assert "something went wrong" in reply.text and ("run", "notepad.exe") in system.done


@pytest.mark.skipif(__import__("sys").platform == "win32", reason="on Windows this would open real tabs")
def test_tabs_need_windows(tmp_path):
    from agent import window_tabs
    assert window_tabs.open_in_explorer_tab(tmp_path) is False          # not Windows: the caller opens a window
    assert window_tabs.terminal_tab(tmp_path, "npm start", "x") is None



def test_the_terminal_tab_really_runs_the_command(monkeypatch, tmp_path):
    """18:46 'start work' opened the terminals but npm never ran: the marker started with 'rem',
    which makes cmd ignore the rest of the line."""
    from agent import window_tabs
    launched = []
    monkeypatch.setattr(window_tabs.sys, "platform", "win32")
    monkeypatch.setattr(window_tabs.shutil, "which", lambda name: "wt.exe")
    monkeypatch.setattr(window_tabs.subprocess, "Popen", lambda args, **kw: launched.append(args))
    monkeypatch.setattr(window_tabs.subprocess, "run", lambda *a, **k: type("R", (), {"stdout": "4242"})())
    monkeypatch.setattr(window_tabs.time, "sleep", lambda s: None)
    assert window_tabs.terminal_tab(tmp_path, "npm start", "api") == 4242
    line = launched[0][-1]
    assert not line.lower().startswith("rem") and " rem " not in line.lower()
    assert line.endswith("& npm start") and "JARVIS_TAB=jarvis-" in line


# ---------------------------------------------------------------- the free canvas: positions and arrows

def test_cards_fill_rows_and_remember_where_you_put_them():
    steps = R.steps_of(["a", {"do": "b", "pos": [700.4, 520]}, "c", "d"])
    assert steps[1]["pos"] == [700, 520]
    assert R.for_saving(steps)["steps"][1] == {"do": "b", "if_ok": "next", "if_failed": "ask", "pos": [700, 520]}
    assert R.for_saving(steps)["steps"][0] == "a"                       # unplaced steps stay plain text
    pos = R.positions(steps, columns=2)
    assert pos[1] == (700, 520) and pos[0][1] == pos[2][1] - (R.CARD_H + R.ROW_GAP) or pos[2][1] > pos[0][1]
    assert R.columns_for(1400) >= 3 and R.columns_for(500) == 1
    assert R.steps_of([{"do": "x", "pos": ["bad", 1]}])[0].get("pos") is None


def test_arrows_stick_to_the_facing_edges():
    a, right, below, left_above = (0, 0, 300, 172), (500, 0, 300, 172), (0, 400, 300, 172), (-600, -400, 300, 172)
    start, _, _, end = R.connect(a, right)
    assert start == (300, 86.0) and end == (500, 86.0)                  # right edge -> left edge
    start, _, _, end = R.connect(a, below)
    assert start == (150.0, 172) and end == (150.0, 400)                # bottom -> top
    start, _, _, end = R.connect(a, left_above)
    assert start[1] == 0 and end[1] == -400 + 172                       # top -> bottom when it's above


def test_a_jump_over_cards_dips_under_them_inside_the_row_gap():
    a, far = (0, 0, 300, 172), (1000, 0, 300, 172)
    curve = R.connect(a, far, jump=True)
    assert curve[0][1] == 172 and curve[3][1] == 172                    # leaves and enters by the bottom
    lowest = max(R.bezier_point(curve, t / 20)[1] for t in range(21))
    assert 172 < lowest < 172 + R.ROW_GAP * 0.6                         # never reaches the next row


def test_a_duplicate_of_a_placed_card_is_not_on_top_of_it():
    steps = R.steps_of([{"do": "a", "pos": [100, 100]}])
    assert R.duplicate_step(steps, 0)[1]["pos"] == [136, 136]
