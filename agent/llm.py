"""Talking to the local model through Ollama. Shared by the agent and the benchmark."""
import json
import time


def get(obj, key, default=None):
    """Read a field from an Ollama response, whether it's an object or a dict."""
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def extract_calls(message):
    """The tool calls in a model reply, as plain [{"name", "arguments"}]."""
    calls = []
    for tc in get(message, "tool_calls") or []:
        fn = get(tc, "function")
        args = get(fn, "arguments")
        if isinstance(args, str):  # some models return arguments as a JSON string
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                pass
        calls.append({"name": get(fn, "name"), "arguments": dict(args) if hasattr(args, "keys") else args})
    return calls


class LLM:
    """One model, with our settings. Turns 'thinking' off where the model supports it,
    because a voice assistant needs a quick answer, not a long reasoning trace."""

    def __init__(self, client, model, llm_cfg=None):
        llm_cfg = llm_cfg or {}
        self.client = client
        self.model = model
        self.options = {"num_ctx": int(llm_cfg.get("context_tokens", 8192)), "temperature": llm_cfg.get("temperature", 0)}
        if llm_cfg.get("use_gpu", True) is False:   # run on the processor: frees the graphics card, but slower
            self.options["num_gpu"] = 0
        self.keep_alive = llm_cfg.get("keep_alive", "5m")
        self.think_off = True

    def chat(self, messages, tools=None):
        """Returns (response, seconds)."""
        kwargs = dict(model=self.model, messages=messages, tools=tools, options=self.options, keep_alive=self.keep_alive)
        if self.think_off:
            kwargs["think"] = False
        start = time.perf_counter()
        try:
            resp = self.client.chat(**kwargs)
        except Exception as e:  # model doesn't support the think switch: retry without it
            if self.think_off and "think" in str(e).lower():
                self.think_off = False
                return self.chat(messages, tools)
            if "context length" in str(e).lower() and self.options["num_ctx"] < 16384:
                self.options["num_ctx"] = min(self.options["num_ctx"] * 2, 16384)   # the prompt didn't fit
                return self.chat(messages, tools)
            raise
        return resp, time.perf_counter() - start
