"""Install Python packages with one line of progress instead of pip's own output.

The installer runs this with the new .venv's Python:

    python scripts/pip_progress.py --total 56 --log logs/pip.log --require-hashes -r requirements.lock

Everything pip prints goes to the log. On screen: "12 of 56 packages, downloading (0:40)".
With --status FILE (the setup window), the same news goes there as "SUB" and "PCT" lines.
Exit codes tell the installer what went wrong, so it can say it plainly:
    0  done
    2  no internet
    3  a package didn't match its recorded hash (it was refused)
    1  anything else (see the log)
"""
import argparse
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

OFFLINE = re.compile(r"getaddrinfo failed|NewConnectionError|Failed to establish a new connection|"
                     r"Temporary failure in name resolution|Name or service not known|"
                     r"No connection could be made|Network is unreachable", re.I)
HASHES = re.compile(r"DO NOT MATCH THE HASHES", re.I)
COUNTED = re.compile(r"^(Collecting|Requirement already satisfied)\b")


class Progress:
    """What pip has done so far; a ticker prints it every second, even during a long download."""

    def __init__(self, total, out=sys.stdout, status=None):
        self.total, self.out, self.status = total, out, status
        self.done, self.phase, self.start = 0, "downloading", time.time()
        self.running = True
        self._reported = None

    def read(self, line):
        if COUNTED.match(line):
            self.done += 1
        elif line.startswith("Installing collected"):
            self.phase = "unpacking"

    def line(self):
        secs = int(time.time() - self.start)
        count = f"{min(self.done, self.total)} of {self.total} packages" if self.total else f"{self.done} packages"
        return f"      {count}, {self.phase}  ({secs // 60}:{secs % 60:02d})"

    def percent(self):
        if not self.total:
            return None
        share = min(self.done, self.total) / self.total
        return int(95 if self.phase == "unpacking" else 90 * share)

    def report(self):
        """For the setup window: only when something changed (the window shows the clock)."""
        if not self.status:
            return
        count = f"{min(self.done, self.total)} of {self.total} packages" if self.total else f"{self.done} packages"
        news = (f"{count}, {self.phase}", self.percent())
        if news == self._reported:
            return
        self._reported = news
        lines = [f"SUB\t{news[0]}"] + ([f"PCT\t{news[1]}"] if news[1] is not None else [])
        write_status(self.status, lines)

    def show(self):
        self.out.write("\r" + self.line() + "   ")
        self.out.flush()
        self.report()

    def tick(self):
        while self.running:
            self.show()
            time.sleep(1)


def write_status(path, lines):
    try:
        with open(path, "a", encoding="utf-8") as f:
            f.write("".join(line + "\n" for line in lines))
    except OSError:
        pass        # the window's status file is only for show: never stop the install for it


def outcome(code, text, offline_mode=False):
    if code == 0:
        return 0
    if OFFLINE.search(text) or (offline_mode and "No matching distribution" in text):
        return 2
    if HASHES.search(text):
        return 3
    return 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    ap.add_argument("--total", type=int, default=0)
    ap.add_argument("--log", default="logs/pip.log")
    ap.add_argument("--status", help="the setup window's status file")
    args, pip_args = ap.parse_known_args(argv)
    cmd = [sys.executable, "-m", "pip", "install", *pip_args, "--disable-pip-version-check",
           "--progress-bar", "off", "--retries", "1", "--timeout", "20"]
    log = Path(args.log)
    log.parent.mkdir(parents=True, exist_ok=True)
    progress = Progress(args.total, status=args.status)
    ticker = threading.Thread(target=progress.tick, daemon=True)
    ticker.start()
    seen = []
    with log.open("w", encoding="utf-8") as out:
        env = dict(os.environ, PYTHONUNBUFFERED="1")
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,  # noqa: S603
                                encoding="utf-8", errors="replace", env=env)
        for line in proc.stdout:
            out.write(line)
            seen.append(line)
            progress.read(line)
        code = proc.wait()
    progress.running = False
    progress.show()
    print()
    return outcome(code, "".join(seen), offline_mode="--no-index" in pip_args)


if __name__ == "__main__":
    sys.exit(main())
