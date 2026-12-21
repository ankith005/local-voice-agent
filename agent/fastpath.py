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
OPEN = re.compile(r"^(?:please )?(open|launch|start|play|run)\s+(.+?)(?: please)?$")
# "add game minecraft", "add app obs at D:\Tools\OBS", "add website notion in https://notion.so".
# Matched on the original text (paths need their backslashes). The location part only
# counts if it looks like a location, so "add game alice in wonderland" stays one name.
ADD = re.compile(
    r"^\s*(?:please\s+)?add\s+(?:a\s+|an\s+|the\s+|my\s+)?(game|app|application|program|site|website)\s+(.+?)"
    r"(?:\s+(?:at|from|in|location)\s+((?:[a-z]:|[a-z]\s+drive|\\\\|https?:|steam:|[a-z][a-z0-9+.-]+://).*))?[.\s]*$",
    re.I,
)
SETUP = re.compile(r"^(?:please\s+)?(?:set\s*up|setup|configure|create)\s+(?:my\s+|a\s+|the\s+)?(.+?)"
                   r"(?:\s+(?:mode|setup))?(?:\s+please)?$")
TIMER = re.compile(r"(?:set (?:a )?timer (?:for )?|timer (?:for )?|remind me in )(\d+(?:\.\d+)?)\s*(?:minutes?|mins?)\b(?:\s+to\s+(.+))?")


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

    # "call yourself Max", "your name is Max now", "change your name to Max", "go back to Shiro"
    m = re.match(r"^\s*(?:please\s+)?(?:call\s+yourself|rename\s+yourself(?:\s+to)?|change\s+your\s+name\s+to|"
                 r"your\s+(?:new\s+)?name\s+is(?:\s+now)?|i(?:'ll|\s+will)\s+call\s+you)\s+(.+?)"
                 r"(?:\s+now|\s+from\s+now\s+on)?[.!]?\s*$", text, re.I)
    if m and len(m.group(1).split()) <= 3:
        return "rename", {"name": m.group(1).strip()}
    if re.match(r"^\s*(?:go\s+back\s+to|reset\s+(?:your\s+)?name\s+to)\s+(?:being\s+)?shiro\b"
                r"|^\s*reset\s+your\s+name\s*$", text, re.I):
        return "rename", {"name": "Shiro"}

    # "add game minecraft [at D:\Games\Minecraft]"
    m = ADD.match(text)
    if m:
        args = {"kind": m.group(1).lower(), "name": m.group(2).strip()}
        if m.group(3):
            args["location"] = m.group(3).strip()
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

    # "open P:", "open downloads", "open folder P:\Projects": show it in Explorer
    m = re.match(r"^\s*(?:please\s+)?(?:open|show)\s+(?:the\s+|my\s+)?(?:folder\s+)?(.+?)(?:\s+folder)?\s*$", text, re.I)
    if m:
        target = m.group(1).strip().strip('"')
        said_folder = re.search(r"\bfolder\b", text, re.I) and not set(normalize(target).split()) & SENTENCE_WORDS
        if target.lower() in SPECIAL_FOLDERS or re.fullmatch(r"[a-zA-Z]:[\\/]?.*|[a-zA-Z]\s+drive", target) \
                or (len(target) > 3 and Path(clean_location(target)).is_dir()) or said_folder:
            return "open_folder", {"path": target}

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
        if target and verb in {"open", "launch", "play"} and len(target.split()) <= 5 \
                and not set(target.split()) & SENTENCE_WORDS:
            if WEB_ADDRESS.fullmatch(target.replace(" ", "")):
                return "open_website", {"site": target.replace(" ", "")}
            if verb in {"launch", "play"}:
                return "launch_game", {"game": target}
            return "open_app", {"app": target}

    # "set a timer for 10 minutes", "remind me in 25 minutes to stretch"
    m = TIMER.search(said)
    if m:
        args = {"minutes": float(m.group(1))}
        if m.group(2):
            args["label"] = m.group(2).strip()
        return "set_timer", args

    return None
