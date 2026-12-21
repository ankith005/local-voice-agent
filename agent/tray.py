"""Shiro in the background: a tray icon by the clock, no console window.

    .venv\\Scripts\\pythonw -m agent.tray          run it (pythonw = no window)
    python -m agent.tray --install-startup       start it when you sign in
    python -m agent.tray --remove-startup        stop starting it at sign-in

The tray icon's colour shows what it's doing; right-click it to Sleep / Wake, see the
log, or Quit. Saying "go to sleep" closes the microphone until you choose Wake.
"""
import argparse
import os
import socket
import sys
import threading
import time
import traceback
from datetime import datetime

from agent import persona
from agent.settings import ROOT, load_settings

LOCK_PORT = 47815          # only one copy may run; the second one finds this port taken
STATES = {                 # state: (colour, words for the tooltip)
    "starting": ((150, 150, 150), "starting"),
    "waiting": ((230, 160, 30), "waiting for Ollama"),
    "listening": ((40, 170, 80), "listening"),
    "thinking": ((50, 120, 220), "thinking"),
    "speaking": ((50, 120, 220), "speaking"),
    "asleep": ((110, 110, 110), "asleep, microphone off"),
    "error": ((210, 50, 50), "stopped by an error, see the log"),
}


# ---------------------------------------------------------------- small pieces

def single_instance(port=LOCK_PORT):
    """A socket that stays open while we run. None if another copy holds it."""
    lock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        lock.bind(("127.0.0.1", port))
    except OSError:
        lock.close()
        return None
    return lock


class Log:
    """Writes to logs/shiro.log (and the console, if there is one)."""

    def __init__(self, path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)

    def __call__(self, line):
        stamp = datetime.now().strftime("%H:%M:%S")
        with open(self.path, "a", encoding="utf-8") as f:
            for part in str(line).splitlines() or [""]:
                f.write(f"{stamp} {part}\n")
        if sys.stdout:
            try:
                print(line)
            except (OSError, ValueError):
                pass


def icon_image(state, size=64):
    """A round dot in the state's colour with a little ear: a dog-ish face."""
    from PIL import Image, ImageDraw  # noqa: PLC0415
    colour = STATES.get(state, STATES["starting"])[0]
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.ellipse((6, 10, size - 6, size - 2), fill=colour + (255,))
    draw.polygon([(10, 22), (14, 0), (28, 14)], fill=colour + (255,))          # ears
    draw.polygon([(size - 10, 22), (size - 14, 0), (size - 28, 14)], fill=colour + (255,))
    eye = (255, 255, 255, 255)
    draw.ellipse((20, 28, 28, 36), fill=eye)
    draw.ellipse((size - 28, 28, size - 20, 36), fill=eye)
    return image


# ---------------------------------------------------------------- the app

class TrayApp:
    """State and the background worker; the icon itself is plugged in by `start()`."""

    def __init__(self, settings, log, make_parts=None, retry_seconds=10):
        self.settings = settings
        self.log = log
        self.make_parts = make_parts or load_parts
        self.retry_seconds = retry_seconds
        self.state = "starting"
        self.asleep = threading.Event()
        self.awake = threading.Event()
        self.quitting = threading.Event()
        self.control = None
        self.icon = None

    # -- state shown in the tray
    def set_state(self, state):
        self.state = state
        if self.icon:
            self.icon.icon = icon_image(state)
            self.icon.title = f"{persona.name(self.settings)}: {STATES[state][1]}"
            self.icon.update_menu()

    def notify(self, message, title=None):
        if self.icon:
            try:
                self.icon.notify(message[:250], (title or persona.name(self.settings))[:60])
            except Exception:  # notifications are a nice-to-have
                pass

    # -- menu actions
    def sleep(self):
        self.awake.clear()
        self.asleep.set()
        if self.control:
            self.control.stopping.set()   # the loop stops at its next wait for the wake word
        self.set_state("asleep")
        self.log("(asleep: microphone off)")

    def wake(self):
        self.asleep.clear()
        self.awake.set()
        self.log("(awake)")

    def toggle(self, *_):
        self.wake() if self.asleep.is_set() else self.sleep()

    def quit(self, *_):
        self.quitting.set()
        self.awake.set()
        if self.control:
            self.control.stopping.set()
        if self.icon:
            self.icon.stop()

    def open_log(self, *_):
        os.startfile(self.log.path)  # noqa: S606 - opens the log in Notepad

    # -- the worker thread
    def work(self):
        try:
            self._work()
        except Exception:
            self.log(traceback.format_exc())
            self.set_state("error")
            self.notify("Stopped by an error. Right-click the tray icon → Show log.")

    def _work(self):
        from agent.voice.loop import Control, run  # noqa: PLC0415
        parts = None
        while parts is None and not self.quitting.is_set():
            try:
                parts = self.make_parts(self.settings, self.log)
            except ConnectionError as e:   # Ollama not up yet (e.g. right after sign-in)
                self.set_state("waiting")
                self.log(f"Waiting for Ollama ({e}); trying again in {self.retry_seconds}s.")
                self.quitting.wait(self.retry_seconds)
        while parts and not self.quitting.is_set():
            if self.asleep.is_set():
                self.set_state("asleep")
                self.awake.wait()
                continue
            self.control = Control(on_state=self.set_state)
            with parts["microphone"]() as mic:            # closed while asleep: really off
                reason = run(parts["agent"], parts["tools"], self.settings, parts["speaker"], mic,
                             parts["wake"], parts["stt"], beep=parts.get("beep"), log=self.log,
                             control=self.control, show_list=lambda q, items: self.notify("\n".join(items), q))
            if reason == "goodbye":
                self.quit()
            elif reason == "sleep":
                self.sleep()


def load_parts(settings, log):
    """The agent and voice parts. Raises ConnectionError while Ollama isn't reachable."""
    import ollama  # noqa: PLC0415

    from agent.actions import System, Tools  # noqa: PLC0415
    from agent.core import Agent  # noqa: PLC0415
    from agent.voice.__main__ import known_names, voice_settings  # noqa: PLC0415
    from agent.voice.audio import Microphone, beep  # noqa: PLC0415
    from agent.voice.stt import Transcriber  # noqa: PLC0415
    from agent.voice.tts import Speaker, voice_files  # noqa: PLC0415
    from agent.voice.wake import WakeWord  # noqa: PLC0415

    tools = Tools(settings, system=System(), root=ROOT)
    agent = Agent(settings, tools, ollama.Client())
    log(f"Loading {settings['model']}…")
    try:
        agent.warm_up()
    except Exception as e:
        raise ConnectionError(str(e)) from e
    v = voice_settings(settings)
    model = voice_files(v["voice"], v["voices_folder"])[0]
    if not model.exists():
        raise FileNotFoundError("Voice files missing. Run: python -m agent.voice download")
    log("Loading voice…")
    return {
        "agent": agent, "tools": tools,
        "speaker": Speaker(model, v["effect"]),
        "stt": Transcriber(v["stt_model"], hints=known_names(settings)),
        "wake": WakeWord(v["wake_word"], v["wake_threshold"], v["wake_vad"]),
        "microphone": lambda: Microphone(v["input_device"]),
        "beep": beep,
    }


def start(app):
    """Show the tray icon and run the worker beside it (pystray needs the main thread)."""
    import pystray  # noqa: PLC0415

    name = persona.name(app.settings)
    menu = pystray.Menu(
        pystray.MenuItem(lambda _: f"{name}: {STATES[app.state][1]}", None, enabled=False),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem(lambda _: "Wake" if app.asleep.is_set() else "Sleep (microphone off)",
                         app.toggle, default=True),
        pystray.MenuItem("Show log", app.open_log),
        pystray.MenuItem("Quit", app.quit),
    )
    app.icon = pystray.Icon("local-voice-agent", icon_image("starting"), f"{name}: starting", menu)

    def setup(icon):
        icon.visible = True
        threading.Thread(target=app.work, daemon=True).start()

    app.icon.run(setup=setup)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--install-startup", action="store_true", help="start it when you sign in to Windows")
    ap.add_argument("--remove-startup", action="store_true", help="stop starting it at sign-in")
    args = ap.parse_args(argv)

    if args.install_startup or args.remove_startup:
        from agent import startup  # noqa: PLC0415
        ok, message = startup.install() if args.install_startup else startup.remove()
        print(message)
        return 0 if ok else 1

    lock = single_instance()
    if lock is None:
        print("It's already running (look for the tray icon by the clock).")
        return 1
    settings = load_settings()
    log = Log(ROOT / "logs" / "shiro.log")
    log(f"--- {persona.name(settings)} starting ({time.strftime('%Y-%m-%d')})")
    try:
        import pystray  # noqa: F401, PLC0415
    except ImportError:
        print("The tray needs two small packages. Run: pip install -r requirements-voice.txt")
        return 1
    start(TrayApp(settings, log))
    log("--- stopped")
    lock.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
