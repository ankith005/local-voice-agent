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
- Folders on their computer ("open the android folder", "find my backend folder",
  "what's in P:"): use open_folder or list_folder with the folder's name; the agent
  finds it. "search X" means the web unless they say folder, file or drive.
- "Run this", "run the project", "start it": run_project (not run_mode). "Open a
  terminal here": open_terminal. run_mode is only for named setups like "start work".
- "Search songs on YouTube", "open YouTube and search for X": open_website with search.
  "Search X using/with/on Google" (or "do the same search on Google"): open_website with site
  google and the search, so it opens in the browser.
  "Play X", "play X on YouTube", "open YouTube and play X": play_video.
- "Close", "quit", "exit", "shut" an app or game: close_app. Never open or launch
  anything when they ask to close it.
- If they ask for two things, call both tools.
- You can open pages and search sites, but you can't click, buy, add to cart, log in or type
  inside websites or apps. If asked, say so in one sentence and offer the search instead.
- Your answers are spoken aloud. Talk like a person: one to three short sentences, no
  lists, no headings, no bold or other markdown, no emojis."""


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
        "Start a whole activity setup the user has, e.g. 'Work' (their projects, "
        "terminals, editor, sites). Call it even if the mode isn't listed yet: the agent "
        "will offer to set it up.",
        {"mode": _str("Mode name, e.g. 'Work'")},
        ["mode"],
    ),
    _tool(
        "setup_mode",
        "Create or redo an activity setup (like 'Work') by asking the user which projects "
        "and apps it should open. Use when they ask to set up, configure or change a mode.",
        {"name": _str("Mode name, e.g. 'Work'")},
        ["name"],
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
        "play_video",
        "Play a song or video on YouTube (the top result). For 'play X', 'play X on YouTube'.",
        {"query": _str("What to play, e.g. 'kesariya song'")},
        ["query"],
    ),
    _tool(
        "close_app",
        "Close an open app or game window (asks the user first). For 'close', 'quit', 'exit'.",
        {"app": _str("App or game name, e.g. 'Endless Space 2', 'Spotify'")},
        ["app"],
    ),
    _tool(
        "open_website",
        "Open a website in the browser, or search inside it (YouTube, Google, GitHub, "
        "Wikipedia, Spotify, Amazon) when the user says what to search for.",
        {"site": _str("Site name or URL, e.g. 'github' or 'https://claude.ai'"),
         "search": _str("Only if they want to search the site: what to search for, e.g. 'songs'")},
        ["site"],
    ),
    _tool(
        "open_folder",
        "Find a folder and let the user open it in File Explorer or look through it step "
        "by step. Accepts a path, a drive ('P:'), downloads/documents/desktop/pictures/"
        "videos/music, a folder name ('android'), or 'parent/child' ('android/loadkom').",
        {"path": _str("Path, drive, or folder name"),
         "inside": _str("Only when the user says 'in that/it/here' or names a parent: "
                        "'that', or the parent folder's name")},
        ["path"],
    ),
    _tool(
        "open_folder_in",
        "Open a folder directly in VS Code, File Explorer or a terminal. 'The same folder', "
        "'that folder', 'it' mean the folder used last.",
        {"path": _str("Folder name or path, or 'this' for the folder used last"),
         "app": {"type": "string", "enum": ["vscode", "explorer", "terminal"], "description": "Where to open it"}},
        ["path", "app"],
    ),
    _tool(
        "list_folder",
        "Tell the user what's inside a folder (folder and file names). Use for 'list', "
        "'what's in', 'show the folders in'. Accepts a path, a drive or a folder name.",
        {"path": _str("Path, drive, or folder name"),
         "inside": _str("Only when the user says 'in that/it/here': 'that'")},
        ["path"],
    ),
    _tool(
        "run_project",
        "Start a code project with its usual command (e.g. npm run dev) in a terminal. "
        "Use for 'run this', 'run this project', 'start the backend'. Use 'this' for the "
        "folder the user is in now.",
        {"path": _str("'this', or the project's folder name or path")},
        [],
    ),
    _tool(
        "open_terminal",
        "Open a terminal window in a folder. Use for 'open a terminal here'.",
        {"path": _str("'this', or a folder name or path"), "command": _str("Optional command to run")},
        [],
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
            "name": _str("What the user calls it, e.g. 'minecraft'. Empty if they didn't say: the agent asks"),
            "location": _str("Path, folder or link, only if the user said one"),
        },
        ["kind"],
    ),
    _tool(
        "remove_item",
        "Forget an app, game or website that was added before. For 'remove/delete/forget app X'.",
        {
            "kind": {"type": "string", "enum": ["app", "game", "site"], "description": "What it is"},
            "name": _str("Its name, e.g. 'work teams'"),
        },
        ["kind", "name"],
    ),
    _tool("get_time", "The current time and date. Use for 'what time is it', 'what's the date'.", {}, []),
    _tool("cancel_timer", "Stop the running timer(s). For 'stop the timer', 'cancel my timer'.", {}, []),
    _tool("who_made_you", "Who built the assistant and what it runs on. For 'who created you'.", {}, []),
    _tool(
        "get_weather",
        "Current weather and today's forecast for a place, from the internet. The user "
        "must approve it.",
        {"place": _str("City or place, e.g. 'Hyderabad'")},
        ["place"],
    ),
    _tool(
        "introduce",
        "Say who you are (your name and where it comes from). Use for 'who are you', "
        "'what's your name', 'introduce yourself'.",
        {},
        [],
    ),
    _tool(
        "rename",
        "Change your own name when the user asks, e.g. 'call yourself Max'.",
        {"name": _str("The new name")},
        ["name"],
    ),
    _tool(
        "set_timer",
        "Start a countdown timer or reminder.",
        {"minutes": {"type": "number", "description": "Length in minutes"}, "label": _str("What it's for")},
        ["minutes"],
    ),
]

TOOL_NAMES = [t["function"]["name"] for t in TOOL_SCHEMAS]
