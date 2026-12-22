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

from agent import fastpath, guardrails, persona
from agent.actions import Result, normalize
from agent.discover import similarity
from agent.llm import LLM, extract_calls, get
from agent.tools import MODEL_TOOLS, SYSTEM_PROMPT
from agent.understand import Cancelled

# Tools that open or start something, and which argument names the thing.
# "<a command> and <another command>": done one after the other (not "open youtube and search for…")
SPLIT = re.compile(r"^(.+?)(?:[\s,]+(?:and then|and also|and|then)\s+|\s*,\s*)((?:create|make|delete|remove|open|close|"
                   r"run|list|go|start|show|set|stop|cancel)\b.+)$", re.I)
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
        if hasattr(tools, "run_command"):  # routine steps run exactly like things you say
            tools.run_command = self._handle
        tools.forget = self.history.clear  # "clear my history" forgets the conversation too

    def system_prompt(self):
        """The base prompt plus the names it may use, so the model picks exact ones."""
        now = datetime.now()
        parts = [SYSTEM_PROMPT, "", *persona.prompt_lines(self.settings),
                 f"Right now it is {now:%A, %d %B %Y, %I:%M %p} (the user's local time). Use this year "
                 "for anything 'latest' or 'recent'."]
        for table, label in (("modes", "Modes"), ("routines", "Routines"), ("apps", "Apps"), ("games", "Games"),
                             ("sites", "Sites")):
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
        try:
            reply = self._handle(text)
        except guardrails.Blocked as blocked:      # safety net: a "no" from the guardrails is an answer, not a crash
            reply = Reply(guardrails.refusal(blocked), [], "fast")
        if text.strip() and reply.text:
            self.history.extend([{"role": "user", "content": text.strip()},
                                 {"role": "assistant", "content": reply.text[:500]}])
        return reply

    def _handle(self, text):
        start = time.perf_counter()
        # speech recognition adds full stops ("Open Android folder."): they'd stick to names
        text = re.sub(r"[\s.!?,;]+$", "", text.strip())
        # "Now go back to loadkom", "Okay, then open it": the filler isn't part of the command
        text = re.sub(r"\b(?:u+h*m+|u+h+|e+r+m+|hmm+|mm+)\b[,.]?\s*", "", text, flags=re.I)      # "uhm", "uh", "erm"
        text = re.sub(r"\s+\w+-$", "", text)                                          # a cut-off last word: "op-"
        text = re.sub(r"^(?:(?:now|ok|okay|and|then|also|alright|so|well|right|yeah|yep|yes)[\s,]+)+(?=\w)", "", text,
                      flags=re.I)
        text = re.sub(r"[\s,]+$", "", text)
        if not text:
            return Reply("", route="fast")
        if hasattr(self.tools, "policy"):          # the guardrails count per request, and know what you said
            self.tools.policy.new_request(text)

        quick = fastpath.match(text, self.settings)
        both = SPLIT.match(text)
        # "open youtube and search for songs" stays one command; "open X, create Y" is two
        if both and quick and (quick[0] not in {"open_folder", "open_app", "launch_game"} or
                               "/" in str(quick[1].get("path", ""))):
            both = None
        if both:                                 # "open autorun folder and delete test folder in that"
            return self._two_steps(both.group(1), both.group(2), start)
        quick = quick or self._same_site_search(text)
        if quick:
            name, args = quick
            result = self.tools.call(name, args)
            return Reply(result.text, [(name, args, result)], "fast", time.perf_counter() - start)

        messages = [{"role": "system", "content": self.system_prompt()}, *self.history,
                    {"role": "user", "content": text}]
        try:
            resp, _ = self.llm.chat(messages, MODEL_TOOLS)
        except Exception as e:
            if "context" not in str(e).lower() or not self.history:
                raise
            self.history.clear()                 # too long: forget the earlier chat and try once more
            messages = [messages[0], messages[-1]]
            resp, _ = self.llm.chat(messages, MODEL_TOOLS)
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

    def _two_steps(self, first, second, start):
        """Do `first`, then `second`. Going to a folder first just goes there (no menu), so
        the second part works in it."""
        quick = fastpath.match(first, self.settings)
        if quick and quick[0] == "open_folder" and "/" not in quick[1].get("path", "") and \
                hasattr(self.tools, "select_folder"):
            result = self.tools.select_folder(quick[1]["path"])
            one = Reply(result.text, [("open_folder", quick[1], result)], "fast")
        else:
            one = self._handle(first)
        if any(r.data.get("cancelled") or not r.ok for _, _, r in one.actions):
            return Reply(one.text, one.actions, one.route, time.perf_counter() - start)
        two = self._handle(second)
        text = two.text if one.text.startswith("In ") else f"{one.text} {two.text}".strip()
        return Reply(text, one.actions + two.actions, two.route, time.perf_counter() - start)

    def _same_site_search(self, text):
        """'Now search for projectors' right after an Amazon search: search Amazon again."""
        last = getattr(self.tools, "last_site_search", None)
        m = re.fullmatch(r"(?:search|look|find)\s+(?:for\s+|up\s+)?(?:some\s+)?(.+)", text.strip(), re.I)
        if m and last and time.time() - last[1] < 600 and not re.search(
                r"\b(?:web|internet|online|google|youtube|amazon|folder|drive|notes?)\b", text, re.I):
            return "open_website", {"site": last[0], "search": m.group(1)}
        return None

    def check(self, call, text):
        """None if the call is fine to run; otherwise the Result to use instead."""
        if call["name"] == "add_item" and re.search(r"\b(?:cart|wish ?list|basket|buy|order|checkout)\b", text, re.I):
            result = Result("I can't add things to a cart or wishlist inside websites. I can search the site for "
                            "you, and you pick from there.", ok=False)
            self.tools._log(call["name"], call["arguments"], result)
            return result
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
