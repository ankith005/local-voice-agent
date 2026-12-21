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

CANCEL = re.compile(r"^\W*(?:stop|cancel|never ?mind|forget it|leave it)\W*$", re.I)
GOODBYE = re.compile(r"^\W*(?:goodbye|good ?bye|bye|exit|quit)\b", re.I)
SLEEP = re.compile(r"^\W*(?:(?:go to |go back to )?sleep|stop listening|pause|take a break|mute yourself)\b", re.I)


def strip_wake_words(text, names=("jarvis", "shiro")):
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


class VoiceIO:
    """Speaks and listens. `hear()` records one answer and returns its text ("" if nothing)."""

    def __init__(self, speak, hear, show=print, retries=1, show_list=None):
        self.speak = speak
        self.hear = hear
        self.show = show
        self.retries = retries
        self.show_list = show_list  # e.g. a Windows notification when there's no console

    def _listen(self):
        text = (self.hear() or "").strip()
        self.show(f"   you said: {text or '(nothing)'}")
        return text

    def confirm(self, question):
        self.show(f"   {question}")
        self.speak(spoken(question))
        for _ in range(self.retries + 1):
            answer = self._listen()
            if not answer or CANCEL.match(answer):
                return False
            verdict = yes_or_no(answer)
            if verdict is not None:
                return verdict
            self.speak("Yes or no?")
        return False

    def ask(self, question):
        self.show(f"   {question}")
        self.speak(spoken(question))
        answer = self._listen()
        return "" if CANCEL.match(answer or "") else answer

    def choose(self, question, options):
        self.show(f"   {question}")
        for number, option in enumerate(options, 1):
            self.show(f"     {number}. {option}")
        clean = [re.sub(r"^[^\w]+", "", o).rstrip("\\") for o in options]   # drop emoji and trailing \
        if len(options) <= 5:
            read = ". ".join(f"{n}: {spoken(o)}" for n, o in enumerate(clean, 1))
            self.speak(f"{spoken(question)} {read}.")
        else:
            if self.show_list:
                self.show_list(question, [f"{n}. {o}" for n, o in enumerate(clean, 1)])
            self.speak(f"{spoken(question)} I've put {len(options)} options on screen. Say a number or a name.")
        for _ in range(self.retries + 1):
            answer = self._listen()
            if not answer or CANCEL.match(answer):
                return None
            index = choice_in(answer, clean)
            if index is not None:
                self.show(f"   → {options[index]}")
                return index
            self.speak("Which one? Say its number.")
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

    wake_phrase = wake.name.replace("_", " ") if wake else None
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
        if GOODBYE.match(text):
            speak("Goodbye.")
            return "goodbye"
        if SLEEP.match(text):
            speak("Going to sleep. Wake me from the tray icon.")
            return "sleep"
        control.state("thinking")
        start = time.time()
        reply = agent.handle(text)
        for tool, args, result in reply.actions:
            log(f"   {'✓' if result.ok else '✗'} {tool}({', '.join(f'{k}={v!r}' for k, v in args.items())})")
        log(f"{persona.name(settings).lower()}> {reply.text}   ({reply.route}, {time.time() - start:.1f}s)")
        speak(spoken(reply.text))
    return "stopped"
