"""Which folders and files the agent may read.

The rule: the agent only looks inside places you allowed. Before it searches a folder,
reads a project's files or looks at your shortcuts, it asks. Your answers are kept in
permissions.local.yaml (private, not in git), which you can read and edit anytime.

A path you type yourself, in answer to one of its questions, counts as permission for
that one look, but isn't saved.
"""
import os
from pathlib import Path

import yaml

HEADER = ("# Folders and files the agent may read. It asks before adding to this list.\n"
          "# Delete a line to take the permission back. Not in git (*.local.yaml).\n")


def _key(path):
    return os.path.normcase(os.path.abspath(os.path.expanduser(str(path))))


class Permissions:
    def __init__(self, path, confirm=None, ask=None, remember=True):
        self.path = Path(path)
        self.confirm = confirm or (lambda question: False)
        self.ask = ask or (lambda question: "")
        self.remember = remember  # False in dry runs: grants last until the agent closes
        self.allowed = []
        if self.path.exists():
            data = yaml.safe_load(self.path.read_text(encoding="utf-8")) or {}
            self.allowed = [str(p) for p in data.get("allowed") or []]
        self.for_now = []

    # -- checking ----------------------------------------------------------------
    def is_allowed(self, path):
        target = _key(path)
        for root in self.allowed + self.for_now:
            root = _key(root)
            if target == root or target.startswith(root.rstrip(os.sep) + os.sep):
                return True
        return False

    def roots(self):
        """Allowed folders (not single files), for searching."""
        return [Path(p) for p in self.allowed + self.for_now if Path(p).is_dir()]

    # -- granting ----------------------------------------------------------------
    def allow_for_now(self, path):
        """The user named this path themselves: fine to look, but don't save it."""
        if not self.is_allowed(path):
            self.for_now.append(str(path))

    def grant(self, path):
        if self.is_allowed(path):
            return
        if not self.remember:
            self.for_now.append(str(path))
            return
        self.allowed.append(str(Path(path)))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(HEADER + yaml.safe_dump({"allowed": self.allowed}, allow_unicode=True), encoding="utf-8")

    def request(self, path, purpose):
        """True if the agent may read `path` (asks if not yet allowed)."""
        if self.is_allowed(path):
            return True
        # the question comes last, so it sounds like a question when spoken
        if self.confirm(f"It stays on this PC. May I look inside {path}, {purpose}?"):
            self.grant(path)
            return True
        return False

    def request_group(self, paths, question):
        """One question for several places, e.g. Start menu and Desktop."""
        paths = [p for p in paths if not self.is_allowed(p)]
        if paths and not self.confirm(question):
            return False
        for p in paths:
            self.grant(p)
        return True

    def request_folder_or_files(self, folder, purpose):
        """Ask for a whole folder; if refused, ask which files in it. Returns a
        `readable(path) -> bool` check for use while working in that folder."""
        folder = Path(folder)
        if self.request(folder, purpose):
            return self.is_allowed
        answer = self.ask(f"Which files or folders inside {folder} may I read? "
                          "Separate them with commas, e.g. package.json, .git")
        for name in [n.strip().strip('"') for n in (answer or "").split(",") if n.strip()]:
            candidate = (folder / name).resolve()
            if _key(candidate).startswith(_key(folder)):  # never outside the folder
                self.grant(candidate)
        return self.is_allowed
