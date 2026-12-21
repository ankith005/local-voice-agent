"""The agent loop: text in → action and/or answer out.

    1. Fast path: a clear, known command runs straight away (no model, ~0 s).
    2. Otherwise the model sees your words plus the list of tools, and either answers
       or asks for tools to be called.
    3. We run those tools (the model never touches the computer itself).
    4. Action tools ("open spotify") reply with a short sentence. Information tools
       ("search my notes") hand their findings back to the model, which answers from them.
"""
import time
from dataclasses import dataclass, field

from agent import fastpath, persona
from agent.actions import Result, normalize
from agent.discover import similarity
from agent.llm import LLM, extract_calls, get
from agent.tools import SYSTEM_PROMPT, TOOL_SCHEMAS

# Tools that open or start something, and which argument names the thing.
OPENING_TOOLS = {"launch_game": ("game", "launch"), "open_app": ("app", "open"),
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

    def system_prompt(self):
        """The base prompt plus the names it may use, so the model picks exact ones."""
        parts = [SYSTEM_PROMPT, "", *persona.prompt_lines(self.settings)]
        for table, label in (("modes", "Modes"), ("apps", "Apps"), ("games", "Games"), ("sites", "Sites")):
            names = list(self.settings.get(table) or {})
            if names:
                parts.append(f"{label} you can use: {', '.join(names)}.")
        return "\n".join(parts).strip()

    def warm_up(self):
        """Load the model into GPU memory now, so the first real command is fast."""
        self.llm.chat([{"role": "user", "content": "hi"}])

    def handle(self, text):
        start = time.perf_counter()
        text = text.strip()
        if not text:
            return Reply("", route="fast")

        quick = fastpath.match(text, self.settings)
        if quick:
            name, args = quick
            result = self.tools.call(name, args)
            return Reply(result.text, [(name, args, result)], "fast", time.perf_counter() - start)

        messages = [{"role": "system", "content": self.system_prompt()}, {"role": "user", "content": text}]
        resp, _ = self.llm.chat(messages, TOOL_SCHEMAS)
        message = get(resp, "message")
        calls = extract_calls(message)

        if not calls:
            answer = (get(message, "content") or "").strip() or "Sorry, I didn't catch that."
            return Reply(answer, [], "model", time.perf_counter() - start)

        actions = []
        for call in calls:
            result = self.check(call, text) or self.tools.call(call["name"], call["arguments"])
            actions.append((call["name"], call["arguments"], result))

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
        if mentioned(name, text) or self.tools.confirm(f"You said \"{text}\". Did you mean: {verb} {name}?"):
            return None
        result = Result("OK, I won't. Try saying the name, like 'open brave'.", ok=False)
        self.tools._log(call["name"], call["arguments"], result)  # skipped calls are logged too
        return result
