"""Runs the whole benchmark against a fake Ollama, so it can be tested without a GPU."""
from types import SimpleNamespace as NS

import yaml

from agent.tools import MODEL_TOOLS
from bench import run_bench
from bench.run_bench import ROOT

GB = 1024 ** 3


class FakeOllama:
    """'good' answers every command correctly; 'bad' never calls tools; 'nothink' rejects think=False."""

    def __init__(self):
        self.cases = {c["say"]: c for c in yaml.safe_load((ROOT / "bench" / "commands.yaml").read_text(encoding="utf-8"))}
        self.loaded = {}

    def list(self):
        return NS(models=[])

    def show(self, model):
        if model == "missing:1b":
            raise RuntimeError("model not found")
        return NS()

    def ps(self):
        return NS(models=[NS(model=m, size=s, size_vram=s) for m, s in self.loaded.items()])

    def generate(self, model, prompt, keep_alive):
        self.loaded.pop(model, None)

    def chat(self, model, messages, tools, options, keep_alive, think=None):
        assert {t["function"]["name"] for t in tools} == {t["function"]["name"] for t in MODEL_TOOLS}
        if model == "nothink:1b" and think is not None:
            raise RuntimeError('"nothink:1b" does not support thinking')
        first = model not in self.loaded
        self.loaded[model] = 2 * GB
        case = self.cases.get(messages[-1]["content"])
        calls, content = [], "Hi! 15 times 12 is 180. npm is the Node package manager."
        if case and model != "bad:1b":
            exp = case["expect"]
            for e in ([] if exp == "none" else exp if isinstance(exp, list) else [exp]):
                calls.append(NS(function=NS(name=e["tool"], arguments={k: v for k, v in (e.get("args") or {}).items()})))
        return NS(message=NS(content=content, tool_calls=calls), load_duration=int(1.5e9) if first else 0)


def test_full_run_picks_lightest_passing_model(tmp_path):
    summaries, lightest = run_bench.main(
        ["--models", "good:1b,bad:1b,nothink:1b,missing:1b"], client=FakeOllama(), out_dir=tmp_path
    )
    by = {s["model"]: s for s in summaries}
    assert by["good:1b"]["accuracy"] == 1.0
    assert by["good:1b"]["memory_gb"] == 2.0 and by["good:1b"]["gpu_gb"] == 2.0
    assert by["bad:1b"]["accuracy"] < 0.5
    assert by["nothink:1b"]["accuracy"] == 1.0 and by["nothink:1b"]["thinking_off"] is False
    assert by["missing:1b"]["skipped"]
    assert lightest["model"] in ("good:1b", "nothink:1b")

    report = next(tmp_path.glob("*.md")).read_text(encoding="utf-8")
    assert "Lightest model that passes" in report
    assert "not downloaded" in report
    assert "bad:1b – failures" in report
