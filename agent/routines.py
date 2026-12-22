"""Routines: your own named lists of commands, as a small flow (a node map).

Each step is something you'd say to Jarvis ("open YouTube"), plus what happens next:

    {"do": "open notes app", "if_ok": "next", "if_failed": "ask"}

    if_ok / if_failed:  "next"  go on to the following step
                        "stop"  end the routine here
                        "ask"   (if_failed only) ask what to do: a new command, skip, or stop
                        3       jump to step 3 (steps are numbered from 1)

A step that only says what to do can be saved as plain text; the defaults are
if_ok="next", if_failed="ask". Nothing here touches Qt, so the window (app/routine_window.py),
the voice commands and the tests all share it.
"""
import re

MAX_STEPS = 15
MAX_RUNS = 60          # steps run in one go, so jumps that loop forever still end
DONE = re.compile(r"^\W*(?:no\W+)?(?:done|i'?m done|that'?s (?:it|all)|finish(?:ed)?|no more|nothing(?: else)?|"
                  r"save(?: it)?|end|stop there)\W*$", re.I)
WAIT = re.compile(r"^(?:wait|pause)\s+(?:for\s+)?(\d+(?:\.\d+)?)\s*(seconds?|secs?|s|minutes?|mins?|m)\W*$", re.I)
SKIP = re.compile(r"^\W*(?:skip(?: it| this| that)?|go on|next(?: step)?|continue|carry on|move on|ignore it)\W*$", re.I)
OUTCOMES_OK = ("next", "stop")
OUTCOMES_FAILED = ("ask", "next", "stop")


def split_steps(text):
    """'open YouTube, then set a timer for 25 minutes and then wait 5 seconds' -> three steps."""
    parts = re.split(r"\s*(?:[,;]|\band then\b|\bafter that\b|\bthen\b|\bnext\b)\s*", str(text), flags=re.I)
    return [p.strip(" .") for p in parts if p and p.strip(" .") and not re.fullmatch(r"and|also", p.strip(" ."), re.I)]


def _outcome(value, allowed, default, count):
    if isinstance(value, bool) or value is None:
        return default
    if isinstance(value, (int, float)) or str(value).strip().isdigit():
        number = int(value)
        return number if 1 <= number <= count else default
    value = str(value).strip().lower()
    m = re.fullmatch(r"(?:go\s*to\s*)?(?:step\s*)?(\d+)", value)
    if m:
        return _outcome(int(m.group(1)), allowed, default, count)
    return value if value in allowed else default


def steps_of(routine):
    """Any saved shape (a list of strings, {"steps": [...]}, dicts) -> a list of full step dicts."""
    raw = routine.get("steps") if isinstance(routine, dict) else routine
    raw = [s for s in (raw or []) if (s.get("do") if isinstance(s, dict) else str(s or "")).strip()]
    count = len(raw)
    steps = []
    for item in raw:
        item = item if isinstance(item, dict) else {"do": item}
        step = {"do": " ".join(str(item.get("do", "")).split()),
                "if_ok": _outcome(item.get("if_ok"), OUTCOMES_OK, "next", count),
                "if_failed": _outcome(item.get("if_failed"), OUTCOMES_FAILED, "ask", count)}
        pos = item.get("pos")
        if isinstance(pos, (list, tuple)) and len(pos) == 2 and all(isinstance(v, (int, float)) for v in pos):
            step["pos"] = [round(float(pos[0])), round(float(pos[1]))]      # where you put it on the canvas
        steps.append(step)
    return steps


def for_saving(steps):
    """Plain text for steps that use the defaults, so added.local.yaml stays easy to read."""
    out = []
    for step in steps_of(steps):
        if step["if_ok"] == "next" and step["if_failed"] == "ask" and "pos" not in step:
            out.append(step["do"])
        else:
            out.append(dict(step))
    return {"steps": out}


def after(steps, index, ok):
    """Where to go after step `index` (0-based): the next index, None to stop, or "ask"."""
    rule = steps[index]["if_ok" if ok else "if_failed"]
    if rule == "stop":
        return None
    if rule == "ask":
        return "ask"
    if isinstance(rule, int):
        return rule - 1
    return index + 1 if index + 1 < len(steps) else None


# -- editing, keeping "go to step N" pointing at the same step ----------------------------
def _renumber(steps, mapping):
    """mapping: old step number -> new number (or None if that step is gone)."""
    for step in steps:
        for key in ("if_ok", "if_failed"):
            if isinstance(step[key], int):
                new = mapping.get(step[key])
                step[key] = new if new else "next"
    return steps


def insert_step(steps, index, text=""):
    steps = [dict(s) for s in steps]
    index = max(0, min(index, len(steps)))
    _renumber(steps, {n: n + 1 if n > index else n for n in range(1, len(steps) + 1)})
    steps.insert(index, {"do": text, "if_ok": "next", "if_failed": "ask"})
    return steps


def remove_step(steps, index):
    steps = [dict(s) for s in steps]
    del steps[index]
    gone = index + 1
    return _renumber(steps, {n: (None if n == gone else n - 1 if n > gone else n) for n in range(1, len(steps) + 2)})


def move_to(steps, index, target):
    """Drag and drop: step `index` (0-based) ends up at position `target`; jumps follow their steps."""
    count = len(steps)
    if not (0 <= index < count) or not (0 <= target < count) or index == target:
        return [dict(s) for s in steps]
    order = list(range(count))
    order.insert(target, order.pop(index))               # new position -> old index
    new_number = {old + 1: new + 1 for new, old in enumerate(order)}
    return _renumber([dict(steps[old]) for old in order], new_number)


def duplicate_step(steps, index):
    """A copy right below step `index`, with the same text and the same 'if it works / fails'."""
    out = insert_step(steps, index + 1)
    out[index + 1] = dict(out[index])           # the original, with its jumps already renumbered
    if out[index].get("pos"):                   # placed by hand: the copy sits a little below-right, not on top
        x, y = out[index]["pos"]
        out[index + 1]["pos"] = [x + 36, y + 36]
    return out


def kind(step, settings):
    """What sort of step this is, for its icon: a tool name, 'wait', 'empty' or 'unknown'."""
    from agent import fastpath  # noqa: PLC0415
    text = " ".join(str(step or "").split())
    if not text:
        return "empty"
    if WAIT.match(text):
        return "wait"
    quick = fastpath.match(text, settings)
    return quick[0] if quick else "unknown"


def move_step(steps, index, delta):
    other = index + delta
    if not 0 <= other < len(steps):
        return [dict(s) for s in steps]
    steps = [dict(s) for s in steps]
    steps[index], steps[other] = steps[other], steps[index]
    a, b = index + 1, other + 1
    return _renumber(steps, {n: b if n == a else a if n == b else n for n in range(1, len(steps) + 1)})


def outcome_words(rule, ok):
    if isinstance(rule, int):
        return f"go to step {rule}"
    return {"next": "go on", "stop": "stop", "ask": "ask me"}[rule] if rule in ("next", "stop", "ask") else "go on"


# -- what a step means, in plain words ------------------------------------------------------
VERBS = {"open": "Open", "launch": "Start", "start": "Start", "run": "Run", "close": "Close", "quit": "Close",
         "play": "Play", "search": "Search", "find": "Find", "show": "Show", "create": "Create", "make": "Create",
         "delete": "Delete", "remove": "Remove", "set": "Set", "go": "Go"}


def describe(step, settings):
    """(meaning, warning). The meaning says what Jarvis will do; the warning (or None)
    says what he'll need to ask, or how to make the step clearer."""
    from agent import fastpath  # noqa: PLC0415 (fastpath imports actions, which imports this)
    from agent.actions import lookup  # noqa: PLC0415
    text = " ".join(str(step or "").split())
    if not text:
        return "Empty: type what to do, like 'open YouTube'.", None
    wait = WAIT.match(text)
    if wait:
        unit = "minute" if wait.group(2).lower().startswith("m") else "second"
        amount = float(wait.group(1))
        return f"Wait {amount:g} {unit}{'' if amount == 1 else 's'}.", None
    quick = fastpath.match(text, settings)
    if not quick:
        verb = text.split()[0].lower()
        if verb in VERBS:
            return (f"{VERBS[verb]} '{' '.join(text.split()[1:])}'. I'll work out what that is when it runs.",
                    None)
        return "I'll ask my AI model what to do here when it runs.", (
            "Not a command I know for sure. Short commands work best, like 'open YouTube'.")
    tool, args = quick
    known = lambda table, name: bool(lookup(name, settings.get(table) or {}))  # noqa: E731
    a = {k: str(v) for k, v in args.items()}
    if tool == "open_app":
        if known("apps", a["app"]) or known("sites", a["app"]) or known("games", a["app"]):
            return f"Open {a['app']}.", None
        return f"Open the app '{a['app']}'.", f"I don't know '{a['app']}' yet: I'll look for it, or ask where it is."
    if tool == "launch_game":
        if known("games", a["game"]):
            return f"Start the game {a['game']}.", None
        return f"Start the game '{a['game']}'.", (f"I don't know a game called '{a['game']}'. For music, say "
                                                   f"'play {a['game']} on YouTube'.")
    meanings = {
        "open_website": lambda: f"Open {a['site']}" + (f" and search for '{a['search']}'." if a.get("search") else "."),
        "close_app": lambda: f"Close {a['app']} (asks first).",
        "open_file": lambda: f"Open the file {a['path']}.",
        "open_link": lambda: f"Open the link {a['target']}.",
        "close_tabs": lambda: f"Close the {a.get('site', '')} tabs in {a.get('browser', 'the browser')}.",
        "play_video": lambda: f"Play '{a.get('query', '')}' on YouTube (asks first).",
        "open_folder": lambda: f"Open the folder '{a['path']}'.",
        "open_folder_in": lambda: f"Open the folder '{a['path']}' in {a.get('app', 'an app')}.",
        "create_folder": lambda: f"Create a folder called '{a['name']}'" + (f" in {a['inside']}." if a.get("inside")
                                                                          else " in the current folder."),
        "delete_folder": lambda: f"Move the folder '{a['name']}' to the Recycle Bin (asks first).",
        "run_mode": lambda: f"Start your {a['mode']} setup.",
        "run_routine": lambda: f"Run the routine {a['name']}.",
        "set_timer": lambda: f"Set a timer for {float(a['minutes']):g} minutes" + (f" ({a['label']})." if a.get("label")
                                                                                  else "."),
        "get_time": lambda: "Say the time and date.",
        "get_weather": lambda: f"Say the weather in {a.get('place', 'your city')} (asks before going online).",
        "web_search": lambda: f"Search the web for '{a.get('query', '')}' (asks first).",
        "open_terminal": lambda: (f"Open a terminal in {a['path']}" if a.get("path", "this") not in
                                  {"this", "here", "it", "there", "that", ""} else "Open a terminal in the current folder")
        + (f" and run '{a['command']}'." if a.get("command") else "."),
        "run_project": lambda: "Run the project in the current folder.",
        "empty_recycle_bin": lambda: "Empty the Recycle Bin (asks first).",
        "cancel_timer": lambda: "Cancel the timer.",
    }
    if tool in meanings:
        meaning = meanings[tool]()
        if tool == "open_website" and not known("sites", a["site"]) and not re.search(r"\.|://", a["site"]):
            return meaning, f"I don't know the site '{a['site']}' yet: I'll ask for its address."
        if tool == "open_file":
            from pathlib import Path  # noqa: PLC0415
            if not Path(a["path"]).expanduser().is_file():
                return meaning, "I can't see that file right now: when it runs, I'll ask where it is."
            return meaning, None
        if tool in {"open_folder", "open_folder_in", "open_terminal", "run_project", "create_folder"} and \
                a.get("path", a.get("inside", "")) in {"this", "here", "it", "there", "that", ""}:
            return meaning, "Uses the folder you were last in. Open a folder in an earlier step to be sure."
        return meaning, None
    words = ", ".join(f"{v}" for v in a.values() if v)
    return f"{tool.replace('_', ' ').capitalize()}{': ' + words if words else ''}.", None


# -- the node map: where each card and arrow goes (the window just draws these) ------------
CARD_W, CARD_H, GAP, ROW_GAP, TOP, LEFT = 300, 172, 96, 120, 80, 190


def auto_position(index, columns):
    """Where step `index` goes when you haven't placed it: rows of `columns`, left to right."""
    row, col = divmod(index, max(1, columns))
    return LEFT + col * (CARD_W + GAP), TOP + row * (CARD_H + ROW_GAP)


def positions(steps, columns):
    """(x, y) of every card: where you dragged it, or its place in the rows."""
    return [tuple(step["pos"]) if step.get("pos") else auto_position(i, columns) for i, step in enumerate(steps)]


def columns_for(width):
    """How many cards fit side by side in `width` pixels (at 100%)."""
    return max(1, int((width - LEFT + GAP - 40) // (CARD_W + GAP)))


def card_rect(index, columns=99):
    x, y = auto_position(index, columns)
    return x, y, CARD_W, CARD_H


def connect(a, b, share=0.5, jump=False):
    """An arrow from card a to card b (each (x, y, w, h)): (start, control1, control2, end).

    It leaves a's edge facing b and enters b's facing edge, so it sticks to the cards wherever
    they are. Cards side by side: right edge to left edge. Different rows: bottom to top (or
    up). A jump over cards in the same row (`jump`) dips under them instead of running behind
    them. `share` is where along the edge (0.5 = the middle), so two arrows don't overlap."""
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    dx = (bx + bw / 2) - (ax + aw / 2)
    dy = (by + bh / 2) - (ay + ah / 2)
    same_row = abs(dy) < ah * 0.6
    if same_row and jump and abs(dx) > aw * 1.5:                                  # over other cards: under them
        start, end = (ax + aw * share, ay + ah), (bx + bw * share, by + bh)
        drop = ROW_GAP * 0.55             # the curve dips about 0.75 of this: it stays in the gap between rows
        return start, (start[0], start[1] + drop), (end[0], end[1] + drop), end
    if same_row:
        if dx >= 0:
            start, end, out = (ax + aw, ay + ah * share), (bx, by + bh * share), (1, 0)
        else:
            start, end, out = (ax, ay + ah * share), (bx + bw, by + bh * share), (-1, 0)
    elif dy > 0:
        start, end, out = (ax + aw * share, ay + ah), (bx + bw * share, by), (0, 1)
    else:
        start, end, out = (ax + aw * share, ay), (bx + bw * share, by + bh), (0, -1)
    reach = max(40.0, (abs(end[0] - start[0]) * (0.25 if out[1] else 1) + abs(end[1] - start[1])) / 3)
    c1 = (start[0] + out[0] * reach, start[1] + out[1] * reach)
    c2 = (end[0] - out[0] * reach, end[1] - out[1] * reach)
    return start, c1, c2, end


def bezier_point(curve, t=0.5):
    (x0, y0), (x1, y1), (x2, y2), (x3, y3) = curve
    u = 1 - t
    return (u ** 3 * x0 + 3 * u * u * t * x1 + 3 * u * t * t * x2 + t ** 3 * x3,
            u ** 3 * y0 + 3 * u * u * t * y1 + 3 * u * t * t * y2 + t ** 3 * y3)


def arrows(steps):
    """Arrows between cards: (from_index, to_index or None for 'end', kind) where kind is
    'ok' or 'failed'. 'next' arrows go straight to the following card; jumps run below."""
    out = []
    for i, step in enumerate(steps):
        for kind in ("ok", "failed"):
            rule = step["if_ok" if kind == "ok" else "if_failed"]
            if isinstance(rule, int):
                out.append((i, rule - 1, kind))
            elif rule == "next" and kind == "ok":
                out.append((i, i + 1 if i + 1 < len(steps) else None, kind))
            elif rule == "next" and kind == "failed" and step["if_ok"] != "next":
                out.append((i, i + 1 if i + 1 < len(steps) else None, kind))
    return out
