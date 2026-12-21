"""The tools the model can call, and the system prompt.

The benchmark uses exactly this list, so the model it picks is tested on the
same choices the real agent will give it. Phase 1 wires each tool to a real action.
"""

SYSTEM_PROMPT = """You are a voice assistant running locally on the user's Windows laptop.
Their words come from speech recognition, so expect missing punctuation and small mistakes.

- When they ask for an action, call the matching tool. Do not ask for confirmation.
- Questions about their own projects, notes or setup: call search_notes.
- Weather: call get_weather. Other current or public information you can't know
  (news, latest versions, scores, prices): call web_search. The user is asked to
  approve both, and you then answer from what they return.
- Small talk, simple maths or general knowledge you already know: answer directly in
  one or two short sentences, without tools.
- If they ask to open an app, game or site you don't see in the lists, still call the
  matching open tool: the agent will look for it and ask the user where it is.
- If they ask for two things, call both tools."""


def _tool(name, description, properties, required):
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required},
        },
    }


def _str(description):
    return {"type": "string", "description": description}


TOOL_SCHEMAS = [
    _tool(
        "run_mode",
        "Set up the computer for a whole activity, using the user's launcher modes: "
        "'Work' (projects, terminals, VS Code, Claude), 'Games' (asks which game), "
        "'Normal use' (browser, downloads).",
        {"mode": {"type": "string", "enum": ["Work", "Games", "Normal use"], "description": "Which mode"}},
        ["mode"],
    ),
    _tool(
        "launch_game",
        "Start one specific game by name.",
        {"game": _str("Game name, e.g. 'Counter-Strike 2'")},
        ["game"],
    ),
    _tool(
        "open_app",
        "Open an installed desktop application.",
        {"app": _str("Application name, e.g. 'VS Code', 'Spotify'")},
        ["app"],
    ),
    _tool(
        "open_website",
        "Open a website in the browser.",
        {"site": _str("Site name or URL, e.g. 'github' or 'https://claude.ai'")},
        ["site"],
    ),
    _tool(
        "search_notes",
        "Search the user's own local notes and documents (their projects, ports, "
        "credentials locations, how-tos). Works offline.",
        {"query": _str("What to look for")},
        ["query"],
    ),
    _tool(
        "web_search",
        "Search the internet. Only for current or public information that isn't in "
        "the user's notes. The user must approve each search.",
        {"query": _str("The search query"), "reason": _str("Why the internet is needed")},
        ["query"],
    ),
    _tool(
        "add_item",
        "Remember a new app, game or website so it can be opened later. Use when the "
        "user asks to add one. If they don't say where it is, leave location empty: "
        "the agent will look for it and ask.",
        {
            "kind": {"type": "string", "enum": ["app", "game", "site"], "description": "What it is"},
            "name": _str("What the user calls it, e.g. 'minecraft'"),
            "location": _str("Path, folder or link, only if the user said one"),
        },
        ["kind", "name"],
    ),
    _tool(
        "get_weather",
        "Current weather and today's forecast for a place, from the internet. The user "
        "must approve it.",
        {"place": _str("City or place, e.g. 'Hyderabad'")},
        ["place"],
    ),
    _tool(
        "set_timer",
        "Start a countdown timer or reminder.",
        {"minutes": {"type": "number", "description": "Length in minutes"}, "label": _str("What it's for")},
        ["minutes"],
    ),
]

TOOL_NAMES = [t["function"]["name"] for t in TOOL_SCHEMAS]
