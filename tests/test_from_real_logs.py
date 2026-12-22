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
    assert tools.call(tool, args).text == "Forgot work teams."         # tidied to 'work teams' on start
    assert tools.settings["apps"] == {}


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
    tools, system, asked = window_tools(tmp_path, answers=[True, True, True])
    tools.current_folder = tmp_path
    tools.call("open_terminal", {"path": str(tmp_path), "command": "npm start"})
    tools.call("open_terminal", {"path": str(tmp_path), "command": "npm run dev"})
    assert asked[0].startswith("Run 'npm start' in a terminal")     # commands said outside a routine ask first
    result = tools.call("close_app", {"app": "all the Windows terminal you just now opened"})
    assert asked[2:] == ["Close all 2 terminal windows?"]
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


# ---------------------------------------------------------------- 20:35-20:44

def autorun_tools(tmp_path, confirm=True):
    root = tmp_path / "P"
    for sub in ("Auto Run/daily-launcher", "Auto Run/fpgiPlus", "Auto Run/tests", "Android/loadkom"):
        (root / sub).mkdir(parents=True)
    system = DryRunSystem(echo=False)
    tools = Tools(SETTINGS, system=system, confirm=lambda q: confirm, choose=lambda q, o: 0, root=tmp_path)
    tools.permissions.allow_for_now(root)
    return tools, system, root


def test_p_drive_is_the_drive_not_an_app():
    """20:35:57 'Open p-drive' -> 'I found Recovery Drive in your Start menu'."""
    for text in ("Open p-drive,", "Just open the p-drive.", "open the P drive"):
        tool, args = fastpath.match(said(text), SETTINGS)
        assert tool == "open_folder", text
    from agent.discover import clean_location
    assert clean_location("p-drive") == "P:\\"


def test_the_folder_called_autorun(tmp_path):
    """20:37:25 'Open the folder called AutoRun.' -> 'Found P:\\Auto Run. Is that it?'"""
    tools, system, root = autorun_tools(tmp_path, confirm=False)
    assert fastpath.match(said("Open the folder called AutoRun."), SETTINGS) == ("open_folder", {"path": "AutoRun"})
    assert tools._folder_for("AutoRun") == root / "Auto Run"          # exact: no "Is that it?"


def test_open_a_folder_and_delete_one_in_it(tmp_path):
    """20:38:47 'Open AutoRun folder and delete test folder in that.'"""
    from agent.core import Agent
    tools, system, root = autorun_tools(tmp_path)
    agent = Agent(SETTINGS, tools, client=None)
    reply = agent.handle("Open AutoRun folder and delete test folder in that.")
    assert ("recycle", str(root / "Auto Run" / "tests")) in system.done
    assert "Recycle Bin" in reply.text and tools.current_folder == root / "Auto Run"


def test_create_a_folder_here(tmp_path):
    from agent.core import Agent
    tools, system, root = autorun_tools(tmp_path)
    tools.current_folder = root / "Auto Run"
    reply = Agent(SETTINGS, tools, client=None).handle("create a new folder called Testing in that folder")
    assert ("make folder", str(root / "Auto Run" / "Testing")) in system.done and reply.text.startswith("Created")


def test_deleting_asks_and_refuses_outside_allowed_places(tmp_path):
    tools, system, root = autorun_tools(tmp_path, confirm=False)
    tools.current_folder = root / "Auto Run"
    assert tools.call("delete_folder", {"name": "tests"}).text == "OK, I'll leave it."
    assert not [d for d in system.done if d[0] == "recycle"]
    elsewhere = tmp_path / "other"
    (elsewhere / "x").mkdir(parents=True)
    tools.current_folder = elsewhere
    assert "not allowed" in tools.call("delete_folder", {"name": "x"}).text


def test_yes_and_runs_the_rest_afterwards():
    """20:37:37 'Yes, and create a new folder called Testing in that folder.'"""
    io = VoiceIO(lambda t: None, lambda: "Yes, and create a new folder called Testing in that folder.",
                 show=lambda line: None)
    assert io.confirm("Found P:\\Auto Run. Is that it?") is True
    assert io.then == "create a new folder called Testing in that folder."


def test_search_again_stays_on_amazon(tmp_path):
    """20:41:46 'Now search for projectors.' -> a web search."""
    from agent.core import Agent
    system = DryRunSystem(echo=False)
    tools = Tools(SETTINGS, system=system, root=tmp_path)
    agent = Agent(SETTINGS, tools, client=None)
    agent.handle("Open Amazon and search for trimmers")
    agent.handle("Now search for projectors.")
    assert system.done[-1] == ("open", "https://www.amazon.in/s?k=projectors")
    assert fastpath.match("search the amazon for projectors", SETTINGS) == \
        ("open_website", {"site": "amazon", "search": "projectors"})


def test_wishlist_is_refused_plainly(tmp_path):
    """20:42:11 'Add a projector to the wishlist.' -> 'What's its web address?'"""
    from agent.core import Agent
    agent = Agent(SETTINGS, Tools(SETTINGS, system=DryRunSystem(echo=False), root=tmp_path), client=None)
    result = agent.check({"name": "add_item", "arguments": {"kind": "site", "name": "projector"}},
                         "Add a projector to the wishlist")
    assert result is not None and "can't add things to a cart or wishlist" in result.text


def test_close_youtube_tabs_in_chrome(tmp_path):
    """20:43 'Close YouTube tabs in Chrome.' -> 'I don't see youtube tabs in chrome open.'"""
    windows = [{"hwnd": 1, "pid": 5, "process": "chrome", "title": "songs - YouTube - Google Chrome"},
               {"hwnd": 2, "pid": 5, "process": "chrome", "title": "projectors - Amazon.in - Google Chrome"},
               {"hwnd": 3, "pid": 6, "process": "msedge", "title": "x - YouTube - Microsoft Edge"}]
    system = DryRunSystem(echo=False, open_windows=windows)
    system.tabs = {1: ["songs - YouTube", "Gmail", "Kesariya - YouTube"], 2: ["projectors - Amazon.in", "a - YouTube"],
                   3: ["x - YouTube"]}
    asked = []
    tools = Tools(SETTINGS, system=system, confirm=lambda q: (asked.append(q), True)[1], root=tmp_path)
    tool, args = fastpath.match(said("Close YouTube tabs in Chrome."), SETTINGS)
    result = tools.call(tool, args)
    assert asked[0].startswith("Close the youtube tabs in Chrome?") and result.text == "Closed 3 tabs."
    assert system.tabs[1] == ["Gmail"] and system.tabs[2] == ["projectors - Amazon.in"]
    assert system.tabs[3] == ["x - YouTube"]                              # Edge wasn't asked for


def test_close_all_tabs_except_asks_which(tmp_path):
    windows = [{"hwnd": 1, "pid": 5, "process": "chrome", "title": "songs - YouTube - Google Chrome"}]
    system = DryRunSystem(echo=False, open_windows=windows)
    system.tabs = {1: ["songs - YouTube", "Gmail", "trimmers - Amazon.in"]}
    tools = Tools(SETTINGS, system=system, confirm=lambda q: True, ask=lambda q: "youtube", root=tmp_path)
    tool, args = fastpath.match(said("Close all the tabs in Chrome except for..."), SETTINGS)
    assert args["keep"] == "?"
    tools.call(tool, args)
    assert system.tabs[1] == ["songs - YouTube"]


# ---------------------------------------------------------------- 20:51-20:53

def test_open_the_pdriven_comma_create_a_folder(tmp_path):
    """20:52:29 'Open the pdriven, create the folder called tests.'"""
    from agent.core import Agent
    tools, system, root = autorun_tools(tmp_path)
    tools._folder_for = lambda path, inside=None, search_elsewhere=True: root if "driv" in path else None
    reply = Agent(SETTINGS, tools, client=None).handle("Open the pdriven, create the folder called tests.")
    assert ("make folder", str(root / "tests.")) not in system.done
    assert ("make folder", str(root / "tests")) in system.done and reply.text.startswith("Created")


def test_open_the_p_drive_at_a_menu_is_a_new_command():
    """20:52:44 'Open the P-Drive.' picked 'Search another folder or drive'."""
    io = VoiceIO(lambda t: None, lambda: "Open the P-Drive.", show=lambda line: None)
    pick = io.choose("I couldn't find it. What would you like?",
                     ["Look inside P:\\ and pick it from a list", "Search another folder or drive", "Cancel"])
    assert pick is None and io.redirect == "Open the P-Drive."


def test_create_a_folder_there_is_not_a_work_setup():
    """20:53:05 'Create a test folder there.' -> 'Which project folder?'"""
    assert fastpath.match("Create a test folder there", SETTINGS) == ("create_folder", {"name": "test", "inside": "there"})
    assert fastpath.match("Just create a test folder", SETTINGS) == ("create_folder", {"name": "test"})
    assert fastpath.match("create my study mode", SETTINGS)[0] == "setup_mode"


def test_dont_search_leave_it_cancels():
    """20:53:42 "Don't search, leave it." was taken as a folder name."""
    import pytest
    from agent.understand import Cancelled, is_cancel
    assert is_cancel("Don't search, leave it.") and not is_cancel("leave it open")
    io = VoiceIO(lambda t: None, lambda: "Don't search, leave it.", show=lambda line: None)
    with pytest.raises(Cancelled):
        io.ask("Which folder are your projects in?")


# ---------------------------------------------------------------- 20:53-20:59

def test_open_the_p_folder_and_create_a_folder_there(tmp_path):
    """20:54:38 'Open the P folder and create a test folder there.' -> 'Which project folder?'"""
    from agent.core import Agent
    tools, system, root = autorun_tools(tmp_path)
    tools._folder_for = lambda path, inside=None, search_elsewhere=True: root if path.lower().startswith("p") else None
    reply = Agent(SETTINGS, tools, client=None).handle("Open the P folder and create a test folder there.")
    assert ("make folder", str(root / "test")) in system.done and reply.text.startswith("Created")


def test_unclear_answer_then_silence_does_not_open_it():
    """20:55:23 'Leave it close.' then silence -> opened P:\\ anyway."""
    import pytest
    from agent.understand import Cancelled
    answers = iter(["Leave it close.", ""])
    io = VoiceIO(lambda t: None, lambda: next(answers), show=lambda line: None)
    with pytest.raises(Cancelled):
        io.choose("Found P:\\. What would you like?",
                  ["Open it in File Explorer", "Look inside it here", "Open it in VS Code"])
    silent = VoiceIO(lambda t: None, lambda: "", show=lambda line: None)   # just silence: the usual thing
    assert silent.choose("Found P:\\. What would you like?", ["Open it in File Explorer", "Look inside it here"]) is None


def test_empty_the_recycle_bin(tmp_path):
    """20:57:25 'Clear the recycle bin,' -> 'I don't have a tool'."""
    tools, system, _ = autorun_tools(tmp_path)
    assert fastpath.match("Clear the recycle bin", SETTINGS) == ("empty_recycle_bin", {})
    assert fastpath.match("empty the trash", SETTINGS) == ("empty_recycle_bin", {})
    tools.confirm = lambda q: False
    assert "alone" in tools.call("empty_recycle_bin", {}).text and ("empty recycle bin", "") not in system.done
    tools.confirm = lambda q: True
    assert tools.call("empty_recycle_bin", {}).text == "Emptied the Recycle Bin."
    assert ("empty recycle bin", "") in system.done


def test_your_name_is_not_jarvis(tmp_path):
    """20:59:16 "What's my name?" -> 'Your name is Jarvis.'; 'Call me, Ankit.' -> a made-up tool 'ren'."""
    from agent import persona
    tools, system, _ = autorun_tools(tmp_path)
    tools.settings = {**SETTINGS, "assistant": {"creator": "R.Ankith Rao"}}
    assert fastpath.match("What's my name?", SETTINGS) == ("user_name", {})
    assert "don't know your name" in tools.call("user_name", {}).text
    assert "not Jarvis" in " ".join(persona.prompt_lines(tools.settings))
    assert fastpath.match("Call me, Ankit.", SETTINGS) == ("set_user_name", {"name": "Ankit"})
    assert fastpath.match("my name is Ankit", SETTINGS) == ("set_user_name", {"name": "Ankit"})
    assert fastpath.match("call me back later", SETTINGS) is None or \
        fastpath.match("call me back later", SETTINGS)[0] != "set_user_name"
    assert "Ankith" in tools.call("set_user_name", {"name": "Ankit"}).text   # spelled like the creator's name
    assert tools.call("user_name", {}).text == "You're Ankith."
    assert "The user's name is Ankith." in persona.prompt_lines(tools.settings)



# ---------------------------------------------------------------- 21:15-22:28 and 18:09

def test_a_long_prompt_never_stops_jarvis(tmp_path):
    """18:09:14 'the prompt is longer than the context length' stopped the brain."""
    from agent.llm import LLM
    from agent.tools import MODEL_TOOLS, TOOL_SCHEMAS
    import json
    assert len(json.dumps(MODEL_TOOLS)) < 0.85 * len(json.dumps(TOOL_SCHEMAS))       # less to send every time
    sizes = []
    class Ollama:
        def chat(self, **kw):
            sizes.append(kw["options"]["num_ctx"])
            if kw["options"]["num_ctx"] < 16384:
                raise RuntimeError("the prompt is longer than the context length currently available to the model")
            return {"message": {"content": "ok"}}
    llm = LLM(Ollama(), "m")
    assert llm.options["num_ctx"] == 8192
    llm.chat([{"role": "user", "content": "hi"}])
    assert sizes == [8192, 16384]


def test_the_brain_keeps_going_after_an_error(tmp_path):
    from agent.app.brain import Brain
    said = []
    brain = Brain({"apps": {}, "games": {}, "sites": {}, "modes": {}}, lambda *a, **k: None, log=lambda *a: None)
    brain.agent = type("A", (), {"handle": lambda self, t: (_ for _ in ()).throw(RuntimeError("prompt is longer than the context length"))})()
    brain.tools = type("T", (), {"use": lambda self, *a: None})()
    brain._say = lambda text, source: said.append(text)
    brain.handle("what's the latest sports news", "chat")
    assert said == ["Sorry, my AI model ran out of room with that one. I'm still here, try again."]


def test_a_website_answer_for_an_app(tmp_path):
    """21:16:23 'Open Prime Video' -> 'Where is it?' -> 'www.primevideo.com' -> "I couldn't find anything"."""
    from agent.actions import website
    assert website("www.primevideo.com") == "https://www.primevideo.com"
    assert website("primevideo dot com") == "https://primevideo.com"
    assert website("notepad.exe") is None and website("C:/x/y.com") is None
    tools, system, _ = autorun_tools(tmp_path)
    tools.ask = lambda q: "www.primevideo.com"
    tools.shortcut_folders = []
    tools._find_start_apps = lambda name: []
    assert tools.call("open_app", {"app": "prime video"}).ok
    assert tools.settings["apps"]["prime video"] == "https://www.primevideo.com"


def test_open_a_web_address_on_google(tmp_path):
    """21:16:52 'Open primevideo.com on Google.' searched Google for it."""
    tools, system, _ = autorun_tools(tmp_path)
    assert tools.call("open_website", {"site": "google", "search": "primevideo.com"}).text == "Opening primevideo.com."
    assert ("open", "https://primevideo.com") in system.done


def test_fillers_and_cut_off_words(tmp_path):
    """22:20:13 'Yeah, open, uhm, op-' -> "I don't know the app 'uhm op'"."""
    from agent.core import Agent
    tools, system, _ = autorun_tools(tmp_path)
    seen = []
    class Model:
        def chat(self, **kw):
            seen.append(kw["messages"][-1]["content"])
            return {"message": {"content": "Open what?"}}
    Agent(SETTINGS, tools, client=Model()).handle("Yeah, open, uhm, op-")
    assert seen == ["open"]


def test_close_the_tabs_related_to_amazon():
    """22:23:29 'Close the tabs related to Amazon.' -> "I don't see tabs related to amazon open"."""
    assert fastpath.match("Close the tabs related to Amazon", SETTINGS) == ("close_tabs", {"site": "amazon"})


def test_what_can_you_do_and_new_modes():
    """21:18:31 'Tell me what can you do on my system.' -> the introduction; 17:42:16 'I want to build a new mode.'"""
    assert fastpath.match("Tell me what can you do on my system", SETTINGS) == ("help", {})
    assert fastpath.match("I want to build a new mode", SETTINGS) == ("open_routines", {})


def test_other_ways_of_asking_what_jarvis_does_get_the_help_list():
    """00:58 (JarvisTest) 'What you do?' went to the model, which listed abilities by itself."""
    for said in ("What you do?", "what do you do", "What are you?", "what can you do for me",
                 "what are your features", "what is your purpose"):
        assert fastpath.match(said, SETTINGS) == ("help", {}), said
    assert fastpath.match("what are you doing", SETTINGS) != ("help", {})


def test_the_model_is_told_to_use_help_and_not_invent_abilities():
    from agent.tools import SYSTEM_PROMPT
    assert "call help" in SYSTEM_PROMPT and "Never claim an" in SYSTEM_PROMPT
