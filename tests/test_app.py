"""The app's layout maths, animation curves and self-install (no Qt needed)."""
from agent.app import look
from agent.app.__main__ import NEEDS, install_requirements, missing_requirements

SCREEN = (0, 0, 1920, 1040)       # left, top, width, height (above the taskbar)


def test_icon_starts_bottom_right_and_stays_on_screen():
    x, y = look.default_icon_position(SCREEN)
    assert x + look.ICON <= 1920 and y + look.ICON <= 1040 and x > 1700
    assert look.clamp_to_screen(-50, 5000, SCREEN) == (0, 1040 - look.ICON)
    assert look.clamp_to_screen(2500, 300, (1920, 0, 1920, 1080)) == (2500, 300)        # on the 2nd monitor: stays
    assert look.clamp_to_screen(3900, 300, (1920, 0, 1920, 1080)) == (3840 - look.ICON, 300)


def test_bubbles_go_above_or_below_and_stay_on_screen():
    x, y = look.place_bubbles(900, 600, 280, 120, SCREEN)
    assert y + 120 <= 600 + 14 and x == 900 + look.ICON // 2 - 140
    x, y = look.place_bubbles(900, 10, 280, 120, SCREEN)       # no room above: below
    assert y > 10
    x, y = look.place_bubbles(1880, 600, 280, 120, SCREEN)     # right edge
    assert x + 280 <= 1920


def test_chat_opens_beside_the_icon():
    x, y = look.place_chat(1800, 900, SCREEN)                   # icon bottom right: chat on its left
    assert x + look.CHAT_W <= 1800 and y + look.CHAT_H <= 1040
    x, y = look.place_chat(20, 900, SCREEN)                     # icon on the left: chat on its right
    assert x >= 20 + look.ICON
    x, y = look.place_chat(1800, 20, SCREEN)                    # near the top: pushed down onto the screen
    assert y >= 0


def test_animation_curves():
    assert look.squish(-1) == (1.0, 1.0) and look.squish(5) == (1.0, 1.0)
    sx, sy = look.squish(0.07)
    assert sx > 1 > sy                                          # squashed sideways just after a click
    assert look.ripple(0)[1] == 1 and look.ripple(1) is None
    assert look.ripple(0.35)[0] > look.ripple(0.1)[0]           # spreads out
    assert 0 <= look.breathe(1.0) <= 1
    assert look.blink(2.0) == 1.0 and look.blink(0.07) < 0.1    # mostly open; shut mid-blink


def test_bubbles_last_long_enough_to_read():
    assert look.bubble_seconds("Hi") < look.bubble_seconds("x" * 120) <= 15


def test_every_state_has_a_colour_and_words():
    assert set(look.STATE_COLOURS) == set(look.STATE_WORDS)


def test_missing_packages_are_found_and_installed():
    present = {"ollama", "yaml", "numpy", "openwakeword", "faster_whisper", "sounddevice", "PIL", "piper_tts"}
    find = lambda name: object() if name in present else None   # noqa: E731
    assert missing_requirements(find) == ["requirements-app.txt"]
    present.discard("piper_tts")
    assert missing_requirements(find) == ["requirements-voice.txt", "requirements-app.txt"]
    calls = []
    def run(cmd, **kw):
        calls.append(cmd)
        return type("R", (), {"returncode": 0, "stderr": ""})()
    assert install_requirements(["requirements-app.txt"], lambda line: None, run=run)
    assert calls[0][1:4] == ["-m", "pip", "install"] and calls[0][-2].endswith("requirements-app.txt")


def test_every_requirements_file_exists():
    from agent.settings import ROOT
    for file in NEEDS:
        assert (ROOT / file).exists(), file


def test_installer_is_plain_ascii_for_windows_powershell():
    from agent.settings import ROOT
    script = (ROOT / "scripts" / "install.ps1").read_bytes()
    assert all(b < 128 for b in script), "Windows PowerShell 5.1 misreads non-ASCII in scripts without a BOM"
    assert (ROOT / "Install Shiro.cmd").exists() and (ROOT / "Uninstall Shiro.cmd").exists()
    text = script.decode("ascii")
    for step in ("Python.Python.3.12' 'Python 3.12' @('--scope', 'user')", "'Ollama.Ollama'", "pull $Model",
                 "agent.voice download", "--make-icon", "GetFolderPath('Startup')", "-m', 'agent.app'"):
        assert step in text, step


def test_state_words_use_the_wake_phrase():
    assert look.state_words("listening", "Hey Shiro") == 'listening for "Hey Shiro"'
    assert look.state_words("thinking", "Hey Shiro") == "thinking"


def test_bubbles_never_cover_the_face():
    for bubble_h in (40, 90, 200):
        x, y = look.place_bubbles(900, 600, 280, bubble_h, SCREEN)
        assert y + bubble_h - 14 <= 600 + 4       # the visible bubble (above its 14 px margin) ends above the icon
