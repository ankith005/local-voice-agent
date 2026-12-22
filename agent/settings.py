"""Settings, combined from (later files win):

    config.yaml          shared defaults, in git
    config.local.yaml    yours, written by hand, not in git
    added.local.yaml     what the agent added when you said "add game …", not in git
"""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def merge(base, extra):
    """Deep-merge two dicts; values in `extra` win. Lists and other values are replaced."""
    out = dict(base or {})
    for key, value in (extra or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = merge(out[key], value)
        else:
            out[key] = value
    return out


def load_settings(root=ROOT):
    root = Path(root)
    settings = yaml.safe_load((root / "config.yaml").read_text(encoding="utf-8")) or {}
    local = root / "config.local.yaml"
    if local.exists():
        settings = merge(settings, yaml.safe_load(local.read_text(encoding="utf-8")) or {})
    added = root / (settings.get("agent") or {}).get("added_file", "added.local.yaml")
    if added.exists():
        learned = yaml.safe_load(added.read_text(encoding="utf-8")) or {}
        learned.pop("guardrails", None)       # Jarvis's own file can't touch the guardrails
        settings = merge(settings, learned)
    for table in ("modes", "apps", "games", "sites", "routines"):
        settings[table] = settings.get(table) or {}
    return settings
