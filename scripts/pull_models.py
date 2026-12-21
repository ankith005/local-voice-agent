"""Download every candidate model listed in config.yaml (skips ones already present).

    python scripts/pull_models.py
"""
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def main():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    models = list(dict.fromkeys(cfg["candidates"] + [cfg["model"]]))
    failed = []
    for m in models:
        print(f"\n=== {m} ===", flush=True)
        if subprocess.call(["ollama", "pull", m]) != 0:
            failed.append(m)
    if failed:
        print(f"\nCouldn't download: {', '.join(failed)}. Check the tag on ollama.com/library.")
        sys.exit(1)
    print("\nAll models ready.")


if __name__ == "__main__":
    main()
