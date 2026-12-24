"""Download the AI model through Ollama's own API, showing real progress.

    python scripts/pull_model.py qwen3.5:4b [--status FILE]

On screen: "1.2 of 3.4 GB (35%)". With --status (the setup window) the same as "SUB" and
"PCT" lines. Exit codes: 0 done, 2 no internet, 4 Ollama's API not reachable (the installer
then uses "ollama pull"), 1 anything else.
"""
import argparse
import json
import re
import sys
import urllib.error
import urllib.request

API = "http://127.0.0.1:11434/api/pull"
OFFLINE = re.compile(r"no such host|dial tcp|lookup |network is unreachable|connection refused|"
                     r"i/o timeout|TLS handshake timeout|temporary failure", re.I)


class Tally:
    """Ollama sends progress per layer; the model is the sum of its layers."""

    def __init__(self):
        self.layers = {}          # digest -> (completed, total)
        self.status = ""

    def read(self, event):
        self.status = event.get("status", self.status)
        digest, total = event.get("digest"), event.get("total")
        if digest and total:
            self.layers[digest] = (event.get("completed", 0) or 0, total)

    def done_total(self):
        done = sum(c for c, _ in self.layers.values())
        total = sum(t for _, t in self.layers.values())
        return done, total

    def line(self):
        done, total = self.done_total()
        if total < 50e6:                  # before the big layer shows up, say what Ollama says
            return self.status.capitalize() or "Starting"
        return f"{done / 1e9:.1f} of {total / 1e9:.1f} GB ({int(100 * done / total)}%)"

    def percent(self):
        done, total = self.done_total()
        return int(100 * done / total) if total >= 50e6 else None


def write_status(path, lines):
    if not path:
        return
    try:
        with open(path, "a", encoding="utf-8") as f:
            f.write("".join(line + "\n" for line in lines))
    except OSError:
        pass        # the window's status file is only for show: never stop the install for it


def outcome_of_error(message):
    return 2 if OFFLINE.search(message or "") else 1


def pull(model, status=None, out=sys.stdout, opener=urllib.request.urlopen):
    body = json.dumps({"model": model, "stream": True}).encode()
    request = urllib.request.Request(API, data=body, headers={"Content-Type": "application/json"})
    try:
        response = opener(request, timeout=60)
    except (urllib.error.URLError, OSError) as e:
        out.write(f"      couldn't reach Ollama ({e})\n")
        return 4
    tally, shown = Tally(), None
    with response:
        for raw in response:
            raw = raw.strip()
            if not raw:
                continue
            try:
                event = json.loads(raw)
            except ValueError:
                continue
            if event.get("error"):
                out.write(f"\n      {event['error']}\n")
                return outcome_of_error(event["error"])
            tally.read(event)
            line = tally.line()
            if line != shown:
                shown = line
                out.write("\r      " + line + "        ")
                out.flush()
                pct = tally.percent()
                write_status(status, [f"SUB\t{line}"] + ([f"PCT\t{pct}"] if pct is not None else []))
            if event.get("status") == "success":
                out.write("\n")
                return 0
    out.write("\n")
    return 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("model")
    ap.add_argument("--status")
    args = ap.parse_args(argv)
    return pull(args.model, args.status)


if __name__ == "__main__":
    sys.exit(main())
