"""Chat with the agent by typing. Voice comes in phase 2, on top of the same loop.

    python -m agent              type commands; actions really happen
    python -m agent --dry-run    same, but only shows what it would do
    python -m agent --say "start work"   run one command and exit
"""
import argparse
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


def ask_choice(question, options):
    print(f"   {question}")
    for number, option in enumerate(options, 1):
        print(f"     {number}. {option}")
    try:
        answer = input("   Number (Enter to skip) > ").strip()
    except EOFError:
        return None
    return int(answer) - 1 if answer.isdigit() and 1 <= int(answer) <= len(options) else None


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
    tools = Tools(settings, system=system, confirm=ask_yes_no, ask=ask_text, choose=ask_choice, root=ROOT)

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
