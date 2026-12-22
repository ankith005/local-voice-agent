"""Fail if a password, key or token looks committed. Run by the tests workflow on every push.

    python scripts/scan_secrets.py            # the files git tracks
    python scripts/scan_secrets.py FILE ...   # just these

A false alarm? Put `# not-a-secret` at the end of that line.
"""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PATTERNS = [
    ("private key", r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----"),
    ("GitHub token", r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,}\b|\bgithub_pat_[A-Za-z0-9_]{40,}\b"),
    ("AWS key", r"\bAKIA[0-9A-Z]{16}\b"),
    ("Google API key", r"\bAIza[0-9A-Za-z_-]{35}\b"),
    ("OpenAI/Anthropic key", r"\bsk-(?:ant-)?[A-Za-z0-9_-]{32,}\b"),
    ("Slack token", r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b"),
    ("password in a setting", r"(?i)\b(?:password|passwd|pwd|secret|api[_-]?key|token)\s*[:=]\s*['\"][^'\"\s]{8,}['\"]"),
]
SKIP = {".ico", ".png", ".jpg", ".zip", ".onnx", ".wav", ".mp4", ".sha256", ".lock"}


def scan(paths):
    found = []
    for path in paths:
        p = Path(path)
        if p.suffix.lower() in SKIP or not p.is_file():
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for number, line in enumerate(text.splitlines(), 1):
            if "not-a-secret" in line:
                continue
            for name, pattern in PATTERNS:
                if re.search(pattern, line):
                    found.append(f"{p}:{number}: looks like a {name}")
    return found


def main(argv):
    if argv:
        paths = argv
    else:
        out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=True).stdout
        paths = [ROOT / f for f in out.splitlines() if f and not f.startswith("tests/")]
    found = scan(paths)
    for line in found:
        print(line)
    print("No secrets found." if not found else f"{len(found)} possible secret(s): remove them, and change them.")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
