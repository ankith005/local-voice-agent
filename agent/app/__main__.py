"""Jarvis, the desktop app: a floating face, speech bubbles and a chat window.

    .venv\\Scripts\\pythonw -m agent.app                run it (pythonw = no console window)
    .venv\\Scripts\\python  -m agent.app --install-startup   start it when you sign in
    .venv\\Scripts\\python  -m agent.app --remove-startup
    .venv\\Scripts\\python  -m agent.app --make-icon         (re)draw assets\\jarvis.ico

The first time, use "Install Jarvis.cmd" in the project folder: it installs everything.
If a Python package goes missing later, the app installs it again by itself.
"""
import argparse
import importlib.util
import subprocess
import sys
import time
from pathlib import Path

from agent.settings import ROOT

# requirements file -> modules it provides (one missing module = install that file again)
NEEDS = {
    "requirements.txt": ["ollama", "yaml", "numpy"],
    "requirements-voice.txt": ["openwakeword", "faster_whisper", "sounddevice", "PIL", "piper_tts|piper"],
    "requirements-app.txt": ["PySide6"],
}
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def missing_requirements(find=importlib.util.find_spec):
    def have(module):   # "a|b": either name will do (piper-tts renamed its module)
        return any(find(name) is not None for name in module.split("|"))
    return [file for file, modules in NEEDS.items() if not all(have(m) for m in modules)]


def console_python():
    """pip must run with python.exe; pythonw.exe has no console for its output."""
    exe = Path(sys.executable)
    return str(exe.with_name("python.exe")) if exe.name.lower() == "pythonw.exe" else str(exe)


def install_requirements(files, log, run=subprocess.run, lock=None):
    lock = Path(lock) if lock else ROOT / "requirements.lock"
    if lock.exists():                     # exact versions, checked by hash (see SECURITY.md)
        files, extra = [str(lock)], ["--require-hashes"]
    else:
        extra = []
    for file in files:
        log(f"Installing missing packages from {file}…")
        result = run([console_python(), "-m", "pip", "install", *extra, "-r", str(ROOT / file), "--quiet"],
                     capture_output=True, text=True, encoding="utf-8", creationflags=NO_WINDOW)
        if result.returncode != 0:
            log(f"Couldn't install {file}:\n{result.stderr}")
            return False
    return True


APP_ID = "Jarvis.LocalVoiceAgent"


def keep_crash_reports(log):
    """pythonw has no console, so errors would vanish. Python errors in the windows go to
    jarvis.log; a hard crash (inside Qt) writes where it happened to logs/crash.log."""
    import faulthandler  # noqa: PLC0415
    import traceback  # noqa: PLC0415
    try:
        crash = open(ROOT / "logs" / "crash.log", "a", encoding="utf-8")   # noqa: SIM115 - open for the whole run
        crash.write(f"\n--- {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
        crash.flush()
        faulthandler.enable(file=crash, all_threads=True)
        keep_crash_reports.file = crash
    except OSError:
        pass

    def report(kind, value, tb):
        log("Error in the window (Jarvis keeps running):\n" + "".join(traceback.format_exception(kind, value, tb)))
    sys.excepthook = report


def set_taskbar_identity():
    """Without this, Windows groups our windows under python.exe and shows Python's icon
    in the taskbar. With it, they're Jarvis's own, with Jarvis's icon."""
    if sys.platform != "win32":
        return
    try:
        import ctypes  # noqa: PLC0415
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except Exception:
        pass


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--install-startup", action="store_true", help="start it when you sign in to Windows")
    ap.add_argument("--remove-startup", action="store_true", help="stop starting it at sign-in")
    ap.add_argument("--make-icon", action="store_true", help="draw the app icon (assets\\jarvis.ico)")
    args = ap.parse_args(argv)

    from agent import startup  # noqa: PLC0415
    if args.make_icon:
        from agent.app.icon import write_ico  # noqa: PLC0415
        print(f"Icon: {write_ico(startup.icon_file())}")
        return 0
    if args.install_startup or args.remove_startup:
        ok, message = startup.install() if args.install_startup else startup.remove()
        print(message)
        return 0 if ok else 1

    from agent.tray import Log, single_instance  # noqa: PLC0415
    lock = single_instance()
    if lock is None:
        print("Jarvis is already running (look for the floating face).")
        return 1
    log = Log(ROOT / "logs" / "jarvis.log")
    log(f"--- app starting ({time.strftime('%Y-%m-%d %H:%M')})")
    keep_crash_reports(log)

    missing = missing_requirements()
    if missing and not install_requirements(missing, log):
        return 1
    if missing:
        importlib.invalidate_caches()

    set_taskbar_identity()
    from agent.app.brain import Brain  # noqa: PLC0415
    from agent.app.ui import JarvisApp  # noqa: PLC0415
    from agent.settings import load_settings  # noqa: PLC0415

    settings = load_settings()
    from agent import privacy  # noqa: PLC0415
    removed = privacy.prune(ROOT / "logs", privacy.keep_days(settings))
    if removed:
        log(f"(deleted {removed} log file{'s' if removed != 1 else ''} older than {privacy.keep_days(settings)} days)")
    app = JarvisApp(settings, lambda emit: Brain(settings, emit, log=log), ROOT / "app.local.yaml", log)
    code = app.run()
    log("--- app stopped")
    lock.close()
    return code


if __name__ == "__main__":
    sys.exit(main())
