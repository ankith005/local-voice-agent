"""Chat with the agent by typing. Voice comes in phase 2, on top of the same loop.

    python -m agent              type commands; actions really happen
    python -m agent --dry-run    same, but only shows what it would do
    python -m agent --say "start work"   run one command and exit
    python -m agent --voice      talk to it: say "Hey Jarvis", then a command
    python -m agent --voice --ptt   press Enter instead of the wake word
"""
import argparse
import re
import sys

from agent import persona
from agent.actions import DryRunSystem, System, Tools
from agent.core import Agent
from agent.settings import ROOT, load_settings
from agent.understand import pick_by_words  # noqa: F401  (kept importable from here)


def ask_yes_no(question):
    try:
        return input(f"   {question} [y/N] ").strip().lower() in {"y", "yes"}
    except EOFError:
        return False


def ask_text(question):
    try:
        return input(f"   {question}\n   (Enter to skip) > ")
    except EOFError:
        return ""


def say(message):
    print(f"   {message}")


def ask_choice(question, options):
    print(f"   {question}")
    for number, option in enumerate(options, 1):
        print(f"     {number}. {option}")
    while True:
        try:
            answer = input("   Number or words (Enter to skip) > ").strip()
        except EOFError:
            return None
        if not answer:
            return None
        if answer.isdigit() and 1 <= int(answer) <= len(options):
            return int(answer) - 1
        picked = None if answer.isdigit() else pick_by_words(answer, options)
        if picked is not None:
            return picked
        print("   I didn't catch which one. Type its number, or a few more words.")


def show(reply, label="agent"):
    for name, args, result in reply.actions:
        mark = "✓" if result.ok else "✗"
        print(f"   {mark} {name}({', '.join(f'{k}={v!r}' for k, v in args.items())})")
    if reply.text:
        print(f"{label}> {reply.text}")
    print(f"   ({reply.route}, {reply.seconds:.2f}s)")


def main(argv=None, client=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="show actions without doing them")
    ap.add_argument("--say", help="run one command and exit")
    ap.add_argument("--voice", action="store_true", help="listen for the wake word and answer out loud")
    ap.add_argument("--ptt", action="store_true", help="with --voice: press Enter to talk instead of the wake word")
    args = ap.parse_args(argv)

    settings = load_settings()
    system = DryRunSystem(real_fetch=True) if args.dry_run else System()  # reading the web is allowed in dry runs
    tools = Tools(settings, system=system, confirm=ask_yes_no, ask=ask_text, choose=ask_choice, inform=say, root=ROOT)

    if client is None:
        import ollama
        client = ollama.Client()
    agent = Agent(settings, tools, client)
    print(f"Loading {settings['model']}…", end=" ", flush=True)
    try:
        agent.warm_up()
    except Exception as e:
        sys.exit(f"\nCan't reach the model ({e}). Is the Ollama app running? Is the model downloaded?")
    print("ready." + ("  (dry run: nothing will really happen)" if args.dry_run else ""))

    if args.say:
        show(agent.handle(args.say), persona.name(settings).lower())
        return

    if args.voice:
        run_voice(settings, agent, tools, push_to_talk=args.ptt)
        return

    print(f"{persona.name(settings)} is listening. Type a command, or 'exit'. (Try: who are you?)\n")
    while True:
        try:
            text = input("you> ")
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if text.strip().lower() in {"exit", "quit", "bye"}:
            break
        if text.strip():
            show(agent.handle(text), persona.name(settings).lower())  # follows a rename at once
    if tools.timers and any(t.is_alive() for t in tools.timers):
        print("Note: timers stop when the agent closes.")


def run_voice(settings, agent, tools, push_to_talk=False):
    """Load the voice parts, then run the spoken loop until "goodbye" or Ctrl+C."""
    try:
        from agent.voice.__main__ import known_names, voice_settings
        from agent.voice.audio import Microphone, beep
        from agent.voice.loop import run
        from agent.voice.stt import Transcriber
        from agent.voice.tts import Speaker, voice_files
        from agent.voice.wake import WakeWord
    except ImportError as e:
        sys.exit(f"Voice isn't installed ({e}). Run: pip install -r requirements-voice.txt")
    v = voice_settings(settings)
    model = voice_files(v["voice"], v["voices_folder"])[0]
    if not model.exists():
        sys.exit("The voice files aren't downloaded yet. Run: python -m agent.voice download")
    print("Loading voice…", end=" ", flush=True)
    speaker = Speaker(model, v["effect"])
    stt = Transcriber(v["stt_model"], hints=known_names(settings), beam_size=v["stt_beam"])
    wake = None if push_to_talk else WakeWord(v["wake_word"], v["wake_threshold"], v["wake_vad"])
    print("ready.")
    try:
        while True:
            with Microphone(v["input_device"]) as mic:   # closed while asleep: the mic is really off
                reason = run(agent, tools, settings, speaker, mic, wake, stt, push_to_talk=push_to_talk, beep=beep)
            if reason != "sleep":
                break
            input("Sleeping, microphone off. Press Enter to wake him. ")
    except (KeyboardInterrupt, EOFError):
        print()
    if tools.timers and any(t.is_alive() for t in tools.timers):
        print("Note: timers stop when the agent closes.")


if __name__ == "__main__":
    main()
