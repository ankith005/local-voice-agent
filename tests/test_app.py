"""The app's layout maths, animation curves and self-install (no Qt needed)."""
import pytest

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
    # no lock file (a developer copy): the requirements file itself
    assert install_requirements(["requirements-app.txt"], lambda line: None, run=run, lock="no-such.lock")
    assert calls[0][1:4] == ["-m", "pip", "install"] and calls[0][-2].endswith("requirements-app.txt")


def test_with_a_lock_file_missing_packages_come_from_it_checked_by_hash(tmp_path):
    lock = tmp_path / "requirements.lock"
    lock.write_text("pyyaml==6.0.2 --hash=sha256:" + "0" * 64 + "\n", encoding="utf-8")
    calls = []
    def run(cmd, **kw):
        calls.append(cmd)
        return type("R", (), {"returncode": 0, "stderr": ""})()
    assert install_requirements(["requirements-app.txt", "requirements-voice.txt"], lambda line: None, run=run, lock=lock)
    assert len(calls) == 1 and "--require-hashes" in calls[0] and calls[0][-2] == str(lock)


def test_every_requirements_file_exists():
    from agent.settings import ROOT
    for file in NEEDS:
        assert (ROOT / file).exists(), file


def test_installer_is_plain_ascii_for_windows_powershell():
    from agent.settings import ROOT
    script = (ROOT / "scripts" / "install.ps1").read_bytes()
    assert all(b < 128 for b in script), "Windows PowerShell 5.1 misreads non-ASCII in scripts without a BOM"
    assert (ROOT / "Install Jarvis.cmd").exists() and (ROOT / "Uninstall Jarvis.cmd").exists()
    text = script.decode("ascii")
    for step in ("Python.Python.3.12' 'Python 3.12' @('--scope', 'user')", "'Ollama.Ollama'", "pull $Model",
                 "agent.voice download", "--make-icon", "GetFolderPath('Startup')", "-m', 'agent.app'"):
        assert step in text, step


def test_state_words_use_the_wake_phrase():
    assert look.state_words("listening", "Hey Jarvis") == 'listening for "Hey Jarvis"'
    assert look.state_words("thinking", "Hey Jarvis") == "thinking"


def test_bubbles_never_cover_the_face():
    for bubble_h in (40, 90, 200):
        x, y = look.place_bubbles(900, 600, 280, bubble_h, SCREEN)
        assert y + bubble_h - 14 <= 600 + 4       # the visible bubble (above its 14 px margin) ends above the icon


def test_orb_frames_for_every_state():
    for state in look.STATE_COLOURS:
        calm, hovered = look.orb_frame(state, 1.0), look.orb_frame(state, 1.0, hover=True)
        assert calm["arcs"] and calm["core"][0] > 10
        if state != "asleep":
            assert hovered["glow"][2] > calm["glow"][2]                 # brighter on hover
    one, later = look.orb_frame("listening", 0.0), look.orb_frame("listening", 1.0)
    assert one["arcs"][0][2] != later["arcs"][0][2]                    # the rings turn


def test_app_icon_is_drawn():
    import pytest
    pytest.importorskip("PIL")
    from agent.app.icon import render_orb
    image = render_orb("listening", 0.4, 64)
    assert image.size == (64, 64) and image.getpixel((32, 32))[3] == 255


def test_frame_rate_fits_what_is_happening():
    assert look.frame_interval("listening") == 40                      # idle: ~25 fps
    assert look.frame_interval("listening", hover=True) == 16          # hover: smooth
    assert look.frame_interval("thinking") == 16
    assert look.frame_interval("asleep") == 100
    assert look.frame_interval("asleep", animating=True) == 16         # a click still animates smoothly


def test_fullscreen_check_is_safe_off_windows():
    from agent.app.desktop import fullscreen_app_running
    assert fullscreen_app_running() in (True, False)


def test_model_memory_and_processor_only_options():
    from agent.llm import LLM
    assert LLM(None, "m").keep_alive == "5m"
    assert "num_gpu" not in LLM(None, "m").options
    assert LLM(None, "m", {"use_gpu": False}).options["num_gpu"] == 0


def test_bubbles_read_well_over_any_wallpaper():
    """23 Dec (JarvisTest): the light bubble was hard to read over the wallpaper."""
    for kind, (background, text, _border) in look.BUBBLE_COLOURS.items():
        assert look.contrast_ratio(text, background) >= 4.5, kind
        assert background.startswith("#") and len(background) == 7, "solid, not see-through"
        assert background in look.bubble_css(kind)
    assert look.BUBBLE_FONT >= 11


def test_thinking_dots_move():
    assert [look.thinking_text(t) for t in range(5)] == ["Thinking", "Thinking.", "Thinking..", "Thinking...", "Thinking"]


def test_icons_fade_out_before_the_square_edge(tmp_path):
    """23 Dec: the glow reached the icon's edges, so Windows showed it inside a box."""
    pytest.importorskip("PIL")
    from PIL import Image
    from agent.app.icon import write_ico
    write_ico(tmp_path / "jarvis.ico")
    for name in ("jarvis.ico", "uninstall.ico"):
        image = Image.open(tmp_path / name)
        image.size = (256, 256)
        rgba = image.convert("RGBA")
        edge = [rgba.getpixel((x, y))[3] for x in range(256) for y in (0, 1, 254, 255)]
        edge += [rgba.getpixel((x, y))[3] for y in range(256) for x in (0, 1, 254, 255)]
        assert max(edge) == 0, name
        assert rgba.getpixel((128, 128))[3] == 255, name


def test_installer_fixes_from_the_first_clean_install():
    """Batch 1 on a new Windows account (23 Dec)."""
    from agent.settings import ROOT
    text = (ROOT / "scripts" / "install.ps1").read_text(encoding="ascii")
    assert "--source winget" in text and "winget.log" in text               # no Microsoft Store text (#2)
    assert "pip_progress.py" in text and "pip.log" in text                   # progress while pip works (#3)
    assert "CloseMainWindow" in text and "never need to open it or sign in" in text   # Ollama's window (#4)
    assert "agent.voice download --quiet" in text                            # no library warnings (#5)
    assert "Publisher = 'R.Ankith Rao'" in text and "uninstall.ico" in text  # (#9)
    assert "Test-Internet" in text and "no internet connection" in text and "--no-index" in text   # (#12)
    assert "did not match its recorded fingerprint" in text      # a real hash failure still says so


def test_uninstaller_offers_to_delete_the_folder_but_never_a_developer_copy():
    from agent.settings import ROOT
    text = (ROOT / "scripts" / "uninstall.ps1").read_text(encoding="ascii")
    assert "Delete it too? [y/N]" in text and "Jarvis settings backup" in text
    assert "'.git'" in text and "agent\\guardrails.py" in text       # only a real Jarvis folder, not the repo
