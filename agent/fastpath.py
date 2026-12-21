"""Commands clear enough to run without asking the model: instant, and always the same.

Only exact matches against your settings count here (after removing filler words like
"please" or "my"). Anything fuzzier goes to the model, which is better at guessing.
"""
import re

from agent.actions import WEB_ADDRESS, normalize

MODE_FILLER = {"start", "begin", "switch", "to", "go", "into", "activate", "enable", "open",
               "mode", "setup", "set", "up", "lets", "let's", "i", "want", "time", "for"}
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
TIMER = re.compile(r"(?:set (?:a )?timer (?:for )?|timer (?:for )?|remind me in )(\d+(?:\.\d+)?)\s*(?:minutes?|mins?)\b(?:\s+to\s+(.+))?")


def _mode_words(text):
    return " ".join(w for w in normalize(text).split() if w not in MODE_FILLER)


def match(text, settings):
    """Returns (tool_name, args) for a clear command, or None to let the model decide."""
    said = normalize(text)
    if not said:
        return None

    # "add game minecraft [at D:\Games\Minecraft]"
    m = ADD.match(text)
    if m:
        args = {"kind": m.group(1).lower(), "name": m.group(2).strip()}
        if m.group(3):
            args["location"] = m.group(3).strip()
        return "add_item", args

    # "start work", "work mode please", "switch to games"
    core = _mode_words(said)
    for mode in settings.get("modes") or {}:
        if core and core == _mode_words(mode):
            return "run_mode", {"mode": mode}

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
