"""Chat with the agent by typing. Voice comes in phase 2, on top of the same loop.

    python -m agent              type commands; actions really happen
    python -m agent --dry-run    same, but only shows what it would do
    python -m agent --say "start work"   run one command and exit
"""
import argparse
import re
import sys

from agent.actions import DryRunSystem, System, Tools
from agent.core import Agent
from agent.settings import ROOT, load_settings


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


def pick_by_words(answer, options):
    """'run terminal here' -> '🖥 Open a terminal here'; 'src' -> 'src\\'. None if unclear."""
    def words(text):
        return {w for w in re.findall(r"[a-z0-9.]+", text.lower()) if len(w) >= 2} - {"the", "a", "in", "it", "this"}
    wanted = words(answer)
    scores = [len(wanted & words(option)) for option in options]
    best = max(scores, default=0)
    return scores.index(best) if best and scores.count(best) == 1 else None


def show(reply):
    for name, args, result in reply.actions:
        mark = "✓" if result.ok else "✗"
        print(f"   {mark} {name}({', '.join(f'{k}={v!r}' for k, v in args.items())})")
    if reply.text:
        print(f"agent> {reply.text}")
    print(f"   ({reply.route}, {reply.seconds:.2f}s)")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="show actions without doing them")
    ap.add_argument("--say", help="run one command and exit")
    args = ap.parse_args(argv)

    settings = load_settings()
    system = DryRunSystem(real_fetch=True) if args.dry_run else System()  # reading the web is allowed in dry runs
    tools = Tools(settings, system=system, confirm=ask_yes_no, ask=ask_text, choose=ask_choice, inform=say, root=ROOT)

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
        show(agent.handle(args.say))
        return

    print("Type a command, or 'exit'.\n")
    while True:
        try:
            text = input("you> ")
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if text.strip().lower() in {"exit", "quit", "bye"}:
            break
        if text.strip():
            show(agent.handle(text))
    if tools.timers and any(t.is_alive() for t in tools.timers):
        print("Note: timers stop when the agent closes.")


if __name__ == "__main__":
    main()
