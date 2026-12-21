"""Compare this folder with a list of file fingerprints (made with --make), to be sure it
matches a known version exactly before a release.

    python scripts/check_files.py file-check.json          # check
    python scripts/check_files.py --make file-check.json   # make the list (from git's files)

Line endings don't count (Windows and Linux differ), so a file only shows as different when
its content really is.
"""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WATCHED = ("agent/", "tests/", "scripts/", "docs/", ".github/")     # extra files here are reported too


def fingerprint(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def make(out):
    files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\n")
    listing = {f: fingerprint(ROOT / f) for f in files if f and (ROOT / f).is_file() and f != out}
    Path(out).write_text(json.dumps(listing, indent=1, sort_keys=True), encoding="utf-8")
    print(f"{len(listing)} files listed in {out}")


def check(listing_file):
    listing = json.loads(Path(listing_file).read_text(encoding="utf-8"))
    missing = [f for f in listing if not (ROOT / f).is_file()]
    different = [f for f in listing if (ROOT / f).is_file() and fingerprint(ROOT / f) != listing[f]]
    extra = sorted(str(p.relative_to(ROOT)).replace("\\", "/") for folder in WATCHED
                   for p in (ROOT / folder).rglob("*")
                   if p.is_file() and "__pycache__" not in p.parts and ".pytest_cache" not in p.parts
                   and str(p.relative_to(ROOT)).replace("\\", "/") not in listing)
    for title, items in (("Missing", missing), ("Different", different), ("Not in this version (old?)", extra)):
        if items:
            print(f"{title}:")
            for f in items:
                print(f"  {f}")
    if not (missing or different or extra):
        print(f"All {len(listing)} files match.")
    return 0 if not (missing or different) else 1


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--make":
        make(sys.argv[2])
    elif len(sys.argv) == 2:
        sys.exit(check(sys.argv[1]))
    else:
        sys.exit(__doc__)
