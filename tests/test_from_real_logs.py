"""Cases taken from a real session log (2026-12-21, 18:20-18:27)."""
import re

from agent import fastpath
from agent.actions import DryRunSystem, Tools
from agent.voice.loop import VoiceIO
from agent.voice.stt import clean_transcript

SETTINGS = {"apps": {}, "games": {}, "sites": {"youtube": "https://www.youtube.com"}, "modes": {}, "model": "x",
            "agent": {"vscode_state": "", "shortcut_folders": []}}
STORE_APPS = [{"name": "WhatsApp", "app_id": "5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App"},
              {"name": "Android Studio", "app_id": "C:\\Program Files\\Android\\Android Studio\\bin\\studio64.exe"},
              {"name": "Spotify", "app_id": "SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify"}]


def said(text):
    return re.sub(r"[\s.!?,;]+$", "", text)


def test_real_answers_are_kept_and_made_up_ones_dropped():
    for real in ("Okay.", "OK.", "Yes.", "Bye.", "7."):
        assert clean_transcript(real) == real, real
    for junk in ("Thanks for watching!", "Thank you for watching, see you next time.", "See you in the next video."):
        assert clean_transcript(junk) == "", junk


def test_a_new_command_replaces_the_question():
    answers = ["Open WhatsApp."]
    io = VoiceIO(lambda t: None, lambda: answers.pop(0), show=lambda line: None)
    assert io.ask("I don't know the app 'what sir' yet. Where is it?") == ""
    assert io.redirect == "Open WhatsApp."
    answers = ["Now open android folder."]
    io = VoiceIO(lambda t: None, lambda: answers.pop(0), show=lambda line: None)
    assert io.confirm("I found 'Android Studio' in your shortcuts. Add it as the app 'android'?") is False
    assert io.redirect == "open android folder."


def test_menu_answers_that_start_with_open_are_still_answers():
    answers = ["open it in VS Code"]
    io = VoiceIO(lambda t: None, lambda: answers.pop(0), show=lambda line: None)
    assert io.choose("Found Android. What would you like?",
                     ["Open it in File Explorer", "Look inside it here", "Open it in VS Code"]) == 2
    assert io.redirect is None


def test_store_apps_like_whatsapp_are_found(tmp_path):
    system = DryRunSystem(echo=False, apps=STORE_APPS)
    tools = Tools(SETTINGS, system=system, confirm=lambda q: True, root=tmp_path)
    result = tools.call("open_app", {"app": "whatsapp"})
    assert result.ok and "Added whatsapp" in result.text
    assert ("open", "shell:AppsFolder\\5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App") in system.done
    assert tools.settings["apps"]["whatsapp"].startswith("shell:AppsFolder\\")   # remembered for next time


def test_searching_inside_youtube():
    for text in ("Open youtube and search for songs.", "Can you search the songs on youtube?",
                 "search youtube for songs"):
        assert fastpath.match(said(text), SETTINGS) == ("open_website", {"site": "youtube", "search": "songs"}), text
    assert fastpath.match("open youtube", SETTINGS) == ("open_website", {"site": "youtube"})


def test_search_opens_the_results_page(tmp_path):
    system = DryRunSystem(echo=False)
    tools = Tools(SETTINGS, system=system, root=tmp_path)
    assert tools.call("open_website", {"site": "youtube", "search": "arijit singh songs"}).ok
    assert system.done == [("open", "https://www.youtube.com/results?search_query=arijit+singh+songs")]


# ---------------------------------------------------------------- 18:31-18:41

def test_browser_names_mean_the_web():
    assert fastpath.match(said("Search teams in Chrome."), SETTINGS) == ("open_website", {"site": "chrome", "search": "teams"})
    assert fastpath.match(said("Open Teams in Chrome."), SETTINGS) == ("open_website", {"site": "teams"})
    assert fastpath.match(said("Open youtube in browser."), SETTINGS) == ("open_website", {"site": "youtube"})


def test_searching_in_chrome_is_a_google_search(tmp_path):
    system = DryRunSystem(echo=False)
    tools = Tools(SETTINGS, system=system, root=tmp_path)
    assert tools.call("open_website", {"site": "chrome", "search": "teams"}).ok
    assert system.done == [("open", "https://www.google.com/search?q=teams")]


def test_searching_inside_an_app_is_explained(tmp_path):
    settings = {**SETTINGS, "apps": {"whatsapp": "shell:AppsFolder\\x"}}
    tools = Tools(settings, system=DryRunSystem(echo=False), root=tmp_path)
    result = tools.call("open_website", {"site": "whatsapp", "search": "ThunderBuddy's group"})
    assert "can't search inside apps yet" in result.text


def test_a_saved_site_opens_when_asked_for_as_an_app(tmp_path):
    settings = {**SETTINGS, "sites": {"work teams": "https://teams.live.com/v2/"}}
    system = DryRunSystem(echo=False)
    tools = Tools(settings, system=system, root=tmp_path)
    assert tools.call("open_app", {"app": "work teams"}).ok
    assert system.done == [("open", "https://teams.live.com/v2/")]


def test_close_all_vs_code_windows(tmp_path):
    windows = [{"pid": 1, "process": "Code", "title": "a.py - project - Visual Studio Code"},
               {"pid": 2, "process": "Code", "title": "b.py - other - Visual Studio Code"},
               {"pid": 3, "process": "notepad", "title": "notes - Notepad"}]
    system = DryRunSystem(echo=False, open_windows=windows)
    asked = []
    tools = Tools(SETTINGS, system=system, confirm=lambda q: (asked.append(q), True)[1], root=tmp_path)
    result = tools.call("close_app", {"app": "all tabs of vs code"})
    assert asked == ["Close all 2 vs code windows?"] and "Closing 2" in result.text
    assert [d for d in system.done if d[0] == "close"] == [("close", 1), ("close", 2)]


def test_typed_answer_to_a_spoken_question(monkeypatch):
    """'What's its web address?' asked by voice, answered by pasting the link in the chat."""
    from agent.app.brain import Brain
    brain = Brain({}, lambda *a, **k: None, log=lambda line: None)
    brain.voice = {}
    monkeypatch.setattr(brain, "_hear", lambda: "")       # listening stopped because something was typed
    brain.inbox.put("https://teams.live.com/v2/")
    assert brain._hear_answer() == "https://teams.live.com/v2/"


# ---------------------------------------------------------------- playing on YouTube, adding apps

YOUTUBE_PAGE = ('var ytInitialData = {"contents":{"twoColumnSearchResultsRenderer":{"primaryContents":{"sectionListRenderer":'
                '{"contents":[{"itemSectionRenderer":{"contents":[{"adSlotRenderer":{"x":1}},'
                '{"videoRenderer":{"videoId":"BddP6PYo2gs","thumbnail":{},"title":{"runs":[{"text":"Kesariya - Brahm\\u0101stra | Arijit Singh"}]}}},'
                '{"videoRenderer":{"videoId":"aaaaaaaaaaa","title":{"runs":[{"text":"Second"}]}}}]}}]}}}}};')


def test_play_phrasings():
    for text, query in (("open youtube and play kesariya song", "kesariya song"), ("play kesariya on youtube", "kesariya"),
                        ("Play latest songs from youtube.", "latest songs")):
        assert fastpath.match(said(text), SETTINGS) == ("play_video", {"query": query}), text


def test_play_opens_the_top_video_after_asking(tmp_path):
    system = DryRunSystem(echo=False, pages={"youtube.com/results": YOUTUBE_PAGE})
    asked = []
    tools = Tools(SETTINGS, system=system, confirm=lambda q: (asked.append(q), True)[1], root=tmp_path)
    result = tools.call("play_video", {"query": "kesariya"})
    assert asked == ['Can I look up "kesariya" on YouTube and play the top result?']
    assert result.text == "Playing Kesariya - Brahmāstra | Arijit Singh on YouTube."
    assert ("open", "https://www.youtube.com/watch?v=BddP6PYo2gs") in system.done


def test_play_without_permission_just_opens_the_search(tmp_path):
    system = DryRunSystem(echo=False)
    tools = Tools(SETTINGS, system=system, confirm=lambda q: False, root=tmp_path)
    tools.call("play_video", {"query": "kesariya"})
    assert system.done == [("open", "https://www.youtube.com/results?search_query=kesariya")]   # nothing was read


def test_more_ways_to_add():
    assert fastpath.match("Add work teams app", SETTINGS) == ("add_item", {"kind": "app", "name": "work teams"})
    assert fastpath.match("save work teams as a site https://teams.live.com/v2/", SETTINGS) == \
        ("add_item", {"kind": "site", "name": "work teams", "location": "https://teams.live.com/v2/"})


# ---------------------------------------------------------------- 18:48-18:55: folders and leaving a task

def test_leave_it_ends_the_whole_task(tmp_path):
    """18:55:26 'Leave it.' to 'What would you like?' still opened the folder."""
    import pytest
    from agent.understand import Cancelled, is_cancel
    for words in ("Leave it.", "cancel", "never mind", "forget it", "no, stop", "skip this", "not now"):
        assert is_cancel(words), words
    assert not is_cancel("leave it open")          # not a cancel: an answer
    system = DryRunSystem(echo=False)
    def leave_it(question, options):
        raise Cancelled()
    tools = Tools(SETTINGS, system=system, choose=leave_it, confirm=lambda q: True, root=tmp_path)
    tools.current_folder = tmp_path
    (tmp_path / "Android").mkdir()
    result = tools.call("open_folder", {"path": str(tmp_path / "Android")})
    assert result.text == "OK, I've stopped that." and system.done == []


def test_ordinals_win_over_one():
    from agent.understand import choice_in
    listing = ["Open this folder in File Explorer", "Open this folder in VS Code", "Open a terminal here",
               "api-prod-loadbazzar.pem", "App", "Bugs", "loadkom", "node_modules BE", "SS and Videos"]
    assert choice_in("The 7th one.", listing) == 6               # 18:53:55 picked #1
    assert choice_in("the seventh one", listing) == 6
    assert choice_in("the second", ["a", "b", "c"]) == 1
    assert choice_in("one", ["a", "b"]) == 0


def test_open_x_matches_the_list_despite_the_full_stop():
    from agent.understand import choice_in
    options = ["📂 Open this folder in File Explorer", "💻 Open this folder in VS Code", "🖥 Open a terminal here",
               "ui-console\\", "README.md", "⬆ Up one level"]
    assert choice_in("Open UI console.", options) == 3             # 18:54:40 became a new command
    io = VoiceIO(lambda t: None, lambda: "Open UI console.", show=lambda line: None)
    assert io.choose("In webApp:", options) == 3 and io.redirect is None


def test_the_one_on_the_p_drive():
    io = VoiceIO(lambda t: None, lambda: "The one on the p-drive.", show=lambda line: None)
    assert io.choose("Which 'Android'?", ["P:\\Android", "P:\\Android\\App\\loadbazzar-mobile-app\\android"]) == 0


def make_drive(tmp_path):
    """The real layout from the log: P:\\Android\\loadkom\\webApp\\ui-console, and another 'android'."""
    root = tmp_path / "P"
    for sub in ("Android/loadkom/webApp/ui-console", "Android/loadkom/backend", "Android/App/loadbazzar-mobile-app/android",
                "Android/Bugs", "Android/SS and Videos"):
        (root / sub).mkdir(parents=True)
    return root


def folder_tools(tmp_path, choose=lambda q, o: 0):
    root = make_drive(tmp_path)
    system = DryRunSystem(echo=False)
    tools = Tools(SETTINGS, system=system, confirm=lambda q: True, choose=choose, root=tmp_path)
    tools.permissions.allow_for_now(root)
    return tools, root


def test_loadcamp_is_loadkom(tmp_path):
    """18:53:26 'Open loadcamp folder.' while in P:\\Android."""
    tools, root = folder_tools(tmp_path)
    tools.current_folder = root / "Android"
    assert tools._folder_for("loadcamp") == root / "Android" / "loadkom"


def test_a_chain_of_folders(tmp_path):
    """18:55:04: 'Open android folder and then open loadcomp folder. There you will have web app folder.
    Inside it you will have ui console folder.'"""
    tools, root = folder_tools(tmp_path)
    tool, args = fastpath.match(said("Open android folder and then open loadcomp folder. There you will have web app "
                                     "folder. Inside it you will have ui console folder."), SETTINGS)
    assert tool == "open_folder"
    picks = []
    tools.choose = lambda q, o: (picks.append(o), 0)[1]       # "Which android?" -> the one on the P drive
    assert tools._folder_for(args["path"]) == root / "Android" / "loadkom" / "webApp" / "ui-console"


def test_open_x_while_in_a_folder_opens_the_subfolder(tmp_path):
    """18:54:40 'Open UI console.' in webApp was taken as an app."""
    tools, root = folder_tools(tmp_path, choose=lambda q, o: None)
    tools.current_folder = root / "Android" / "loadkom" / "webApp"
    seen = []
    tools._navigate = lambda folder: (seen.append(folder), "navigated")[1]
    assert tools.tool_open_app("ui console") == "navigated"
    assert seen == [root / "Android" / "loadkom" / "webApp" / "ui-console"]


def test_folder_names_for_speech_hints(tmp_path):
    tools, root = folder_tools(tmp_path)
    names = tools.folder_names()
    assert "loadkom" in names and "Bugs" in names


def test_add_an_app_asks_its_name(tmp_path):
    """18:50:55 'add an app.' saved an app called 'an'."""
    assert fastpath.match(said("add an app."), SETTINGS) == ("add_item", {"kind": "app", "name": ""})
    assert fastpath.match(said("Add an app and name it as work teams."), SETTINGS) == \
        ("add_item", {"kind": "app", "name": "work teams"})
    asked = []
    system = DryRunSystem(echo=False)
    answers = iter(["work teams", "https://teams.live.com/v2/"])
    tools = Tools(SETTINGS, system=system, ask=lambda q: (asked.append(q), next(answers))[1],
                  confirm=lambda q: False, root=tmp_path)
    result = tools.call("add_item", {"kind": "app", "name": ""})
    assert asked[0] == "What should I call the app?" and "Added work teams" in result.text
    assert tools.settings["apps"]["work teams"] == "https://teams.live.com/v2/"


def test_remove_a_wrongly_named_app(tmp_path):
    settings = {**SETTINGS, "apps": {"name it as work teams": "https://teams.live.com/v2/"}}
    tools = Tools(settings, system=DryRunSystem(echo=False), confirm=lambda q: True, root=tmp_path)
    tool, args = fastpath.match("remove app name it as work teams", settings)
    assert tools.call(tool, args).text == "Forgot name it as work teams."
    assert "name it as work teams" not in tools.settings["apps"]


def test_the_model_sees_the_last_exchanges(tmp_path):
    """18:51:41 'add app' -> 'What app?' -> 'work teams' was taken as a notes search."""
    from agent.core import Agent
    seen = []
    class Model:
        def chat(self, model, messages, tools=None, **kw):
            seen.append(messages)
            return {"message": {"content": "What app would you like me to add?"}}
    agent = Agent(SETTINGS, Tools(SETTINGS, system=DryRunSystem(echo=False), root=tmp_path), Model())
    agent.handle("I want to add something")
    agent.handle("work teams")
    roles = [m["role"] for m in seen[1]]
    assert roles == ["system", "user", "assistant", "user"] and seen[1][2]["content"].startswith("What app")


def test_open_the_same_folder_in_vs_code(tmp_path):
    """19:44 report: open a folder, a terminal there, then 'open the same folder in VS Code'."""
    tools, root = folder_tools(tmp_path)
    tools.current_folder = root / "Android" / "loadkom" / "webApp"
    for text, app in (("open the same folder in VS Code", "vscode"), ("open it in explorer", "explorer")):
        tool, args = fastpath.match(text, SETTINGS)
        assert (tool, args["app"]) == ("open_folder_in", app)
        result = tools.call(tool, args)
        assert result.ok and "webApp" in result.text
    assert ("run", f'code "{root / "Android" / "loadkom" / "webApp"}"') in tools.system.done
    assert ("open", str(root / "Android" / "loadkom" / "webApp")) in tools.system.done


# ---------------------------------------------------------------- 19:55-20:07: windows, terminals, VS Code

WINDOWS = [{"hwnd": 101, "pid": 1, "process": "Code", "title": "Welcome - loadkom - Visual Studio Code"},
           {"hwnd": 102, "pid": 1, "process": "Code", "title": "sign-in.component.ts - ui-console - Visual Studio Code"},
           {"hwnd": 201, "pid": 2, "process": "WindowsTerminal", "title": "npm start"},
           {"hwnd": 202, "pid": 3, "process": "cmd", "title": "C:\\Windows\\system32\\cmd.exe"},
           {"hwnd": 301, "pid": 4, "process": "ApplicationFrameHost", "title": "(81) WhatsApp"}]


def window_tools(tmp_path, answers=(), picks=()):
    answers, picks, asked = list(answers), list(picks), []
    system = DryRunSystem(echo=False, open_windows=WINDOWS)
    tools = Tools(SETTINGS, system=system, root=tmp_path,
                  confirm=lambda q: (asked.append(q), answers.pop(0) if answers else False)[1],
                  choose=lambda q, o: (asked.append((q, o)), picks.pop(0) if picks else None)[1])
    return tools, system, asked


def closed(system):
    return [d[1] for d in system.done if d[0] in {"close", "stop"}]


def test_two_vs_code_windows_are_two_choices_plus_all(tmp_path):
    tools, system, asked = window_tools(tmp_path, picks=[2])
    result = tools.call("close_app", {"app": "vs code"})
    question, options = asked[0]
    assert question == "Which vs code window?" and options[-1] == "All 2 of them"
    assert closed(system) == [101, 102] and "Closing 2 vs code windows" in result.text
    assert len(asked) == 1                                   # chosen = done, no "Close …?" afterwards


def test_choosing_a_window_closes_it_without_asking_again(tmp_path):
    """20:06: 'Which whatsapp window?' then 'Close (81) WhatsApp?' asked twice."""
    tools, system, asked = window_tools(tmp_path, picks=[0])
    tools.call("close_app", {"app": "vs code"})
    assert closed(system) == [101] and len(asked) == 1


def test_close_all_the_terminals(tmp_path):
    """19:59:40 'Close all the terminals.' -> 'I don't see terminals open.'"""
    tools, system, asked = window_tools(tmp_path, answers=[True])
    tool, args = fastpath.match("Close all the terminals.", SETTINGS)
    result = tools.call(tool, args)
    assert asked == ["Close all 2 terminal windows?"] and closed(system) == [201, 202]


def test_close_the_terminals_jarvis_opened(tmp_path):
    """19:59:51 'Close all the Windows terminal you just now opened.'"""
    tools, system, asked = window_tools(tmp_path, answers=[True])
    tools.current_folder = tmp_path
    tools.call("open_terminal", {"path": str(tmp_path), "command": "npm start"})
    tools.call("open_terminal", {"path": str(tmp_path), "command": "npm run dev"})
    result = tools.call("close_app", {"app": "all the Windows terminal you just now opened"})
    assert asked == ["Close all 2 terminal windows?"]
    assert [d[0] for d in system.done if d[0] == "stop"] == ["stop", "stop"]   # only ours, with what runs in them
    assert tools.opened_terminals == []


def test_vs_code_already_open_asks_how(tmp_path):
    tools, system, asked = window_tools(tmp_path, picks=[1])
    tools.current_folder = tmp_path
    result = tools.call("open_folder_in", {"path": "this", "app": "vscode"})
    question, options = asked[0]
    assert question.startswith("VS Code is already open.") and options[1] == "Add it to the current window"
    assert ("run", f'code -a "{tmp_path}"') in system.done and "current window" in result.text


def test_vs_code_not_open_just_opens(tmp_path):
    system = DryRunSystem(echo=False, open_windows=[])
    tools = Tools(SETTINGS, system=system, root=tmp_path)
    tools.current_folder = tmp_path
    tools.call("open_folder_in", {"path": "this", "app": "vscode"})
    assert system.done == [("run", f'code "{tmp_path}"')]


def test_now_go_back_to_loadkom(tmp_path):
    """19:57:51 'Now go back to loadkom folder.' opened it in VS Code."""
    from agent.core import Agent
    tools, root = folder_tools(tmp_path)
    tools.current_folder = root / "Android" / "loadkom" / "webApp" / "ui-console"
    seen = []
    tools._navigate = lambda folder: (seen.append(folder), Result_ok())[1]
    agent = Agent(SETTINGS, tools, client=None)
    agent.handle("Now go back to loadkom folder.")
    assert seen == [root / "Android" / "loadkom"]
    agent.handle("go back")
    assert seen[-1] == root / "Android" / "loadkom" / "webApp"


def Result_ok():
    from agent.actions import Result
    return Result("ok")


def test_a_new_command_with_here_is_not_look_inside_it_here():
    """19:58:30 'Open a terminal and do npm start here.' picked 'Look inside it here'."""
    io = VoiceIO(lambda t: None, lambda: "Open a terminal and do npm start here.", show=lambda line: None)
    assert io.choose("Found backend. What would you like?",
                     ["Open it in File Explorer", "Look inside it here", "Open it in VS Code"]) is None
    assert io.redirect == "Open a terminal and do npm start here."


def test_no_did_you_mean_for_the_folder_you_are_in(tmp_path):
    """19:58:47 'Did you mean: open a terminal in P:\\Android\\loadkom\\backend?'"""
    from agent.core import Agent
    tools, root = folder_tools(tmp_path)
    tools.current_folder = root / "Android" / "loadkom" / "backend"
    agent = Agent(SETTINGS, tools, client=None)
    call = {"name": "open_terminal", "arguments": {"path": str(tools.current_folder), "command": "npm stop"}}
    assert agent.check(call, "Open the terminal and do NPM stop") is None


def test_one_word_that_is_not_a_command_ends_the_follow_up():
    from agent.app.brain import FOLLOW_UP_DONE
    from agent.voice.loop import COMMAND
    for word in ("Not.", "Bot.", "Hmm."):
        assert FOLLOW_UP_DONE.match(word) or (len(word.split()) == 1 and not COMMAND.match(word))


# ---------------------------------------------------------------- 20:09-20:14

def test_who_created_you_is_answered_truthfully(tmp_path):
    """20:10:00 'I was created by Anthropic.'"""
    from agent import persona
    settings = {**SETTINGS, "assistant": {"creator": "Ankith"}, "model": "qwen3.5:4b"}
    assert fastpath.match("who created you", settings) == ("who_made_you", {})
    text = Tools(settings, system=DryRunSystem(echo=False), root=tmp_path).call("who_made_you", {}).text
    assert text.startswith("Ankith built me") and "qwen3.5:4b" in text
    assert "not made by Anthropic" in " ".join(persona.prompt_lines(settings))


def test_the_model_knows_today(tmp_path):
    """20:12:03 searched for '…2024'; 20:13:44 'I don't have access to your clock'."""
    from datetime import datetime
    from agent.core import Agent
    prompt = Agent(SETTINGS, Tools(SETTINGS, system=DryRunSystem(echo=False), root=tmp_path), None).system_prompt()
    assert str(datetime.now().year) in prompt and "Right now it is" in prompt
    assert fastpath.match(said("What is the time and date of date and year?"), SETTINGS) == ("get_time", {})


def test_yes_but_is_a_yes():
    """20:12:14 'Yes, but it's 2026, not 24.' -> 'OK, I won't search.'"""
    from agent.understand import yes_or_no
    assert yes_or_no("Yes, but it's 2026, not 24.") is True
    assert yes_or_no("No, don't") is False and yes_or_no("not now") is False
    assert yes_or_no("please") is True and yes_or_no("no please") is False


def test_sleep_inside_a_sentence_and_timers():
    """20:14 'No, go to sleep.' set a 30 min timer; 'Please go to sleep' -> 'no sleep mode'."""
    from agent.voice.loop import wants_goodbye, wants_sleep
    for text in ("Go to sleep.", "No, go to sleep.", "Please go to sleep.", "No, stop the timer and you go to sleep.",
                 "okay Jarvis go to sleep"):
        assert wants_sleep(text), text
    assert not wants_sleep("set a timer for when I go to sleep tonight and also remind me to drink water please")
    assert wants_goodbye("okay, goodbye") and not wants_goodbye("goodbye song")
    assert fastpath.match("Stop the timer", SETTINGS) == ("cancel_timer", {})


def test_cancel_timer(tmp_path):
    tools = Tools(SETTINGS, system=DryRunSystem(echo=False), root=tmp_path)
    assert tools.call("cancel_timer", {}).text == "There's no timer running."
    tools.call("set_timer", {"minutes": 30})
    assert tools.call("cancel_timer", {}).text == "Stopped the timer." and tools.timers == []


def test_unrelated_results_are_skipped(tmp_path):
    """20:12:37 Bing answered with general news headlines."""
    from tests.test_online import NEWS_RSS
    headlines = ('<rss><channel><item><title>Top news today</title><link>https://ndtv.com/x</link>'
                 '<description>Cyber fraud case in Maharashtra</description></item></channel></rss>')
    pages = {"www.bing.com": headlines, "html.duckduckgo.com": "<html></html>",
             "news.google.com": NEWS_RSS.replace("Monsoon session ends early", "Avengers Doomsday trailer out")}
    system = DryRunSystem(echo=False, pages=pages)
    tools = Tools(SETTINGS, system=system, confirm=lambda q: True, root=tmp_path)
    result = tools.call("web_search", {"query": "latest 2026 Avengers movies"})
    assert result.data["source"] == "Google News" and "Avengers" in result.text
    assert "Bing: results weren't about the search" in result.data["problems"]


def test_search_using_google_opens_google():
    assert fastpath.match("search avengers movies using google", SETTINGS) == \
        ("open_website", {"site": "google", "search": "avengers movies"})


# ---------------------------------------------------------------- 20:16-20:28: same tab, near-names, terminals

BROWSER_WINDOWS = [{"hwnd": 11, "pid": 5, "process": "chrome", "title": "primerce - Amazon.in - Google Chrome"},
                   {"hwnd": 12, "pid": 5, "process": "chrome", "title": "Telugu comedy - YouTube - Google Chrome"},
                   {"hwnd": 13, "pid": 6, "process": "Code", "title": "amazon notes - Visual Studio Code"}]


def test_second_amazon_search_uses_the_same_tab(tmp_path):
    """20:27: each search opened another page."""
    system = DryRunSystem(echo=False, open_windows=BROWSER_WINDOWS)
    tools = Tools(SETTINGS, system=system, root=tmp_path)
    result = tools.call("open_website", {"site": "amazon", "search": "trimmers"})
    assert result.text == "Searching amazon for trimmers in the same tab."
    assert system.done == [("same tab", "https://www.amazon.in/s?k=trimmers")]


def test_no_amazon_tab_opens_normally(tmp_path):
    system = DryRunSystem(echo=False, open_windows=BROWSER_WINDOWS[2:])        # only VS Code mentions amazon
    tools = Tools(SETTINGS, system=system, root=tmp_path)
    assert tools.call("open_website", {"site": "amazon", "search": "trimmers"}).text == "Searching amazon for trimmers."
    assert system.done == [("open", "https://www.amazon.in/s?k=trimmers")]


def test_playing_uses_the_youtube_tab(tmp_path):
    from tests.test_from_real_logs import YOUTUBE_PAGE
    system = DryRunSystem(echo=False, open_windows=BROWSER_WINDOWS, pages={"youtube.com/results": YOUTUBE_PAGE})
    tools = Tools(SETTINGS, system=system, confirm=lambda q: True, root=tmp_path)
    tools.call("play_video", {"query": "kesariya"})
    assert ("same tab", "https://www.youtube.com/watch?v=BddP6PYo2gs") in system.done


def test_open_youtube_when_its_open_just_brings_it_forward(tmp_path):
    system = DryRunSystem(echo=False, open_windows=BROWSER_WINDOWS)
    tools = Tools(SETTINGS, system=system, root=tmp_path)
    assert "already open" in tools.call("open_website", {"site": "youtube"}).text
    assert not [d for d in system.done if d[0] == "open"]


def test_find_tab_needs_a_browser():
    from agent.browser_tabs import find_tab
    assert find_tab(BROWSER_WINDOWS, ["amazon"])["hwnd"] == 11
    assert find_tab(BROWSER_WINDOWS[2:], ["amazon"]) is None                    # VS Code isn't a browser


def test_invented_tool_name_goes_to_the_real_one(tmp_path):
    """20:18:10 'I don't have a tool called open_terminal_in.'"""
    tools = Tools(SETTINGS, system=DryRunSystem(echo=False), root=tmp_path)
    tools.current_folder = tmp_path
    result = tools.call("open_terminal_in", {"path": str(tmp_path), "app": "terminal"})
    assert result.ok and "Opened a terminal" in result.text


def test_open_the_terminals_opens_one_here():
    """20:20:32 'Open all the terminals.' -> 'Add it as the app all terminals?'"""
    for text in ("Open all the terminals.", "open a terminal", "open new terminal", "open terminal here"):
        assert fastpath.match(said(text), SETTINGS) == ("open_terminal", {"path": "this"}), text
