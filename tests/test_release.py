"""The release download: right files, Windows line endings, notes, version checks."""
import importlib.util
import zipfile

import pytest

from agent.settings import ROOT

spec = importlib.util.spec_from_file_location("build_release", ROOT / "scripts" / "build_release.py")
build_release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build_release)


def test_builds_a_ready_to_install_zip(tmp_path):
    version = build_release.version_in_code()
    archive = build_release.build(f"v{version}", out=tmp_path)
    assert archive.name == f"Jarvis-v{version}-windows.zip"
    names = zipfile.ZipFile(archive).namelist()
    assert all(n.startswith("Jarvis/") for n in names)
    for needed in ("Jarvis/Install Jarvis.cmd", "Jarvis/Uninstall Jarvis.cmd", "Jarvis/scripts/install.ps1",
                   "Jarvis/agent/app/__main__.py", "Jarvis/config.yaml", "Jarvis/requirements-app.txt", "Jarvis/LICENSE"):
        assert needed in names, needed
    assert not any("/tests/" in n or "/bench/" in n or n.endswith(".local.yaml") or "__pycache__" in n for n in names)
    with zipfile.ZipFile(archive) as z:
        for n in ("Jarvis/Install Jarvis.cmd", "Jarvis/scripts/install.ps1"):
            data = z.read(n)
            assert b"\r\n" in data and data.count(b"\n") == data.count(b"\r\n"), n   # CRLF only
    notes = (tmp_path / "notes.md").read_text(encoding="utf-8")
    section = build_release.release_notes(build_release.version_in_code(), (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))
    assert notes.startswith(section.splitlines()[0]) and "Install Jarvis.cmd" in notes   # this version's own notes


def test_refuses_a_tag_that_does_not_match_the_code(tmp_path):
    with pytest.raises(SystemExit, match="doesn't match"):
        build_release.build("v9.9.9", out=tmp_path)


def test_needs_a_changelog_section():
    with pytest.raises(SystemExit, match="no '## v1.0.0' section"):
        build_release.release_notes("1.0.0", "## v0.2.0 – x\nstuff\n")
    assert build_release.release_notes("0.1.0", "## v0.2.0\nnew\n## v0.1.0 – old (2026)\nold stuff\n## v0.0.1\n") == "old stuff"
