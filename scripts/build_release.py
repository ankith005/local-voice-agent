"""Build the download for a GitHub release: dist/Jarvis-vX.Y.Z-windows.zip + dist/notes.md.

    python scripts/build_release.py v1.0.0

Run by .github/workflows/release.yml when a version tag is pushed. It refuses to build if
the tag doesn't match agent/__init__.py's __version__, or if CHANGELOG.md has no section
for that version, so a release can't go out half-prepared.
"""
import hashlib
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOP = "Jarvis"     # the folder people get when they extract the zip

INCLUDE = ["agent", "assets", "scripts", "docs", "config.yaml", "config.local.example.yaml",
           "requirements.txt", "requirements-voice.txt", "requirements-app.txt",
           "Install Jarvis.cmd", "Uninstall Jarvis.cmd", "README.md", "SECURITY.md", "LICENSE", "CHANGELOG.md"]
INCLUDE_IF_THERE = ["requirements.lock"]     # exact package versions with hashes, once generated
SKIP_PARTS = {"__pycache__", ".pytest_cache"}
SKIP_SUFFIXES = {".pyc"}
WINDOWS_TEXT = {".cmd", ".ps1"}      # need CRLF line endings on Windows


def version_in_code(root=ROOT):
    text = (root / "agent" / "__init__.py").read_text(encoding="utf-8")
    return re.search(r'__version__\s*=\s*"([^"]+)"', text).group(1)


def release_notes(version, changelog):
    """The CHANGELOG section for `version` ("0.2.0"), without its heading line."""
    match = re.search(rf"^## v{re.escape(version)}\b.*?$(.*?)(?=^## |\Z)", changelog, re.M | re.S)
    if not match:
        raise SystemExit(f"CHANGELOG.md has no '## v{version}' section. Add one before releasing.")
    return match.group(1).strip()


def files_to_ship(root=ROOT):
    for name in INCLUDE + [n for n in INCLUDE_IF_THERE if (root / n).exists()]:
        path = root / name
        if not path.exists():
            raise SystemExit(f"Missing from the release: {name}")
        paths = [path] if path.is_file() else sorted(p for p in path.rglob("*") if p.is_file())
        for p in paths:
            rel = p.relative_to(root)
            if SKIP_PARTS & set(rel.parts) or p.suffix in SKIP_SUFFIXES or p.name.endswith(".local.yaml"):
                continue
            yield p, rel


def build(tag, root=ROOT, out=None):
    version = tag.lstrip("v")
    if version != version_in_code(root):
        raise SystemExit(f"Tag {tag} doesn't match __version__ = {version_in_code(root)!r} in agent/__init__.py.")
    notes = release_notes(version, (root / "CHANGELOG.md").read_text(encoding="utf-8"))
    out = Path(out or root / "dist")
    out.mkdir(parents=True, exist_ok=True)
    archive = out / f"Jarvis-v{version}-windows.zip"
    manifest = []
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for path, rel in files_to_ship(root):
            data = path.read_bytes()
            if path.suffix in WINDOWS_TEXT:
                data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
            z.writestr(f"{TOP}/{rel.as_posix()}", data)
            manifest.append(f"{hashlib.sha256(data).hexdigest()}  {rel.as_posix()}")
        # every file's fingerprint, exactly as shipped: the installer checks them before anything else
        z.writestr(f"{TOP}/MANIFEST.sha256", "\n".join(manifest) + "\n")
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    (out / "SHA256SUMS.txt").write_text(f"{digest}  {archive.name}\n", encoding="utf-8")
    (out / "notes.md").write_text(notes + "\n\n**Install:** download `" + archive.name + "`, extract it "
                                  "somewhere permanent (for example Documents), open the `Jarvis` folder and "
                                  "double-click `Install Jarvis.cmd`.\n", encoding="utf-8")
    return archive


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    print(build(sys.argv[1]))
