"""The voice loop: "Hey Jarvis" -> listen -> agent -> speak, plus spoken questions.

    python -m agent --voice          wake word
    python -m agent --voice --ptt    press Enter to talk (push-to-talk)

The agent's tools talk back through four callbacks (confirm, ask, choose, inform).
Here they speak the question and listen for the answer, so the same tools work by
typing and by voice.
"""
import re
import time
import unicodedata

from agent import persona
from agent.understand import choice_in, yes_or_no

# "Open WhatsApp" or "now open android folder" said as an answer: a new command, not an answer
COMMAND = re.compile(r"^\W*(?:(?:no|now|ok|okay|actually|instead|just|please|wait)[\s,]+)*"
                     r"((?:open|launch|play|start|close|quit|search|find|show|run|set|list|tell|what'?s|who|"
                     r"create|make|delete|remove|go)\b.*)$",
                     re.I)
from agent.understand import CANCEL, Cancelled, is_cancel  # noqa: E402  ("leave it" ends the whole task)
# the whole sentence ("goodbye", "bye Jarvis"), so "quit spotify" closes Spotify, not Jarvis
GOODBYE = re.compile(r"^\W*(?:good ?bye|bye(?: bye)?|exit|quit|see you(?: later)?)(?:\W+(?:jarvis|for now))?\W*$",
                     re.I)
LEADING_FILLER = re.compile(r"^\W*(?:(?:no|please|ok|okay|now|just|you|so|hey jarvis|jarvis|and|then|alright)\W+)+", re.I)
SLEEP_ANYWHERE = re.compile(r"\b(?:go(?:ing)?\s+(?:back\s+)?to\s+sleep|stop\s+listening|take\s+a\s+(?:break|nap)|"
                            r"mute\s+yourself|sleep\s+now)\b", re.I)


def wants_sleep(text):
    """'go to sleep', 'No, go to sleep.', 'Please go to sleep', 'stop the timer and you go to sleep'."""
    short = LEADING_FILLER.sub("", text or "")
    return bool(SLEEP.match(short)) or (len(short.split()) <= 10 and bool(SLEEP_ANYWHERE.search(short)))


def wants_goodbye(text):
    return bool(GOODBYE.match(LEADING_FILLER.sub("", text or "")))


SLEEP = re.compile(r"^\W*(?:(?:go to |go back to )?sleep|stop listening|pause|take a break|mute yourself)\b", re.I)


def strip_wake_words(text, names=("jarvis",)):
    """'Hey Jarvis, open android folder' -> 'open android folder'."""
    pattern = r"^\W*(?:(?:hey|hi|okay|ok)\W+)?(?:" + "|".join(re.escape(n) for n in names) + r")\b\W*"
    return re.sub(pattern, "", text, flags=re.I).strip()


KEEP_SYMBOLS = set("°©®™")   # symbols a voice reads correctly ("20°C")


def speakable(text):
    """Drop what a voice would read out wrongly: emojis ('dog'), symbols, **markdown**."""
    text = "".join(c for c in text
                   if c in KEEP_SYMBOLS or unicodedata.category(c) not in {"So", "Sk", "Cs", "Co", "Cn"}
                   and c not in "\u200d\ufe0f\ufe0e")          # emoji joiners and variation marks
    text = re.sub(r"[*_`#>]+", "", text)                        # markdown
    return re.sub(r"\s+", " ", text).strip()


def spoken(text, limit=600, list_items=5):
    """What to say out loud (the screen shows everything).

    Sentences are spoken in full. Only lists are shortened (a folder with 30 items),
    and a very long text stops at the end of a sentence, never in the middle."""
    text = re.sub(r"[A-Za-z]:\\(?:[^\s,;\\]+\\)*([^\s,;\\]+)", r"\1", text)   # P:\Android\loadkom -> loadkom
    text = speakable(text.replace("\\", " "))
    head, colon, rest = text.partition(": ")
    items = [i for i in re.split(r",\s*|;\s*|\n+", rest if colon else text) if i.strip()]
    if len(items) > list_items + 2 and all(len(i) < 40 for i in items):   # looks like a list
        more = len(items) - list_items
        shown = ", ".join(i.strip() for i in items[:list_items])
        return f"{head}: {shown}, and {more} more, on screen." if colon else f"{shown}, and {more} more, on screen."
    if len(text) <= limit:
        return text
    sentences = re.split(r"(?<=[.!?])\s+", text)
    out = ""
    for sentence in sentences:
        if len(out) + len(sentence) > limit and out:
            break
        out += sentence + " "
    return out.strip() + " The rest is on screen."


# ---------------------------------------------------------------- asking like a person

ACTION_WORDS = {"open", "look", "search", "run", "cancel", "add", "use", "skip", "go", "show", "start", "stop",
                "try", "set", "type", "keep", "close", "launch", "play", "leave", "pick", "browse", "make", "none"}
WHAT_NOW = re.compile(r"\s*(?:what would you like(?: to do)?|what should i do|what now)\?\s*$", re.I)
DRIVE_PATH = re.compile(r"^[A-Za-z]:\\")


def humanize(name):
    """'loadbazzar-mobile-app' -> 'loadbazzar mobile app' (how you'd say it)."""
    return re.sub(r"[-_]+", " ", str(name)).strip()


def _clean_option(option):
    return re.sub(r"^[^\w]+", "", str(option)).rstrip("\\").strip()     # drop emoji and trailing \


def describe_paths(paths):
    """Say paths the way a person would: just the name, unless two have the same name;
    then where each one is ('the one on the P drive', 'the one in loadbazzar mobile app')."""
    from pathlib import PureWindowsPath  # noqa: PLC0415
    parts = [PureWindowsPath(p) for p in paths]
    names = [humanize(p.name or p.anchor) for p in parts]
    if len({n.lower() for n in names}) == len(names):
        return names
    out = []
    for path, name in zip(parts, names):
        same = sum(n.lower() == name.lower() for n in names) > 1
        if not same:
            out.append(name)
        elif path.parent == PureWindowsPath(path.anchor):
            out.append(f"the one on the {path.drive.rstrip(':')} drive")
        else:
            out.append(f"the one in {humanize(path.parent.name)}")
    return out


def join_or(items):
    items = [i for i in items if i]
    if len(items) <= 2:      # "search another folder or drive, or cancel": a comma when an item has its own "or"
        return (", or " if any(" or " in i for i in items) else " or ").join(items)
    return ", ".join(items[:-1]) + ", or " + items[-1]


def first_upper(text):
    return text[:1].upper() + text[1:]


def join_and(items):
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def spoken_labels(options):
    """How each option is said: paths described ('the one on the P drive'), names humanized."""
    clean = [_clean_option(o) for o in options]
    is_path = [bool(DRIVE_PATH.match(o)) for o in clean]
    described = iter(describe_paths([o for o, p in zip(clean, is_path) if p])) if any(is_path) else iter(())
    return [next(described) if p else humanize(o) for o, p in zip(clean, is_path)]


def natural_choices(question, options, most=5):
    """One spoken sentence for a choice: no numbers read out, no 'option one'.
    'Found P:\\Android. What would you like?' + [Open it in File Explorer, Look inside it here, …]
    -> 'Found Android. Should I open it in File Explorer, look inside it here, or open it in VS Code?'"""
    clean = [_clean_option(o) for o in options]
    is_folder = [str(o).rstrip().endswith("\\") for o in options]       # listings mark folders with a \
    is_path = [bool(DRIVE_PATH.match(o)) for o in clean]
    if any(is_path):
        described = iter(describe_paths([o for o, p in zip(clean, is_path) if p]))
        clean = [next(described) if p else o for o, p in zip(clean, is_path)]
    actions = [o for o in clean if o.split()[:1] and o.split()[0].lower() in ACTION_WORDS]
    things = [(not is_folder[i], humanize(o) if not is_path[i] else o) for i, o in enumerate(clean)
              if o not in actions and not o.lower().startswith("up one level")]
    things = [t for _, t in sorted(things, key=lambda pair: pair[0])]    # folders first, then files
    base = speakable(spoken(question))
    base = re.sub(r"(?<!\w)'([^']+)'(?!\w)", r"\1", base).replace('"', "")   # quotes, not apostrophes
    base = WHAT_NOW.sub("", base).strip()

    if len(clean) <= most:
        if actions and not things:                          # all of them are things to do
            lead = f"{base} " if base else ""
            return f"{lead}Should I {join_or([a[0].lower() + a[1:] for a in actions])}?"
        return f"{base.rstrip('?:.')}? {first_upper(join_or(clean))}?"
    shown = things[:3] or clean[:3]
    rest = len(things or clean) - len(shown)
    where = base.rstrip(":").strip()
    if where.lower().startswith("in "):                     # "In P:\\Android:" -> "In Android there's …"
        listing = f"{where} there's {join_and(shown + ([f'{rest} more'] if rest else []))}."
    else:
        listing = f"{where} {join_and(shown + ([f'{rest} more'] if rest else []))}."
    return f"{listing} Which one? They're on screen too."


class VoiceIO:
    """Speaks and listens. `hear()` records one answer and returns its text ("" if nothing)."""

    def __init__(self, speak, hear, show=print, retries=1, show_list=None, show_question=None):
        self.redirect = None        # a new command given instead of an answer; the caller runs it next
        self.then = None            # "yes, and …": run after this command finishes
        self.speak = speak
        self.hear = hear
        self.show = show
        self.retries = retries
        self.show_list = show_list  # e.g. a Windows notification when there's no console
        self.show_question = show_question   # the app: clickable answers for a spoken question

    def _listen(self):
        text = (self.hear() or "").strip()
        self.show(f"   you said: {text or '(nothing)'}")
        return text

    def _new_command(self, answer, options=()):
        """True (and remembered) if the answer is really a new command."""
        m = COMMAND.match(answer or "")
        if not m:
            return False
        if options:
            clean = [_clean_option(o) for o in options]
            index = choice_in(answer, clean)
            verb = m.group(1).split()[0].lower()
            if index is not None:
                words = clean[index].lower().split()
                # an option that is a thing ("ui-console", "backend"): "open UI console" picks it.
                # an option that is an action with another verb ("Search another folder or drive"):
                # "open the P drive" only shares the word "drive", so it's a new command.
                if not words or words[0] not in ACTION_WORDS or verb in words:
                    return False
        if re.fullmatch(r"(?:open|run|show|start)\s+(?:it|this|that|here)\W*", m.group(1), re.I):
            return False                                  # "open it" answers the question
        self.redirect = m.group(1).strip()
        self.show(f"   → new command: {self.redirect}")
        return True

    def confirm(self, question):
        self.show(f"   {question}")
        if self.show_question:
            self.show_question("confirm", question, [])
        self.speak(spoken(question))
        for _ in range(self.retries + 1):
            answer = self._listen()
            if is_cancel(answer):
                raise Cancelled()
            if self._new_command(answer):
                return False
            verdict = yes_or_no(answer) if answer else None
            if verdict is not None:
                more = re.search(r"\b(?:and|then)\s+(?:also\s+)?((?:create|make|delete|remove|open|close|run|list|"
                                 r"go|start|show|set|stop|cancel|search|play)\b.*)$", answer, re.I)
                if verdict and more:            # "Yes, and create a new folder called Testing"
                    self.then = more.group(1).strip()
                return verdict
            self.speak("Sorry, I didn't catch that. Yes or no?" if not answer else "Sorry, was that a yes or a no?")
        return False

    def ask(self, question, commands_ok=False):
        """commands_ok: the answer IS a command (a routine step), so "open YouTube" isn't a redirect."""
        self.show(f"   {question}")
        self.speak(spoken(question))
        answer = self._listen()
        if is_cancel(answer):
            raise Cancelled()
        if commands_ok:
            return answer
        return "" if self._new_command(answer) else answer

    def choose(self, question, options):
        self.show(f"   {question}")
        for number, option in enumerate(options, 1):
            self.show(f"     {number}. {option}")
        clean = [_clean_option(o) for o in options]
        # match against what was shown AND what was said ("the one on the P drive")
        match_texts = [f"{c} {d}" for c, d in zip(clean, spoken_labels(options))]
        if self.show_question:
            self.show_question("choose", question, list(options))
        elif len(options) > 5 and self.show_list:
            self.show_list(question, [f"{n}. {o}" for n, o in enumerate(clean, 1)])
        self.speak(natural_choices(question, options))
        unclear = False
        for _ in range(self.retries + 1):
            answer = self._listen()
            if is_cancel(answer):
                raise Cancelled()
            if self._new_command(answer, options):
                return None
            index = choice_in(answer, match_texts) if answer else None
            if index is not None:
                self.show(f"   → {options[index]}")
                return index
            unclear = unclear or bool(answer)
            self.speak("Sorry, which one?" if not answer else "Sorry, which one? A name or a number is fine.")
        if unclear:          # "Leave it close." then silence: don't guess and open it anyway
            self.speak("I'll leave it for now.")
            raise Cancelled()
        return None

    def inform(self, message):
        self.show(f"   {message}")
        self.speak(spoken(message))


class Control:
    """How the tray talks to the loop: stop it, and hear what it's doing."""

    def __init__(self, on_state=None):
        import threading  # noqa: PLC0415
        self.stopping = threading.Event()
        self.on_state = on_state or (lambda state: None)

    def state(self, value):
        self.on_state(value)


def run(agent, tools, settings, speaker, mic, wake, stt, push_to_talk=False, beep=None, log=print,
        control=None, show_list=None):
    """The main loop. Returns why it ended: "goodbye", "sleep" or "stopped" (tray / Ctrl+C)."""
    from agent.voice.listen import record_utterance

    control = control or Control()
    name = persona.name(settings)

    def speak(text):
        if text:
            control.state("speaking")
            speaker.say(text)
        mic.clear()  # don't hear ourselves

    def hear():
        if beep:
            beep()
        mic.clear()
        audio = record_utterance(mic.frames(), start_timeout=7.0)
        return strip_wake_words(stt.transcribe(audio)) if audio is not None else ""

    io = VoiceIO(speak, hear, show=log, show_list=show_list)
    tools.use(io.confirm, io.ask, io.choose, io.inform)   # permission questions are spoken too

    from agent.voice.wake import phrase_for  # noqa: PLC0415
    wake_phrase = ((settings.get("voice") or {}).get("wake_phrase") or phrase_for(wake.name)) if wake else None
    log(f"{name} is listening. " + ("Press Enter, then speak." if push_to_talk else f"Say \"{wake_phrase}\", then speak.")
        + " Say \"go to sleep\" to pause, \"goodbye\" to stop.\n")
    speak(f"{name} here. I'm listening.")

    while not control.stopping.is_set():
        control.state("listening")
        if push_to_talk:
            input("   (press Enter to talk) ")
        else:
            mic.clear()
            wake.reset()
            for frame in mic.frames():
                if control.stopping.is_set():
                    return "stopped"
                if wake.heard(frame):
                    break
        text = hear()
        if not text:
            log("   (didn't catch anything)")
            continue
        log(f"you> {text}")
        if wants_goodbye(text):
            speak("Goodbye.")
            return "goodbye"
        if wants_sleep(text):
            speak("Going to sleep. Wake me from the tray icon.")
            return "sleep"
        control.state("thinking")
        start = time.time()
        try:
            reply = agent.handle(text)
        except Cancelled:
            speak("OK, I've stopped that.")
            continue
        for tool, args, result in reply.actions:
            log(f"   {'✓' if result.ok else '✗'} {tool}({', '.join(f'{k}={v!r}' for k, v in args.items())})")
        log(f"{persona.name(settings).lower()}> {reply.text}   ({reply.route}, {time.time() - start:.1f}s)")
        while io.redirect:                       # they gave a new command instead of an answer
            text, io.redirect = io.redirect, None
            log(f"you> {text}")
            reply = agent.handle(text)
            log(f"{persona.name(settings).lower()}> {reply.text}")
        speak(spoken(reply.text))
    return "stopped"
