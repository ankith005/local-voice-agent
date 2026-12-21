"""Benchmark candidate models on your own voice commands.

    python bench/run_bench.py                    # all candidates in config.yaml
    python bench/run_bench.py --models llama3.2:3b,qwen3.5:4b
    python bench/run_bench.py --repeat 3         # run each command 3 times (catches flaky models)

For each model it reports: tool accuracy, warm response time, load time, and how much
of the model sits in GPU memory. Results go to bench/results/<time>.md (and .json).
Needs Ollama running (it starts with Windows after install).
"""
import argparse
import json
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agent.tools import SYSTEM_PROMPT, TOOL_SCHEMAS  # noqa: E402
from bench.scoring import score_case  # noqa: E402

GB = 1024 ** 3


def load_yaml(path):
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def _get(obj, key, default=None):
    """Read a field from an Ollama response, whether it's an object or a dict."""
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def extract_calls(message):
    calls = []
    for tc in _get(message, "tool_calls") or []:
        fn = _get(tc, "function")
        args = _get(fn, "arguments")
        if isinstance(args, str):  # some models return arguments as a JSON string
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                pass
        calls.append({"name": _get(fn, "name"), "arguments": dict(args) if hasattr(args, "keys") else args})
    return calls


class Asker:
    """Sends one command to one model. Turns off 'thinking' where the model supports it,
    because a voice assistant needs a quick answer, not a long reasoning trace."""

    def __init__(self, client, model, llm_cfg):
        self.client = client
        self.model = model
        self.options = {"num_ctx": llm_cfg.get("context_tokens", 4096), "temperature": llm_cfg.get("temperature", 0)}
        self.think_off = True

    def ask(self, text):
        kwargs = dict(
            model=self.model,
            messages=[{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": text}],
            tools=TOOL_SCHEMAS,
            options=self.options,
            keep_alive="10m",
        )
        if self.think_off:
            kwargs["think"] = False
        start = time.perf_counter()
        try:
            resp = self.client.chat(**kwargs)
        except Exception as e:  # model doesn't support the think switch: retry without it
            if self.think_off and "think" in str(e).lower():
                self.think_off = False
                return self.ask(text)
            raise
        seconds = time.perf_counter() - start
        msg = _get(resp, "message")
        return {
            "calls": extract_calls(msg),
            "content": _get(msg, "content") or "",
            "seconds": seconds,
            "load_seconds": (_get(resp, "load_duration") or 0) / 1e9,
        }


def memory_use(client, model):
    """(total GB, GB in GPU) for a loaded model, from `ollama ps`."""
    try:
        for m in _get(client.ps(), "models") or []:
            name = _get(m, "model") or _get(m, "name") or ""
            if name == model or name == f"{model}:latest":
                return (_get(m, "size") or 0) / GB, (_get(m, "size_vram") or 0) / GB
    except Exception:
        pass
    return None, None


def unload(client, model):
    try:
        client.generate(model=model, prompt="", keep_alive=0)
    except Exception:
        pass


def bench_model(client, model, cases, llm_cfg, repeat=1, log=print):
    try:
        client.show(model)
    except Exception:
        log(f"  skipped: not downloaded. Run:  ollama pull {model}")
        return {"model": model, "skipped": True}

    asker = Asker(client, model, llm_cfg)
    log("  loading…")
    warm = asker.ask("hello")  # first call loads the model into memory
    total_gb, gpu_gb = memory_use(client, model)

    results, times = [], []
    for case in cases:
        for _ in range(repeat):
            try:
                r = asker.ask(case["say"])
                ok, why = score_case(case, r["calls"], r["content"])
                times.append(r["seconds"])
            except Exception as e:
                ok, why, r = False, f"error: {e}", {"seconds": None}
            results.append({"say": case["say"], "ok": ok, "why": why, "seconds": r["seconds"]})
            log(f"  {'✓' if ok else '✗'} {case['say']}" + ("" if ok else f"  → {why}"))

    unload(client, model)
    passed = sum(r["ok"] for r in results)
    return {
        "model": model,
        "skipped": False,
        "accuracy": passed / len(results) if results else 0,
        "passed": passed,
        "total": len(results),
        "median_seconds": statistics.median(times) if times else None,
        "p90_seconds": sorted(times)[int(0.9 * (len(times) - 1))] if times else None,
        "load_seconds": warm["load_seconds"] or warm["seconds"],
        "memory_gb": total_gb,
        "gpu_gb": gpu_gb,
        "thinking_off": asker.think_off,
        "results": results,
    }


def fmt(v, unit="", digits=1):
    return "–" if v is None else f"{v:.{digits}f}{unit}"


def report(summaries, pass_accuracy):
    rows = [s for s in summaries if not s["skipped"]]
    lines = [
        f"# Model benchmark – {datetime.now():%Y-%m-%d %H:%M}",
        "",
        "| Model | Accuracy | Median reply | Slowest 10% | Load | Memory | On GPU |",
        "|---|---|---|---|---|---|---|",
    ]
    for s in rows:
        on_gpu = "–" if not s["memory_gb"] else f"{100 * s['gpu_gb'] / s['memory_gb']:.0f}%"
        lines.append(
            f"| {s['model']} | {s['passed']}/{s['total']} ({100 * s['accuracy']:.0f}%) | "
            f"{fmt(s['median_seconds'], 's', 2)} | {fmt(s['p90_seconds'], 's', 2)} | {fmt(s['load_seconds'], 's')} | "
            f"{fmt(s['memory_gb'], ' GB')} | {on_gpu} |"
        )
    for s in summaries:
        if s["skipped"]:
            lines.append(f"| {s['model']} | not downloaded | | | | | |")

    passing = [s for s in rows if s["accuracy"] >= pass_accuracy]
    lightest = min(passing, key=lambda s: s["memory_gb"] or 99, default=None)
    lines += ["", f"Pass mark: {100 * pass_accuracy:.0f}% accuracy."]
    if lightest:
        lines.append(f"**Lightest model that passes: `{lightest['model']}`** ({fmt(lightest['memory_gb'], ' GB')}).")
    else:
        lines.append("**No model reached the pass mark.** See the failures below.")
    for s in rows:
        fails = [r for r in s["results"] if not r["ok"]]
        if fails:
            lines += ["", f"### {s['model']} – failures", ""]
            lines += [f"- `{r['say']}` → {r['why']}" for r in fails]
    return "\n".join(lines) + "\n", lightest


def main(argv=None, client=None, out_dir=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--models", help="comma-separated Ollama tags (default: candidates in config.yaml)")
    ap.add_argument("--repeat", type=int, default=1, help="times to run each command")
    args = ap.parse_args(argv)

    cfg = load_yaml(ROOT / "config.yaml")
    cases = load_yaml(ROOT / "bench" / "commands.yaml")
    models = args.models.split(",") if args.models else cfg["candidates"]

    if client is None:
        import ollama
        client = ollama.Client()
        try:
            client.list()
        except Exception as e:
            sys.exit(f"Can't reach Ollama ({e}). Is it running? Start the Ollama app and try again.")

    summaries = []
    for model in models:
        print(f"\n{model}")
        summaries.append(bench_model(client, model.strip(), cases, cfg.get("llm", {}), args.repeat))

    text, lightest = report(summaries, cfg.get("bench", {}).get("pass_accuracy", 0.85))
    out = Path(out_dir or ROOT / "bench" / "results")
    out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
    (out / f"{stamp}.md").write_text(text, encoding="utf-8")
    (out / f"{stamp}.json").write_text(json.dumps(summaries, indent=2), encoding="utf-8")
    print("\n" + text)
    print(f"Saved bench/results/{stamp}.md")
    return summaries, lightest


if __name__ == "__main__":
    main()
