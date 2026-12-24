"""Set up and check each voice part on this PC.

    python -m agent.voice download        get the voice files (once, ~600 MB, needs internet)
    python -m agent.voice check mic       is the microphone hearing you?
    python -m agent.voice check speak     can it talk?
    python -m agent.voice check wake      does it hear "Hey Jarvis"?
    python -m agent.voice check stt       does it understand what you say, and how fast?
    python -m agent.voice check           all four, one after another
    python -m agent.voice try-voices      hear male voices with robot effects and pick one
"""
import argparse
import sys
import time
import urllib.request
from pathlib import Path

from agent.settings import ROOT, load_settings
from agent.voice.wake import phrase_for


def voice_settings(settings):
    v = settings.get("voice") or {}
    return {
        "wake_word": v.get("wake_word", "hey_jarvis"),
        "wake_phrase": v.get("wake_phrase") or phrase_for(v.get("wake_word", "hey_jarvis")),
        "wake_threshold": float(v.get("wake_threshold", 0.4)),
        "wake_vad": float(v.get("wake_vad", 0.5)),
        "stt_model": v.get("stt_model", "small.en"),
        "stt_beam": int(v.get("stt_beam", 3)),
        "voice": v.get("voice", "en_US-hfc_male-medium"),
        "effect": v.get("voice_effect", "none"),
        "voices_folder": ROOT / v.get("voices_folder", "models/voices"),
        "input_device": v.get("input_device"),
        "accent": __import__("agent.voice.accent", fromlist=["resolve"]).resolve(settings),
    }


def known_names(settings):
    """Names speech recognition should expect: apps, games, sites, modes, project folders."""
    from agent import persona  # noqa: PLC0415
    names = ["Jarvis", persona.name(settings)]
    for table in ("apps", "games", "sites", "modes"):
        names += list(settings.get(table) or {})
    for mode in (settings.get("modes") or {}).values():
        if isinstance(mode, dict):
            names += [step.get("title") for step in mode.get("steps") or [] if step.get("title")]
    return list(dict.fromkeys(names))


# ---------------------------------------------------------------- download

def get_voice(name, folder):
    """Download one Piper voice (two files) unless it's already there. True if ready."""
    from agent.voice.tts import voice_files, voice_urls
    model, config = voice_files(name, folder)
    folder.mkdir(parents=True, exist_ok=True)
    for url, target in zip(voice_urls(name), (model, config)):
        if target.exists():
            print(f"  ✓ {target.name} (already here)")
            continue
        print(f"  ↓ {target.name} …", end=" ", flush=True)
        try:
            urllib.request.urlretrieve(url, target)  # noqa: S310 - fixed Hugging Face URL
        except OSError as e:
            print(f"couldn't download ({e})")
            target.unlink(missing_ok=True)
            return False
        print(f"{target.stat().st_size / 1e6:.0f} MB")
    return True


def quiet_downloads():
    """The download libraries print progress bars and harmless warnings (Hugging Face's
    "symlinks" and "unauthenticated requests" notes). One clean line per file is enough."""
    import logging
    import os
    import warnings
    for name, value in (("HF_HUB_DISABLE_SYMLINKS_WARNING", "1"), ("HF_HUB_DISABLE_PROGRESS_BARS", "1"),
                        ("HF_HUB_VERBOSITY", "error"), ("TQDM_DISABLE", "1"), ("HF_HUB_DISABLE_TELEMETRY", "1")):
        os.environ.setdefault(name, value)
    warnings.filterwarnings("ignore", module="huggingface_hub")
    logging.getLogger("huggingface_hub").setLevel(logging.ERROR)


def wake_files_present(name):
    """openwakeword keeps its models inside the package: the wake word plus three helpers."""
    try:
        import openwakeword
    except ImportError:
        return False
    folder = Path(openwakeword.__file__).parent / "resources" / "models"
    needed = (name, "embedding_model", "melspectrogram")
    return folder.is_dir() and all(any(folder.glob(f"{n}*.onnx")) for n in needed)


def stt_present(model):
    try:
        from faster_whisper import download_model
        download_model(model, local_files_only=True)
        return True
    except Exception:
        return False


def download(settings, quiet=False):
    """Get the voice files that aren't here yet. True when everything is ready."""
    if quiet:
        quiet_downloads()
    v = voice_settings(settings)
    print("Downloading the voice files. This is the only part of voice that uses the internet.\n")
    ok = get_voice(v["voice"], v["voices_folder"])

    if wake_files_present(v["wake_word"]):
        print(f"  ✓ wake word '{v['wake_word']}' (already here)")
    else:
        print(f"  ↓ wake word '{v['wake_word']}' …", end=" ", flush=True)
        try:
            import openwakeword
            openwakeword.utils.download_models(model_names=[v["wake_word"]])
            print("done")
        except Exception as e:
            print(f"couldn't download ({type(e).__name__})")
            ok = False

    if stt_present(v["stt_model"]):
        print(f"  ✓ speech recognition '{v['stt_model']}' (already here)")
    else:
        print(f"  ↓ speech recognition '{v['stt_model']}' (the biggest, a few hundred MB) …", end=" ", flush=True)
        try:
            from faster_whisper import download_model
            download_model(v["stt_model"])
            print("done")
        except Exception as e:
            print(f"couldn't download ({type(e).__name__})")
            ok = False
    print("\nAll voice files are ready." if ok else "\nSome voice files are missing (no internet?).")
    return ok


# ---------------------------------------------------------------- checks

def check_mic(settings, seconds=6):
    from agent.voice.audio import Microphone, devices, level, meter
    v = voice_settings(settings)
    try:
        default = devices()[v["input_device"]] if v["input_device"] is not None else None
    except Exception:
        default = None
    name = default["name"] if default else "the default microphone"
    print(f"Microphone: {name}. Talk for {seconds} seconds…\n")
    loudest, quietest = 0.0, 1e9
    with Microphone(v["input_device"]) as mic:
        start = time.time()
        for frame in mic.frames():
            value = level(frame)
            loudest, quietest = max(loudest, value), min(quietest, value)
            print(f"\r  {meter(value)}  {value:6.0f}", end="", flush=True)
            if time.time() - start > seconds:
                break
    print(f"\n\n  Quietest {quietest:.0f}, loudest {loudest:.0f}.")
    if loudest < 300:
        print("  ✗ Very quiet: check the microphone isn't muted, or pick another one in Windows sound settings"
              " (or set voice.input_device in config.local.yaml).")
    elif loudest > 30000:
        print("  ⚠ Very loud (clipping): lower the microphone volume a little in Windows sound settings.")
    else:
        print("  ✓ The microphone hears you.")
    return loudest >= 300


def check_speak(settings):
    from agent.voice.tts import Speaker, voice_files
    v = voice_settings(settings)
    model, _ = voice_files(v["voice"], v["voices_folder"])
    if not model.exists():
        print(f"  ✗ Voice file missing ({model.name}). Run:  python -m agent.voice download")
        return False
    start = time.time()
    speaker = Speaker(model, v["effect"])
    loaded = time.time() - start
    text = "Hello! I'm your local assistant. If you can hear me, speech output works."
    start = time.time()
    samples, rate = speaker.audio(text)
    made = time.time() - start
    print(f"Speaking (voice loaded in {loaded:.1f}s, sentence made in {made:.2f}s)…")
    from agent.voice.audio import play
    play(samples, rate)
    print("  ✓ Did you hear it? If not, check the speaker volume and default output device.")
    return True


def _scores(mic, wake, seconds, show):
    """Wake word scores for `seconds` of microphone audio."""
    scores, start, last, best_now = [], time.time(), time.time(), 0.0
    mic.clear()
    for frame in mic.frames():
        score = wake.score(frame)
        scores.append(score)
        best_now = max(best_now, score)
        if time.time() - last >= 0.5:
            left = max(0, seconds - (time.time() - start))
            print(f"\r  {show} {left:4.0f}s left   score now: {best_now:.2f}   ", end="", flush=True)
            best_now, last = 0.0, time.time()
        if time.time() - start > seconds:
            break
    print()
    return scores


def check_wake(settings, say_seconds=20, talk_seconds=15):
    """Calibrate: say the wake phrase a few times, then talk normally. It recommends a
    threshold that catches your voice but not ordinary conversation."""
    from agent.voice.audio import Microphone
    from agent.voice.wake import WakeWord, peaks, recommend_threshold
    v = voice_settings(settings)
    wake = WakeWord(v["wake_word"], v["wake_threshold"], v["wake_vad"])
    phrase = v["wake_phrase"]
    print(f"Voice-activity check: {'on' if wake.vad else 'off'}. Current threshold: {v['wake_threshold']}.\n")
    with Microphone(v["input_device"]) as mic:
        print(f"Part 1: say \"{phrase}\" 5 times, with a short pause between, as you normally would.")
        wake_peaks = peaks(_scores(mic, wake, say_seconds, "saying it…"))
        wake.reset()
        print(f"\nPart 2: now talk normally for {talk_seconds} seconds WITHOUT saying it "
              "(read something aloud, or describe your day).")
        talk = _scores(mic, wake, talk_seconds, "talking…  ")
    talk_max = max(talk, default=0.0)
    heard = [p for p in wake_peaks if p >= v["wake_threshold"]]
    print(f"\n  Your attempts peaked at: {', '.join(f'{p:.2f}' for p in wake_peaks) or 'nothing'}")
    print(f"  Normal talk reached:      {talk_max:.2f}")
    print(f"  With the current threshold ({v['wake_threshold']}): heard {len(heard)} of {len(wake_peaks)}.")
    best = recommend_threshold(wake_peaks, talk_max)
    if best is None and wake_peaks:
        print("\n  ✗ Your attempts and normal talk score too close to tell apart reliably.\n"
              "    Try: sit closer to the mic, say it as two clear words, or we'll add\n"
              "    a keyboard shortcut to start listening instead.")
        return False
    if best is None:
        print("\n  ✗ Didn't hear any attempts. Run 'check mic' first, then try a little louder.")
        return False
    would_hear = sum(p >= best for p in wake_peaks)
    print(f"\n  Recommended threshold: {best}  (would hear {would_hear} of {len(wake_peaks)}, "
          f"normal talk stays below by {best - talk_max:.2f})")
    if abs(best - v["wake_threshold"]) >= 0.05:
        print("  Add this line to config.local.yaml, inside your existing 'voice:' section\n"
              "  (don't add a second 'voice:' line, or the first one's settings are lost):\n")
        print(f"  wake_threshold: {best}")
    else:
        print("  ✓ The current threshold already fits your voice.")
    return True


def check_stt(settings, rounds=3):
    from agent.voice.audio import Microphone, beep
    from agent.voice.listen import record_utterance
    from agent.voice.stt import Transcriber
    v = voice_settings(settings)
    print(f"Loading speech recognition ({v['stt_model']})…", end=" ", flush=True)
    start = time.time()
    stt = Transcriber(v["stt_model"], hints=known_names(settings), beam_size=v["stt_beam"])
    print(f"{time.time() - start:.1f}s")
    print("Wait for each \"Speak now\" and the beep, then say a command (without \"Hey Jarvis\"),\n"
          "e.g. \"open android folder\" or \"set a timer for 5 minutes\".\n")
    ok = False
    with Microphone(v["input_device"]) as mic:
        for number in range(1, rounds + 1):
            print(f"  🎤 Speak now ({number} of {rounds})")
            mic.clear()
            beep()
            mic.clear()
            audio = record_utterance(mic.frames(), start_timeout=7.0)
            if audio is None:
                print("  (didn't hear anything)")
                continue
            start = time.time()
            text = stt.transcribe(audio)
            print(f"  heard: \"{text}\"   ({len(audio) / 16000:.1f}s of speech, understood in {time.time() - start:.2f}s)")
            ok = ok or bool(text)
    print("\n  ✓ Speech recognition works." if ok else "\n  ✗ Nothing understood. Run 'check mic' first.")
    return ok


MALE_VOICES = [("en_US-ryan-medium", "Ryan, US English"),
               ("en_GB-alan-medium", "Alan, British English"),
               ("en_US-hfc_male-medium", "HFC, US English")]


def try_voices(settings):
    """Play each male voice with each effect, then say which settings to use."""
    from agent.voice.audio import play
    from agent.voice.tts import EFFECTS, Speaker, voice_files
    v = voice_settings(settings)
    print("This downloads up to 3 male voices (about 63 MB each, once), then plays each one\n"
          "plain, as a robot and as a deep robot.\n")
    text = "Hello. I am your local assistant. Starting work mode now."
    menu = []
    for name, label in MALE_VOICES:
        if not get_voice(name, v["voices_folder"]):
            continue
        speaker = Speaker(voice_files(name, v["voices_folder"])[0])
        plain, rate = speaker.audio(text)
        from agent.voice.tts import robotize
        for effect in EFFECTS:
            menu.append((name, effect))
            print(f"  {len(menu)}. {label}: {effect}")
            play(robotize(plain, rate, effect), rate)
            time.sleep(0.3)
    if not menu:
        print("No voices could be downloaded.")
        return False
    answer = input("\nWhich number did you like best? (Enter to keep the current one) > ").strip()
    if answer.isdigit() and 1 <= int(answer) <= len(menu):
        name, effect = menu[int(answer) - 1]
        print("\nIn config.local.yaml, inside your 'voice:' section (add 'voice:' first if there isn't one):\n")
        print(f"voice:\n  voice: {name}\n  voice_effect: {effect}")
    return True


CHECKS = {"mic": check_mic, "speak": check_speak, "wake": check_wake, "stt": check_stt}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["download", "check", "try-voices", "mics"])
    ap.add_argument("part", nargs="?", choices=list(CHECKS), help="check one part only")
    ap.add_argument("--quiet", action="store_true", help="download: no progress bars or library warnings")
    args = ap.parse_args(argv)
    settings = load_settings()
    try:
        if args.command == "download":
            if not download(settings, quiet=args.quiet):
                sys.exit(1)
            return
        if args.command == "mics":              # what Windows lists, as Jarvis sees it
            from agent.voice.devices import microphones  # noqa: PLC0415
            default, names = microphones()
            if names is None:
                print("Windows' list of microphones couldn't be read.")
                sys.exit(1)
            for name in names:
                print(("* " if name == default else "  ") + name)
            print("(* = the default)")
            return
        if args.command == "try-voices":
            try_voices(settings)
            return
        parts = [args.part] if args.part else list(CHECKS)
        results = {}
        for part in parts:
            print(f"\n=== {part} ===")
            results[part] = CHECKS[part](settings)
        if len(parts) > 1:
            print("\n" + "  ".join(f"{p}: {'✓' if ok else '✗'}" for p, ok in results.items()))
    except ModuleNotFoundError as e:
        sys.exit(f"\nMissing package ({e.name}). Install the voice packages first:\n"
                 "  .venv\\Scripts\\python -m pip install -r requirements-voice.txt")
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
