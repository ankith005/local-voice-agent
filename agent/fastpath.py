"""Commands clear enough to run without asking the model: instant, and always the same.

Only exact matches against your settings count here (after removing filler words like
"please" or "my"). Anything fuzzier goes to the model, which is better at guessing.
"""
import re

from pathlib import Path

from agent.actions import SPECIAL_FOLDERS, WEB_ADDRESS, normalize
from agent.discover import clean_location

MODE_FILLER = {"start", "begin", "switch", "to", "go", "into", "activate", "enable", "open",
               "mode", "setup", "set", "up", "lets", "let's", "i", "want", "time", "for"}
HERE_WORDS = {"that", "it", "here", "there", "this", "this folder", "that folder", "this drive"}

# Words that make "open …" a sentence rather than a name ("open the door to the room").
SENTENCE_WORDS = {"and", "to", "for", "in", "on", "with", "from", "into", "about", "that", "this", "it", "me", "up"}
CLOSE = re.compile(r"^(?:please )?(?:close|quit|exit|kill|shut down|shut)\s+(?:the |my )?(.+?)"
                   r"(?: app| game| window| program)?(?: please)?$")
OPEN = re.compile(r"^(?:please )?(open|launch|start|play|run)\s+(.+?)(?: please)?$")
# "add game minecraft", "add app obs at D:\Tools\OBS", "add website notion in https://notion.so".
# Matched on the original text (paths need their backslashes). The location part only
# counts if it looks like a location, so "add game alice in wonderland" stays one name.
_KIND = r"(game|app|application|program|site|website)"
_WHERE = (r"(?:\s+(?:at|from|in|location|is)\s+((?:[a-z]:|[a-z]\s+drive|\\\\|https?:|steam:|[a-z][a-z0-9+.-]+://).*)"
          r"|\s+(https?://\S+))?")                     # a link may also just follow the name
ADD = re.compile(rf"^\s*(?:please\s+)?(?:add|create|save)\s+(?:a\s+|an\s+|the\s+|my\s+)?{_KIND}\s+(.+?){_WHERE}[.\s]*$",
                 re.I)
# "add an app and name it work teams", "add app name it as work teams", "create a site called notion"
ADD_NAMED = re.compile(rf"^\s*(?:please\s+)?(?:add|create|save)\s+(?:a\s+|an\s+|the\s+|my\s+|new\s+)*{_KIND}"
                       rf"(?:\s+and)?\s+(?:name\s+it|call\s+it|called|named)(?:\s+as)?\s+(.+?){_WHERE}[.\s]*$", re.I)
ADD_BARE = re.compile(rf"^\s*(?:please\s+)?(?:add|create)\s+(?:a\s+|an\s+|new\s+)*{_KIND}[.\s]*$", re.I)
REMOVE = re.compile(rf"^\s*(?:please\s+)?(?:remove|delete|forget)\s+(?:the\s+)?(?:{_KIND}\s+(.+?)|(.+?)\s+{_KIND})[.\s]*$", re.I)
# "add work teams app", "save work teams as a site https://…"
ADD_AFTER = re.compile(rf"^\s*(?:please\s+)?(?:add|create|save)\s+(?:a\s+|an\s+|the\s+|my\s+)?(.+?)\s+"
                       rf"(?:as\s+(?:a\s+|an\s+|my\s+)?)?{_KIND}{_WHERE}[.\s]*$", re.I)
SETUP = re.compile(r"^(?:please\s+)?(?:set\s*up|setup|configure|create)\s+(?:my\s+|a\s+|the\s+)?(.+?)"
                   r"(?:\s+(?:mode|setup))?(?:\s+please)?$")
TIMER = re.compile(r"(?:set (?:a )?timer (?:for )?|timer (?:for )?|remind me in )(\d+(?:\.\d+)?)\s*(?:minutes?|mins?)\b(?:\s+to\s+(.+))?")


CHAIN_LEAD = re.compile(r"^.*?\b(?:open|then|have|has|is|called|named|inside|into|in|find|the|a|an|go to)\s+")


def folder_chain(said):
    """Folder names in the order they're mentioned, from a sentence naming two or more
    '… folder's. [] if it isn't one."""
    if len(re.findall(r"\bfolder\b", said)) < 2:
        return []
    names = []
    for chunk in re.findall(r"([a-z0-9][a-z0-9 _.-]*?)\s+folder\b", said):
        while CHAIN_LEAD.match(chunk):                        # "and then open loadkom" -> "loadkom"
            chunk = CHAIN_LEAD.sub("", chunk, count=1)
        chunk = chunk.strip(" .")
        if chunk and chunk not in {"that", "this", "it", "the", "a"} and len(chunk.split()) <= 3:
            names.append(chunk)
    return names


def _mode_words(text):
    return " ".join(w for w in normalize(text).split() if w not in MODE_FILLER)


def match(text, settings):
    """Returns (tool_name, args) for a clear command, or None to let the model decide."""
    said = normalize(text)
    if not said:
        return None

    # "what's your name", "who are you", "introduce yourself"
    if re.fullmatch(r"(?:hey\s+\w+\s+)?(?:what(?:'s| is) your name|who are you|introduce yourself|"
                    r"tell me about yourself|what should i call you|why are you called \w+)\??", said):
        return "introduce", {}

    # "call yourself Max", "your name is Max now", "change your name to Max", "go back to Jarvis"
    m = re.match(r"^\s*(?:please\s+)?(?:call\s+yourself|rename\s+yourself(?:\s+to)?|change\s+your\s+name\s+to|"
                 r"your\s+(?:new\s+)?name\s+is(?:\s+now)?|i(?:'ll|\s+will)\s+call\s+you)\s+(.+?)"
                 r"(?:\s+now|\s+from\s+now\s+on)?[.!]?\s*$", text, re.I)
    if m and len(m.group(1).split()) <= 3:
        return "rename", {"name": m.group(1).strip()}
    if re.match(r"^\s*(?:go\s+back\s+to|reset\s+(?:your\s+)?name\s+to)\s+(?:being\s+)?jarvis\b"
                r"|^\s*reset\s+your\s+name\s*$", text, re.I):
        return "rename", {"name": "Jarvis"}

    # "add game minecraft [at D:\Games\Minecraft]"
    m = ADD_NAMED.match(text)
    if m:
        args = {"kind": m.group(1).lower(), "name": m.group(2).strip()}
        if m.group(3) or m.group(4):
            args["location"] = (m.group(3) or m.group(4)).strip()
        return "add_item", args
    m = ADD_BARE.match(text)
    if m:                                              # "add an app": the tool asks what to call it
        return "add_item", {"kind": m.group(1).lower(), "name": ""}
    m = REMOVE.match(text)
    if m:
        kind, name = (m.group(1), m.group(2)) if m.group(1) else (m.group(4), m.group(3))
        return "remove_item", {"kind": kind.lower(), "name": name.strip()}
    m, after = ADD.match(text), None
    if not m:
        m = after = ADD_AFTER.match(text)
    if m:
        kind, name = (m.group(2), m.group(1)) if after else (m.group(1), m.group(2))
        args = {"kind": kind.lower(), "name": name.strip()}
        location = m.group(3) or m.group(4)
        if location:
            args["location"] = location.strip()
        return "add_item", args

    # "set up work", "setup my study mode"
    m = SETUP.match(said)
    if m and len(m.group(1).split()) <= 3:
        return "setup_mode", {"name": m.group(1).strip()}

    # "start work", "work mode please", "switch to games"
    core = _mode_words(said)
    for mode in settings.get("modes") or {}:
        if core and core == _mode_words(mode):
            return "run_mode", {"mode": mode}

    # "open a terminal here", "run terminal here", "run this", "run this project", "run it"
    if re.match(r"^\s*(?:please\s+)?(?:open|run|start|launch)\s+(?:a\s+|the\s+)?(?:terminal|cmd|command\s+prompt)"
                r"(?:\s+(?:here|in\s+(?:here|this|that|it|there)))?\s*$", text, re.I):
        return "open_terminal", {"path": "this"}
    if re.match(r"^\s*(?:please\s+)?(?:run|start)\s+(?:this|it|the\s+project|this\s+project)\b", text, re.I):
        return "run_project", {"path": "this"}

    # "open a terminal", "open the terminals", "open new terminal": in the folder you're in
    if re.fullmatch(r"(?:open|start|launch)\s+(?:a\s+|an\s+|the\s+|new\s+|all\s+(?:the\s+)?)*"
                    r"(?:terminals?|cmd|command prompt|powershell|consoles?)(?:\s+windows?)?(?:\s+(?:here|there))?", said):
        return "open_terminal", {"path": "this"}

    # "go back", "go up a level", "go back to loadkom folder", "go into the backend folder"
    if re.fullmatch(r"(?:go|get)\s+(?:back|up)(?:\s+(?:one|a)\s+(?:level|folder))?|back|up one level", said):
        return "open_folder", {"path": "up"}
    m = re.match(r"^(?:go|get|move|switch)\s+(?:back\s+)?(?:to|into|in)\s+(?:the\s+)?(.+?)(?:\s+folder)?$", text.strip(), re.I)
    if m and not re.match(r"^(?:sleep|bed)$", m.group(1), re.I):
        return "open_folder", {"path": m.group(1).strip()}

    # "open the same folder in vs code", "open it in explorer", "open android folder in a terminal"
    m = re.match(r"^(?:please\s+)?(?:open|show|launch)\s+(?:up\s+)?(.+?)\s+(?:in|with|using)\s+"
                 r"(vs ?code|visual studio code|code|(?:the\s+|file\s+)?explorer|(?:a\s+|the\s+)?terminal|cmd|powershell)$",
                 text.strip(), re.I)
    if m:
        target = re.sub(r"\s+(?:folder|project|directory)$", "", m.group(1), flags=re.I).strip()
        target = re.sub(r"^(?:the|my)\s+", "", target, flags=re.I) or "this"
        where = m.group(2).lower()
        app = "terminal" if re.search(r"terminal|cmd|powershell", where) else "explorer" if "explorer" in where else "vscode"
        return "open_folder_in", {"path": target, "app": app}

    # "open webApp in that", "select loadkom folder in Android", "... and give the list"
    m = re.match(r"^\s*(?:now\s+)?(?:please\s+)?(open|select|go\s+(?:in)?to|enter|show)\s+(?:the\s+)?(.+?)"
                 r"(?:\s+folder)?\s+(?:in|inside|within|under)\s+(?:the\s+)?(.+?)(?:\s+folder)?"
                 r"(\s+and\s+(?:give|show)?\s*(?:me\s+)?(?:the\s+)?list(?:\s+it)?|\s+and\s+list(?:\s+it)?)?\s*$",
                 text, re.I)
    if m and len(m.group(2).split()) <= 4 and len(m.group(3).split()) <= 4:
        verb, child, parent, want_list = m.group(1).lower(), m.group(2).strip(), m.group(3).strip(), m.group(4)
        here = normalize(parent) in HERE_WORDS
        # Only clearly about folders: "in that", the word "folder", or select/go to/enter.
        # ("open spotify in browser" is not a folder inside a folder.)
        if here or re.search(r"\bfolder\b", text, re.I) or verb in {"select", "enter"} or verb.startswith("go"):
            tool = "list_folder" if want_list else "open_folder"
            return (tool, {"path": child, "inside": "that"}) if here else (tool, {"path": f"{parent}/{child}"})

    # "list P:", "what's in the android folder", "show folders in P:"
    m = re.match(r"^\s*(?:please\s+)?(?:list|what'?s\s+in|what\s+is\s+in|show\s+(?:me\s+)?(?:the\s+)?"
                 r"(?:folders|files|contents)\s+(?:in|of))\s+(?:the\s+|my\s+)?(?:folders?\s+in\s+)?(.+?)\s*$",
                 text, re.I)
    if m and len(m.group(1).split()) <= 5:
        return "list_folder", {"path": m.group(1).strip().strip('"')}

    # "find my backend folder", "search android folder": find it in allowed folders and show it
    m = re.match(r"^\s*(?:please\s+)?(?:search|find|locate)(?:\s+for)?\s+(?:the\s+|my\s+)?(.+?)\s+folder\s*$", text, re.I)
    if m and len(m.group(1).split()) <= 4:
        return "open_folder", {"path": m.group(1).strip()}

    # "open android folder and then open loadkom folder, there you will have web app folder,
    # inside it ui console folder": a chain of folders, followed in order
    names = folder_chain(re.sub(r"[^a-z0-9 _.\-]+", " ", text.lower()))   # not `said`: it drops "app"
    if len(names) >= 2:
        return "open_folder", {"path": "/".join(names)}

    # "open P:", "open downloads", "open folder P:\Projects": show it in Explorer
    m = re.match(r"^\s*(?:please\s+)?(?:open|show)\s+(?:the\s+|my\s+)?(?:folder\s+)?(.+?)(?:\s+folder)?\s*$", text, re.I)
    if m:
        target = m.group(1).strip().strip('"')
        said_folder = re.search(r"\bfolder\b", text, re.I) and not set(normalize(target).split()) & SENTENCE_WORDS
        if target.lower() in SPECIAL_FOLDERS or re.fullmatch(r"[a-zA-Z]:[\\/]?.*|[a-zA-Z]\s+drive", target) \
                or (len(target) > 3 and Path(clean_location(target)).is_dir()) or said_folder:
            return "open_folder", {"path": target}

    # "search songs on youtube", "open youtube and search for songs", "search youtube for songs"
    sites = "youtube|google|github|wikipedia|spotify|amazon|chrome|browser|the browser|the web|brave|edge"
    polite = r"(?:(?:can|could|would|will) you |please )?"
    m = (re.match(rf"^{polite}(?:open |go to )?({sites})(?: and)? (?:search|look up|find|play)(?: for)? (.+)$", said)
         or re.match(rf"^{polite}(?:search|look up|find|play)(?: for)? (?:the )?(.+?) (?:on|in|from|using|with) ({sites})$", said)
         or re.match(rf"^{polite}search ({sites}) for (.+)$", said))
    if m:
        a, b = m.group(1), m.group(2)
        site, query = (a, b) if a in sites.split("|") else (b, a)
        if site == "youtube" and re.search(r"\bplay\b", said):     # "play X on youtube": play it
            return "play_video", {"query": query}
        return "open_website", {"site": site, "search": query}

    # "close endless space 2", "quit spotify", "exit the game": never confused with opening
    m = CLOSE.match(said)
    if m and m.group(1).strip() not in {"listening", "it", "this", "that", ""}:
        return "close_app", {"app": m.group(1).strip()}

    # "open teams in chrome", "open youtube in browser": the browser part isn't the name
    in_browser = re.search(r"\s+(?:in|on|using|with)\s+(?:(?:google\s+)?chrome|(?:the\s+|my\s+)?browser|brave|edge|"
                           r"firefox)$", said)
    if in_browser:
        said = said[:in_browser.start()]

    # "open spotify", "launch counter strike 2", "open claude.ai"
    m = OPEN.match(said)
    if m:
        target = m.group(2).strip()
        for tool, table, key in (("launch_game", "games", "game"), ("open_app", "apps", "app"),
                                 ("open_website", "sites", "site")):
            for name in settings.get(table) or {}:
                if target == normalize(name):
                    return tool, {key: name}
        # Not listed: a short name after "open"/"launch"/"play" goes to find-or-ask directly.
        verb = m.group(1)
        if in_browser and target and not set(target.split()) & SENTENCE_WORDS:
            return "open_website", {"site": target}       # "open teams in chrome": a website
        if target and verb in {"open", "launch", "play"} and len(target.split()) <= 5 \
                and not set(target.split()) & SENTENCE_WORDS:
            if WEB_ADDRESS.fullmatch(target.replace(" ", "")):
                return "open_website", {"site": target.replace(" ", "")}
            if verb in {"launch", "play"}:
                return "launch_game", {"game": target}
            return "open_app", {"app": target}

    # "stop the timer", "cancel all timers"
    if re.search(r"\b(?:stop|cancel|clear|remove|delete|kill)\s+(?:the\s+|my\s+|all\s+(?:the\s+)?|that\s+)?"
                 r"(?:timers?|reminders?|alarms?)\b", said):
        return "cancel_timer", {}
    # "what time is it", "what's the date today", "what day is it": ends like a question about now
    if re.match(r"^(?:what|tell me|whats)\b", said) and re.search(r"\b(?:time|date|day|year)\b", said) \
            and re.search(r"\b(?:time|date|day|year|today|now|it|is it)$", said) and len(said.split()) <= 10:
        return "get_time", {}
    # "who created you", "who made you", "who built you"
    if re.fullmatch(r"(?:hey\s+\w+\s+)?who (?:created|made|built|developed|programmed|designed) you\??", said):
        return "who_made_you", {}

    # "set a timer for 10 minutes", "remind me in 25 minutes to stretch"
    m = TIMER.search(said)
    if m:
        args = {"minutes": float(m.group(1))}
        if m.group(2):
            args["label"] = m.group(2).strip()
        return "set_timer", args

    return None
