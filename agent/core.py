"""The agent loop: text in → action and/or answer out.

    1. Fast path: a clear, known command runs straight away (no model, ~0 s).
    2. Otherwise the model sees your words plus the list of tools, and either answers
       or asks for tools to be called.
    3. We run those tools (the model never touches the computer itself).
    4. Action tools ("open spotify") reply with a short sentence. Information tools
       ("search my notes") hand their findings back to the model, which answers from them.
"""
import re
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from dataclasses import dataclass, field

from agent import fastpath, persona
from agent.actions import Result, normalize
from agent.discover import similarity
from agent.llm import LLM, extract_calls, get
from agent.tools import SYSTEM_PROMPT, TOOL_SCHEMAS
from agent.understand import Cancelled

# Tools that open or start something, and which argument names the thing.
CLOSING = re.compile(r"^\W*(?:please\s+)?(?:close|quit|exit|kill|shut|stop)\b", re.I)
OPENING_TOOLS = {"open_folder_in": ("path", "open"),
                 "launch_game": ("game", "launch"), "open_app": ("app", "open"),
                 "open_website": ("site", "open"), "run_mode": ("mode", "start"),
                 "open_folder": ("path", "open"), "list_folder": ("path", "list"),
                 "run_project": ("path", "run"), "open_terminal": ("path", "open a terminal in")}


def mentioned(name, text):
    """Did the user actually say something like `name`? Guards against a small model
    grabbing a known item ("counter strike 2") for words it didn't understand."""
    said = normalize(text).split()
    if normalize(name) in {"this", "here", "it", "that", "there", "this project", "project", ""}:
        return True  # "run this": refers to where the user is, nothing to compare
    wanted = [w for w in normalize(name).split() if len(w) >= 3]
    if not wanted:
        return True
    joined = "".join(said)
    for word in wanted:
        if word in joined or any(similarity(word, s) >= 0.8 for s in said):
            return True
    return False


@dataclass
class Reply:
    text: str
    actions: list = field(default_factory=list)  # [(tool, args, Result)]
    route: str = "model"                          # "fast" or "model"
    seconds: float = 0.0


class Agent:
    def __init__(self, settings, tools, client):
        self.settings = settings
        self.tools = tools
        self.llm = LLM(client, settings["model"], settings.get("llm"))
        self.history = deque(maxlen=6)     # the last 3 exchanges (user, assistant)

    def system_prompt(self):
        """The base prompt plus the names it may use, so the model picks exact ones."""
        now = datetime.now()
        parts = [SYSTEM_PROMPT, "", *persona.prompt_lines(self.settings),
                 f"Right now it is {now:%A, %d %B %Y, %I:%M %p} (the user's local time). Use this year "
                 "for anything 'latest' or 'recent'."]
        for table, label in (("modes", "Modes"), ("apps", "Apps"), ("games", "Games"), ("sites", "Sites")):
            names = list(self.settings.get(table) or {})
            if names:
                parts.append(f"{label} you can use: {', '.join(names)}.")
        return "\n".join(parts).strip()

    def warm_up(self):
        """Load the model into GPU memory now, so the first real command is fast."""
        self.llm.chat([{"role": "user", "content": "hi"}])

    def handle(self, text):
        """One command -> Reply. The last few exchanges are kept, so a follow-up like
        "work teams" after "What app would you like me to add?" makes sense to the model."""
        reply = self._handle(text)
        if text.strip() and reply.text:
            self.history.extend([{"role": "user", "content": text.strip()},
                                 {"role": "assistant", "content": reply.text[:500]}])
        return reply

    def _handle(self, text):
        start = time.perf_counter()
        # speech recognition adds full stops ("Open Android folder."): they'd stick to names
        text = re.sub(r"[\s.!?,;]+$", "", text.strip())
        # "Now go back to loadkom", "Okay, then open it": the filler isn't part of the command
        text = re.sub(r"^(?:(?:now|ok|okay|and|then|also|alright|so|um+|uh+|well|right)[\s,]+)+", "", text, flags=re.I)
        if not text:
            return Reply("", route="fast")

        quick = fastpath.match(text, self.settings)
        if quick:
            name, args = quick
            result = self.tools.call(name, args)
            return Reply(result.text, [(name, args, result)], "fast", time.perf_counter() - start)

        messages = [{"role": "system", "content": self.system_prompt()}, *self.history,
                    {"role": "user", "content": text}]
        resp, _ = self.llm.chat(messages, TOOL_SCHEMAS)
        message = get(resp, "message")
        calls = extract_calls(message)

        if not calls:
            answer = (get(message, "content") or "").strip() or "Sorry, I didn't catch that."
            return Reply(answer, [], "model", time.perf_counter() - start)

        actions = []
        for call in calls:
            try:
                result = self.check(call, text) or self.tools.call(call["name"], call["arguments"])
            except Cancelled:                 # "leave it" to the "Did you mean…?" question
                return Reply("OK, I've stopped that.", actions, "model", time.perf_counter() - start)
            actions.append((call["name"], call["arguments"], result))
            if result.data.get("cancelled"):  # don't start the next action either
                return Reply(result.text, actions, "model", time.perf_counter() - start)

        if any(result.info for _, _, result in actions):
            # Give the findings back to the model and let it answer in its own words.
            messages.append(message)
            for name, _, result in actions:
                messages.append({"role": "tool", "content": result.text, "tool_name": name})
            resp, _ = self.llm.chat(messages)
            answer = (get(get(resp, "message"), "content") or "").strip()
            text_out = answer or " ".join(r.text for _, _, r in actions)
        else:
            text_out = " ".join(result.text for _, _, result in actions)

        return Reply(text_out, actions, "model", time.perf_counter() - start)

    def check(self, call, text):
        """None if the call is fine to run; otherwise the Result to use instead."""
        if call["name"] not in OPENING_TOOLS or not isinstance(call["arguments"], dict):
            return None
        key, verb = OPENING_TOOLS[call["name"]]
        name = str(call["arguments"].get(key, ""))
        here = getattr(self.tools, "current_folder", None)
        if here and call["name"] in {"open_terminal", "run_project", "open_folder_in", "list_folder"} and \
                name and Path(name) == Path(here):
            return None                  # the folder you're working in: nothing to double-check
        if CLOSING.match(text):        # "close endless space 2" must never launch it
            result = Result(f"You asked to close it, so I won't {verb} {name}.", ok=False)
            self.tools._log(call["name"], call["arguments"], result)
            return result
        if mentioned(name, text) or self.tools.confirm(f"You said \"{text}\". Did you mean: {verb} {name}?"):
            return None
        result = Result("OK, I won't. Try saying the name, like 'open brave'.", ok=False)
        self.tools._log(call["name"], call["arguments"], result)  # skipped calls are logged too
        return result
