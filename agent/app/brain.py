"""The app's brain: one worker thread that owns the agent, the microphone and the voice.

The window code (ui.py) never calls the agent directly. It talks to the brain with a
few methods (send_text, answer, sleep, wake, quit) and the brain tells it what happens
through events: emit("heard", text=..., source=...), emit("reply", text=...), and so on.
That keeps the window responsive (the agent runs on its own thread) and lets the brain
be tested without any window at all.

Events (name: fields)
    state:     value        starting, waiting, listening, thinking, speaking, asleep, error, text-only
    heard:     text, source what the user said ("voice") or typed ("chat")
    reply:     text         what Shiro says (full text; the voice may say less)
    action:    text         a line like "✓ open_app(name='brave')"
    question:  id, kind, text, options   kind: confirm | ask | choose; answer with answer(id, value)
    notice:    text         status for the user ("Voice is off: ...")
    quit:                   the app should close
"""
import queue
import threading
import time
import traceback

from agent import persona
from agent.voice.loop import GOODBYE, SLEEP, VoiceIO, spoken, strip_wake_words


class Brain:
    def __init__(self, settings, emit, load_agent=None, load_voice=None, log=print, retry_seconds=10):
        self.settings = settings
        self.emit = emit
        self.load_agent = load_agent or default_load_agent
        self.load_voice = load_voice or default_load_voice
        self.log = log
        self.retry_seconds = retry_seconds
        self.inbox = queue.Queue()          # typed messages from the chat window
        self.asleep = threading.Event()
        self.quitting = threading.Event()
        self.wakeup = threading.Event()      # nudges the worker out of a wait
        self.state = "starting"
        self._answers = {}
        self._next_id = 0
        self.thread = None

    # ------------------------------------------------------------ called by the window
    def start(self):
        self.thread = threading.Thread(target=self._run, name="brain", daemon=True)
        self.thread.start()

    def send_text(self, text):
        if text.strip():
            self.inbox.put(text.strip())
            self.wakeup.set()

    def answer(self, question_id, value):
        slot = self._answers.get(question_id)
        if slot:
            slot["value"] = value
            slot["done"].set()

    def sleep(self):
        self.asleep.set()
        self.wakeup.set()

    def wake(self):
        self.asleep.clear()
        self.wakeup.set()

    def quit(self):
        self.quitting.set()
        self.wakeup.set()
        for slot in list(self._answers.values()):   # unblock a question that waits for a click
            slot["done"].set()

    # ------------------------------------------------------------ helpers
    def _state(self, value):
        if value != self.state:
            self.state = value
            self.emit("state", value=value)

    def _ask_window(self, kind, text, options=None):
        """Show a question in the chat window and wait for the click or typed answer."""
        self._next_id += 1
        qid = self._next_id
        slot = {"done": threading.Event(), "value": None}
        self._answers[qid] = slot
        self.emit("question", id=qid, kind=kind, text=text, options=list(options or []))
        while not slot["done"].wait(0.2):
            if self.quitting.is_set():
                break
        self._answers.pop(qid, None)
        return slot["value"]

    def chat_io(self):
        """Question callbacks for typed commands: answered in the chat window."""
        return (lambda q: bool(self._ask_window("confirm", q)),
                lambda q: self._ask_window("ask", q) or "",
                lambda q, options: self._ask_window("choose", q, options),
                lambda message: self.emit("reply", text=message))

    # ------------------------------------------------------------ the worker
    def _run(self):
        try:
            self._work()
        except Exception:
            self.log(traceback.format_exc())
            self._state("error")
            self.emit("notice", text="Something went wrong. Right-click me → Show log.")

    def _work(self):
        self.agent, self.tools = self._wait_for_agent()
        if self.agent is None:
            return
        try:
            self.voice = self.load_voice(self.settings, self.log)
        except Exception as e:   # no microphone, voice files missing, ...: chat still works
            self.log(f"Voice is off: {e}")
            self.voice = None
            self.emit("notice", text=f"Voice is off ({e}). You can still type to me.")
        name = persona.name(self.settings)
        self.emit("reply", text=f"{name} here. " + ("Say \"Hey Jarvis\" or type to me." if self.voice
                                                     else "Type to me."))
        while not self.quitting.is_set():
            if self.voice and not self.asleep.is_set():
                self._listen_with_microphone()
            else:
                self._state("asleep" if self.voice else "text-only")
                self._wait_for_typing()

    def _loader_log(self, line):
        self.log(line)
        if line.startswith("⬇"):
            self.emit("notice", text=line[1:].strip())

    def _wait_for_agent(self):
        while not self.quitting.is_set():
            try:
                return self.load_agent(self.settings, self._loader_log)
            except ConnectionError as e:     # Ollama not running yet, e.g. right after sign-in
                self._state("waiting")
                self.log(f"Waiting for Ollama ({e}); trying again in {self.retry_seconds}s.")
                self._drain_inbox("I'm still waiting for Ollama to start. Give me a moment.")
                self.wakeup.wait(self.retry_seconds)
                self.wakeup.clear()
        return None, None

    def _drain_inbox(self, reply):
        while not self.inbox.empty():
            self.emit("heard", text=self.inbox.get_nowait(), source="chat")
            self.emit("reply", text=reply)

    def _wait_for_typing(self):
        self.wakeup.wait(0.5)
        self.wakeup.clear()
        while not self.inbox.empty() and not self.quitting.is_set():
            self.handle(self.inbox.get_nowait(), "chat")

    def _listen_with_microphone(self):
        """Listen for the wake word, and handle typed messages in between."""
        voice = self.voice
        with voice["microphone"]() as mic:      # closed while asleep: the mic is really off
            self.mic = mic
            self._state("listening")
            voice["wake"].reset()
            mic.clear()
            for frame in mic.frames():
                if self.quitting.is_set() or self.asleep.is_set():
                    return
                if not self.inbox.empty():
                    self.handle(self.inbox.get_nowait(), "chat")
                elif voice["wake"].heard(frame):
                    score = getattr(voice["wake"], "last_score", None)
                    self.log(f"wake word heard" + (f" (score {score:.2f})" if score is not None else ""))
                    text = self._hear()
                    if text:
                        self.misses = 0
                        self.handle(text, "voice")
                    elif self.inbox.empty():
                        self._missed()
                else:
                    continue
                if self.quitting.is_set() or self.asleep.is_set():
                    return
                self._state("listening")
                voice["wake"].reset()
                mic.clear()

    def _missed(self):
        """Woke up but heard nothing. Several in a row = it's waking up by itself."""
        self.misses = getattr(self, "misses", 0) + 1
        self.log(f"   heard nothing after the wake word ({self.misses} in a row)")
        if self.misses == 3:
            self.emit("notice", text="I keep waking up without hearing anything. If you didn't say \"Hey Jarvis\", "
                                     "it's background noise: raise wake_threshold in config.local.yaml "
                                     "(try 0.5), or run: python -m agent.voice check wake")

    def _frames_until_typed(self):
        """The microphone, but it stops as soon as you type, so typing never waits on listening."""
        for frame in self.mic.frames():
            if not self.inbox.empty() or self.quitting.is_set() or self.asleep.is_set():
                return
            yield frame

    def _hear(self):
        from agent.voice.listen import record_utterance  # noqa: PLC0415
        if self.voice.get("beep"):
            self.voice["beep"]()
        self.mic.clear()
        audio = record_utterance(self._frames_until_typed(), start_timeout=7.0)
        return strip_wake_words(self.voice["stt"].transcribe(audio)) if audio is not None else ""

    def _speak(self, text):
        """Show it in full, say a shortened version."""
        if not text:
            return
        self.emit("reply", text=text)
        if self.voice:
            self._state("speaking")
            self.voice["speaker"].say(spoken(text))
            self.mic.clear()   # don't hear ourselves

    # ------------------------------------------------------------ one command
    def handle(self, text, source):
        self.emit("heard", text=text, source=source)
        self.log(f"you ({source})> {text}")
        if GOODBYE.match(text):
            self._say("Goodbye.", source)
            self.quitting.set()
            self.emit("quit")
            return
        if SLEEP.match(text):
            self._say("Going to sleep, microphone off. Click me and choose Wake.", source)
            self.asleep.set()
            return
        if source == "voice":
            io = VoiceIO(lambda t: self._speak(t), self._hear_answer, show=self.log,
                         show_list=lambda q, items: self.emit("reply", text=q + "\n" + "\n".join(items)))
            self.tools.use(io.confirm, io.ask, io.choose, io.inform)
        else:
            self.tools.use(*self.chat_io())
        self._state("thinking")
        start = time.time()
        reply = self.agent.handle(text)
        for tool, args, result in reply.actions:
            line = f"{'✓' if result.ok else '✗'} {tool}({', '.join(f'{k}={v!r}' for k, v in args.items())})"
            self.emit("action", text=line)
            self.log(f"   {line}")
        self.log(f"{persona.name(self.settings).lower()}> {reply.text}   ({reply.route}, {time.time() - start:.1f}s)")
        self._say(reply.text, source)

    def _say(self, text, source):
        if source == "voice":
            self._speak(text)
        elif text:
            self.emit("reply", text=text)

    def _hear_answer(self):
        text = self._hear()
        if text:
            self.emit("heard", text=text, source="voice")
        return text


# ---------------------------------------------------------------- real parts

def default_load_agent(settings, log):
    """(agent, tools). Raises ConnectionError while Ollama isn't reachable."""
    import ollama  # noqa: PLC0415

    from agent.actions import System, Tools  # noqa: PLC0415
    from agent.core import Agent  # noqa: PLC0415
    from agent.settings import ROOT  # noqa: PLC0415

    client = ollama.Client()
    try:
        installed = model_names(client.list())
    except Exception as e:                 # Ollama isn't running (yet)
        raise ConnectionError(str(e)) from e
    model = settings["model"]
    if model not in installed and f"{model}:latest" not in installed:
        log(f"⬇ Downloading the AI model {model} (a few GB, once). I'll be ready when it's done.")
        client.pull(model)
    tools = Tools(settings, system=System(), root=ROOT)
    agent = Agent(settings, tools, client)
    log(f"Loading {model}…")
    try:
        agent.warm_up()
    except Exception as e:
        raise ConnectionError(str(e)) from e
    return agent, tools


def model_names(listing):
    """Model names from ollama's list(), old (dicts) or new (objects) style."""
    models = listing.get("models", []) if isinstance(listing, dict) else getattr(listing, "models", [])
    names = set()
    for m in models:
        name = m.get("model") or m.get("name") if isinstance(m, dict) else getattr(m, "model", None)
        if name:
            names.add(name)
    return names


def default_load_voice(settings, log):
    from agent.voice.__main__ import known_names, voice_settings  # noqa: PLC0415
    from agent.voice.audio import Microphone, beep  # noqa: PLC0415
    from agent.voice.stt import Transcriber  # noqa: PLC0415
    from agent.voice.tts import Speaker, voice_files  # noqa: PLC0415
    from agent.voice.wake import WakeWord  # noqa: PLC0415

    v = voice_settings(settings)
    model = voice_files(v["voice"], v["voices_folder"])[0]
    if not model.exists():
        raise FileNotFoundError("voice files missing; run: python -m agent.voice download")
    log("Loading voice…")
    return {
        "speaker": Speaker(model, v["effect"]),
        "stt": Transcriber(v["stt_model"], hints=known_names(settings)),
        "wake": WakeWord(v["wake_word"], v["wake_threshold"], v["wake_vad"]),
        "microphone": lambda: Microphone(v["input_device"]),
        "beep": beep,
    }
