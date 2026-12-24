"""scripts/pip_progress.py: the installer's package step (Batch 1, 23 Dec)."""
import importlib.util
import io

from agent.settings import ROOT

spec = importlib.util.spec_from_file_location("pip_progress", ROOT / "scripts" / "pip_progress.py")
pip_progress = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pip_progress)

# what pip printed on JarvisTest with Wi-Fi off (test 1.10)
OFFLINE_LOG = """WARNING: Retrying (Retry(total=0, connect=None, read=None, redirect=None, status=None)) after connection \
broken by 'NewConnectionError('<pip._vendor.urllib3.connection.HTTPSConnection object at 0x0000023877>: Failed to \
establish a new connection: [Errno 11001] getaddrinfo failed')': /simple/annotated-types/
ERROR: Could not find a version that satisfies the requirement annotated-types==0.8.0 (from versions: none)
ERROR: No matching distribution found for annotated-types==0.8.0
"""
HASH_LOG = """ERROR: THESE PACKAGES DO NOT MATCH THE HASHES FROM THE REQUIREMENTS FILE. If you have updated the package \
versions, please update the hashes. Otherwise, examine the package contents carefully; someone may have tampered with them.
"""


def test_no_internet_is_told_apart_from_a_tampered_package():
    assert pip_progress.outcome(1, OFFLINE_LOG) == 2
    assert pip_progress.outcome(1, HASH_LOG) == 3
    assert pip_progress.outcome(1, "ERROR: something else broke") == 1
    assert pip_progress.outcome(0, OFFLINE_LOG) == 0
    # offline mode (--no-index): a package that isn't installed yet means "needs the internet"
    assert pip_progress.outcome(1, "ERROR: No matching distribution found for six", offline_mode=True) == 2


def test_progress_counts_packages_as_pip_reaches_them():
    out = io.StringIO()
    progress = pip_progress.Progress(3, out=out)
    for line in ("Collecting a==1 (from -r requirements.lock (line 7))\n", "  Downloading a-1.whl (13 kB)\n",
                 "Requirement already satisfied: b==2 in c:\\x\n", "Installing collected packages: a\n"):
        progress.read(line)
    assert progress.line().startswith("      2 of 3 packages, unpacking  (0:0")
    progress.show()
    assert out.getvalue().startswith("\r")


# ---------------------------------------------------------------- the model download
spec2 = importlib.util.spec_from_file_location("pull_model", ROOT / "scripts" / "pull_model.py")
pull_model = importlib.util.module_from_spec(spec2)
spec2.loader.exec_module(pull_model)


class FakeResponse:
    def __init__(self, events):
        self.lines = [(e if isinstance(e, str) else __import__("json").dumps(e)).encode() + b"\n" for e in events]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def __iter__(self):
        return iter(self.lines)


def test_model_download_shows_gigabytes_and_writes_status(tmp_path):
    big = 3_400_000_000
    events = [{"status": "pulling manifest"},
              {"status": "pulling abc", "digest": "sha256:abc", "total": big, "completed": 0},
              {"status": "pulling abc", "digest": "sha256:abc", "total": big, "completed": big // 2},
              {"status": "pulling def", "digest": "sha256:def", "total": 12_000, "completed": 12_000},
              {"status": "pulling abc", "digest": "sha256:abc", "total": big, "completed": big},
              {"status": "verifying sha256 digest"}, {"status": "success"}]
    status, out = tmp_path / "status.txt", io.StringIO()
    code = pull_model.pull("qwen3.5:4b", str(status), out=out, opener=lambda req, timeout: FakeResponse(events))
    assert code == 0
    assert "1.7 of 3.4 GB (49%)" in out.getvalue() or "1.7 of 3.4 GB (50%)" in out.getvalue()
    lines = status.read_text(encoding="utf-8").splitlines()
    assert "SUB\tPulling manifest" in lines and "PCT\t100" in lines


def test_model_download_tells_no_internet_from_other_errors():
    offline = {"error": 'pull model manifest: Get "https://registry.ollama.ai/v2/library/qwen3.5/manifests/4b": '
                        "dial tcp: lookup registry.ollama.ai: no such host"}
    assert pull_model.pull("m", out=io.StringIO(), opener=lambda r, timeout: FakeResponse([offline])) == 2
    assert pull_model.pull("m", out=io.StringIO(),
                           opener=lambda r, timeout: FakeResponse([{"error": "file does not exist"}])) == 1

    def unreachable(request, timeout):
        raise OSError("connection refused")
    assert pull_model.pull("m", out=io.StringIO(), opener=unreachable) == 4


def test_pip_progress_writes_status_only_when_it_changes(tmp_path):
    status = tmp_path / "status.txt"
    progress = pip_progress.Progress(4, out=io.StringIO(), status=str(status))
    progress.show()
    progress.show()
    progress.read("Collecting a==1\n")
    progress.show()
    assert status.read_text(encoding="utf-8").splitlines() == [
        "SUB\t0 of 4 packages, downloading", "PCT\t0", "SUB\t1 of 4 packages, downloading", "PCT\t22"]


# ---------------------------------------------------------------- the setup window
def test_install_jarvis_opens_the_setup_window():
    cmd = (ROOT / "Install Jarvis.cmd").read_text(encoding="ascii")
    assert "setup_window.ps1\" -Launch" in cmd and "/console" in cmd and "install.ps1" in cmd


def test_setup_window_script_is_ascii_and_has_what_it_needs():
    text = (ROOT / "scripts" / "setup_window.ps1").read_text(encoding="ascii")    # PowerShell 5.1 without a BOM
    for name in ("ui_common.ps1", "uninstall_window.ps1"):
        (ROOT / "scripts" / name).read_text(encoding="ascii")
    for needed in ("System.Windows.Forms", "-Status", "-NoStart", "taskkill.exe", "Try again", "Start Jarvis",
                   "Show details", "logs\\install.log", "Read-Status", "WindowStyle Hidden"):
        assert needed in text, needed
    # every card is a title and a text, and says something true about the choices
    assert text.count("@('") >= 8 and "Ollama is a free program" in text and "About 6 GB" in text
    # the colour is $Ink: PowerShell names ignore case, and $text is a parameter name
    assert "$Text " not in text and "$Text=" not in text


def test_installer_reports_each_step_for_the_window():
    text = (ROOT / "scripts" / "install.ps1").read_text(encoding="ascii")
    for needed in ("[string]$Status", "Report 'STEP'", "Report 'OK'", "Report 'WARN'", "Report 'FAIL'",
                   "Report 'DONE'", "Report 'INFO'", "pull_model.py", "--status"):
        assert needed in text, needed
    assert "if (-not $Status) { Read-Host" in text      # the window never waits for Enter


# ---------------------------------------------------------------- with PowerShell (CI has it)
import shutil
import subprocess

import pytest

POWERSHELL = shutil.which("pwsh") or shutil.which("powershell")
needs_powershell = pytest.mark.skipif(not POWERSHELL, reason="PowerShell isn't installed here")


@needs_powershell
def test_powershell_scripts_parse():
    scripts = [str(ROOT / "scripts" / n) for n in ("install.ps1", "setup_window.ps1", "uninstall.ps1",
                                                          "ui_common.ps1", "uninstall_window.ps1")]
    out = subprocess.run([POWERSHELL, "-NoProfile", "-File", str(ROOT / "tests" / "ps" / "parse.ps1"), *scripts],
                         capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120).stdout
    assert out.count(": OK") == 5, out


@needs_powershell
def test_setup_window_follows_an_install():
    out = subprocess.run([POWERSHELL, "-NoProfile", "-File", str(ROOT / "tests" / "ps" / "setup_window_logic.ps1"),
                          str(ROOT / "scripts" / "setup_window.ps1")],
                         capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120).stdout
    assert "partial='STEP\t2\tPython packages (the first'" in out      # half a line waits for the rest
    assert "title=Python packages sub=12 of 56" in out and "percent=17" in out   # "(the first time)" trimmed
    assert "target=17 busy=True" in out                                 # the bar is told where to go...
    assert "animated: shown=17 phase>0=True" in out                     # ...and glides there; the spinner turns
    assert "states=done,done,todo,todo,warn,now,todo" in out and "pinned=True" in out   # a warning; a pinned card
    assert "link=https://example.com t=0 prev=Good news" in out         # Ankith's card slides in over the last one
    assert "slid: t=1" in out
    assert "state=done title=Jarvis is ready" in out and "finished=True progress=False percent=100" in out
    assert "states=done,done,done,done,warn,done,done" in out
    assert "state=failed title=Setup stopped" in out and "s2=fail primary=Try again visible=True" in out
    # no internet: a message over the whole window (Batch 1 idea #19)
    assert "offline: title=You're offline buttons=Not now/Try again" in out
    assert "offline install: buttons=Cancel/Try again" in out and "about 6 GB" in out
    assert "offline repair: buttons=Continue offline/Try again" in out
    assert "offline clean: buttons=Cancel/Try again" in out
    # Repair or Clean reinstall (Batch 1 idea #18)
    assert "clean chosen: fix=False clean=True reset=True button=Reinstall is-clean=True" in out
    assert "fix chosen: clean=False reset=False button=Repair is-clean=False" in out


@needs_powershell
def test_uninstall_window_does_only_what_was_chosen():
    out = subprocess.run([POWERSHELL, "-NoProfile", "-File", str(ROOT / "tests" / "ps" / "uninstall_window_logic.ps1"),
                          str(ROOT / "scripts" / "uninstall_window.ps1")],
                         capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120).stdout
    assert "states=done,done,done,skip,done,done did=stop,links,registry,copy,folder bar=100 goodbye=True" in out, out
    assert "The Jarvis folder is deleted." in out and "Your settings and routines are in" in out
    assert "states=done,done,done,done,skip,skip did=stop,links,registry,model bar=100 goodbye=True" in out, out
    assert "The Jarvis folder stays:" in out


def test_after_installing_the_folder_shows_shortcuts_not_scripts():
    install = (ROOT / "scripts" / "install.ps1").read_text(encoding="ascii")
    assert "Repair Jarvis.lnk" in install and "setup_window.ps1" in install and "'Hidden, Archive'" in install
    assert "-Recurse -File -Force" in install          # a hidden file is still unblocked on the next run
    uninstall = (ROOT / "scripts" / "uninstall.ps1").read_text(encoding="ascii")
    assert "Repair Jarvis.lnk" in uninstall and "Attributes = 'Archive'" in uninstall


def test_setup_window_shows_itself_even_when_started_hidden():
    """23 Dec: started hidden (no console), Windows hid the window too; only a console flashed."""
    text = (ROOT / "scripts" / "setup_window.ps1").read_text(encoding="ascii")
    assert "setup-window.log" in text and "Add_Load" in text and "Show-Front $form" in text
    common = (ROOT / "scripts" / "ui_common.ps1").read_text(encoding="ascii")
    assert "GetConsoleWindow" in common and "ShowWindow($form.Handle, 1)" in common and "SetForegroundWindow" in common


def test_setup_window_is_a_modern_three_page_installer():
    text = (ROOT / "scripts" / "setup_window.ps1").read_text(encoding="ascii")
    for needed in ("$Welcome = New-Page", "$Progress = New-Page", "$Finished = New-Page",   # the three pages
                   "Init-Ui 'RAnkithRao.Jarvis.Setup'", "Add-Stepper", "Add-Carousel", "Add-Bar",
                   "InOneDrive", "AvailableFreeSpace", "-NoDesktop", "-NoStartup",           # warnings and choices
                   "Repair Jarvis", "A note from Ankith", "linkedin.com/in/ankith-ranuva", "Made by $Maker"):
        assert needed in text, needed


def test_installer_can_skip_the_desktop_and_sign_in_shortcuts():
    text = (ROOT / "scripts" / "install.ps1").read_text(encoding="ascii")
    assert "[switch]$NoDesktop" in text and "[switch]$NoStartup" in text
    assert "if ($NoDesktop) { Remove-Item $DesktopLink" in text and "if ($NoStartup) { Remove-Item $StartupLink" in text


def test_window_toolkit_animates_smoothly():
    common = (ROOT / "scripts" / "ui_common.ps1").read_text(encoding="ascii")
    for needed in ("SetCurrentProcessExplicitAppUserModelID", "DwmSetWindowAttribute",   # own taskbar icon, dark title
                   "function Add-Stepper", "function Add-Bar", "function Add-Carousel", "function Step-Animations",
                   "DoubleBuffered", "function Ease", "function Load-Image"):
        assert needed in common, needed
    # the tick boxes are drawn by hand, sit on the card's colour, and animate
    assert "Kind = 'check'" in common and "Kind = 'card'" in common and "'check' {" in common
    assert "TextRenderer]::DrawText" in common and "Add_MouseEnter" in common
    # [math]::Min(1, 0.2) is 0 in PowerShell (it picks Min(int, int)): every Min/Max starts with [double]
    import re
    for name in ("ui_common.ps1", "setup_window.ps1", "uninstall_window.ps1"):
        text = (ROOT / "scripts" / name).read_text(encoding="ascii")
        assert not re.search(r"\[math\]::(Min|Max)\((?!\[double\])", text), name


def test_uninstall_opens_a_window_that_says_goodbye():
    cmd = (ROOT / "Uninstall Jarvis.cmd").read_bytes()
    assert b"\r\n" in cmd and b"uninstall_window.ps1\" -Launch" in cmd and b"/console" in cmd and b"uninstall.ps1" in cmd
    text = (ROOT / "scripts" / "uninstall_window.ps1").read_text(encoding="ascii")
    for needed in ("Init-Ui 'RAnkithRao.Jarvis.Uninstall'", "$Confirm = New-Page", "$Working = New-Page",
                   "$Goodbye = New-Page", "Sorry to see you go", "hope to see you back", "Made by" if False else "$Maker",
                   "linkedin.com/in/ankith-ranuva", "local-voice-agent/issues", "local-voice-agent/releases",
                   "Set-Location $env:TEMP", "jarvis-uninstall.log", "Start-Job"):
        assert needed in text, needed
    # never deletes a developer copy, a home folder or a drive, or a folder that isn't Jarvis
    assert "-not $DevCopy" in text and "$Root -ne $home_" in text and "$Root.Length -gt 3" in text
    assert "agent\\guardrails.py" in text and "Install Jarvis.cmd" in text


def test_clean_reinstall_keeps_your_settings_unless_asked():
    text = (ROOT / "scripts" / "install.ps1").read_text(encoding="ascii")
    assert "[switch]$Clean" in text and "[switch]$ResetSettings" in text
    block = text[text.index("if ($Clean) {"):text.index("Step 1 'Python'")]
    assert "'.venv', 'models', 'data\\index'" in block                 # what a clean reinstall deletes
    assert "agent\\.(tray|app)" in block                              # Jarvis is stopped first
    # settings and routines go only with -ResetSettings, and are copied to Documents first
    reset = block[block.index("if ($ResetSettings) {"):]
    assert reset.index("Copy-Item") < reset.index("Remove-Item")
    assert block.count("*.local.yaml") == 1 and "MyDocuments" in reset
    window = (ROOT / "scripts" / "setup_window.ps1").read_text(encoding="ascii")
    assert "' -Clean'" in window and "' -ResetSettings'" in window and "Test-Online" in window
    common = (ROOT / "scripts" / "ui_common.ps1").read_text(encoding="ascii")
    for needed in ("function Add-Choice", "function Show-Overlay", "function Blur-Window", "$script:OverlayAction"):
        assert needed in common, needed


def test_no_variable_takes_a_colours_name():
    """PowerShell ignores case: "$side = New-Object Panel" replaces the colour $Side, and
    "$card = ..." replaces $Card. That left the side column without its colour and the
    offline card invisible. Only the colour's own definition may assign its name."""
    import re
    common = (ROOT / "scripts" / "ui_common.ps1").read_text(encoding="ascii")
    colours = {c.lower() for c in re.findall(r"\$(\w+) = Rgb", common)}
    assert {"card", "side", "ink", "bg", "raised"} <= colours
    for name in ("ui_common.ps1", "setup_window.ps1", "uninstall_window.ps1"):
        text = (ROOT / "scripts" / name).read_text(encoding="ascii")
        for m in re.finditer(r"\$(\w+)\s*=(?!=)", text):
            if m.group(1).lower() in colours:
                assert text[m.end():m.end() + 6].strip().startswith("Rgb"), (name, m.group(0), text.count("\n", 0, m.start()) + 1)
