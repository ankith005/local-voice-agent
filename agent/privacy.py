"""Privacy for the logs: what you said stays on this PC, and not forever.

- Each day's logs go to their own files (jarvis-2026-12-22.log, actions-2026-12-22.jsonl);
  files older than `privacy: keep_logs_days` (14 by default) are deleted when Jarvis starts.
- Anything that looks like a password, key, token or card number is hidden before it's written
  (security.redact), in every log, the audit log included.
- "Clear my history" deletes what you said and what Jarvis did (jarvis*.log, actions*.jsonl) and
  his short memory of the conversation. The safety audit log (audit.jsonl) stays: it's there to
  show if anything was ever done behind your back, and its entries are already redacted.
"""
import time
from datetime import date, datetime
from pathlib import Path

KEEP_DAYS = 14
DAILY = ("jarvis", "actions")          # the logs that hold what you said and did


def keep_days(settings):
    value = ((settings or {}).get("privacy") or {}).get("keep_logs_days", KEEP_DAYS)
    try:
        return max(1, min(int(value), 365))
    except (TypeError, ValueError):
        return KEEP_DAYS


def rotate(path):
    """If `path` was last written on an earlier day, move it to name-YYYY-MM-DD.ext."""
    path = Path(path)
    if not path.exists():
        return
    day = date.fromtimestamp(path.stat().st_mtime)
    if day >= date.today():
        return
    target = path.with_name(f"{path.stem}-{day.isoformat()}{path.suffix}")
    n = 1
    while target.exists():
        n += 1
        target = path.with_name(f"{path.stem}-{day.isoformat()}-{n}{path.suffix}")
    try:
        path.rename(target)
    except OSError:
        pass                    # in use by another process: keep writing to today's file, rotate next time


def prune(folder, days=KEEP_DAYS, now=None):
    """Delete daily log files older than `days`. Returns how many."""
    folder = Path(folder)
    cutoff = (now or time.time()) - days * 86400
    removed = 0
    for stem in DAILY + ("crash",):
        for f in folder.glob(f"{stem}-*"):
            try:
                if f.stat().st_mtime < cutoff:
                    f.unlink()
                    removed += 1
            except OSError:
                pass            # in use or already gone: try again next start
    return removed


def clear_history(folder):
    """Delete what you said and what Jarvis did. Not the audit log. Returns how many files."""
    folder = Path(folder)
    removed = 0
    for stem in DAILY:
        for f in list(folder.glob(f"{stem}.*")) + list(folder.glob(f"{stem}-*")):
            try:
                f.unlink()
                removed += 1
            except OSError:
                try:                                   # in use (Windows): empty it instead
                    f.write_text("", encoding="utf-8")
                    removed += 1
                except OSError:
                    pass        # locked and can't be emptied: leave this one, clear the rest
    stamp = datetime.now().strftime("%H:%M:%S")
    with (folder / "jarvis.log").open("a", encoding="utf-8") as log:
        log.write(f"{stamp} (history cleared)\n")
    return removed
