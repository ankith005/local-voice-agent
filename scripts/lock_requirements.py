"""Make requirements.lock: every package Jarvis installs (and the packages they need), at an
exact version, with the hashes of the files on PyPI. The installer then installs with
`pip install --require-hashes -r requirements.lock`, so a package that was swapped or tampered
with on its way to you is refused.

    .venv\\Scripts\\python scripts\\lock_requirements.py

Run it (on Windows, Python 3.12, like the people who install Jarvis) after changing a
requirements*.txt file, check the tests pass, and commit requirements.lock. The "lock" workflow
on GitHub's Actions tab does the same.
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ["requirements.txt", "requirements-voice.txt", "requirements-app.txt"]


def main():
    subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "pip-tools>=7.4"], check=True)
    subprocess.run([sys.executable, "-m", "piptools", "compile", "--quiet", "--generate-hashes", "--allow-unsafe",
                    "--strip-extras", "--output-file", "requirements.lock", *SOURCES], cwd=ROOT, check=True)
    lines = (ROOT / "requirements.lock").read_text(encoding="utf-8").splitlines()
    pinned = sum(1 for line in lines if "==" in line and not line.startswith("#"))
    print(f"requirements.lock: {pinned} packages pinned with hashes")


if __name__ == "__main__":
    main()
