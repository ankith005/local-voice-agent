"""The app's brain: one worker thread that owns the agent, the microphone and the voice.

The window code (ui.py) never calls the agent directly. It talks to the brain with a
few methods (send_text, answer, sleep, wake, quit) and the brain tells it what happens
through events: emit("heard", text=..., source=...), emit("reply", text=...), and so on.
That keeps the window responsive (the agent runs on its own thread) and lets the brain
be tested without any window at all.

Events (name: fields)
    state:     value        starting, waiting, listening, thinking, speaking, asleep, error, text-only
    heard:     text, source what the user said ("voice") or typed ("chat")
    reply:     text         what Jarvis says (full text; the voice may say less)
    action:    text         a line like "✓ open_app(name='brave')"
    question:  id, kind, text, options   kind: confirm | ask | choose; answer with answer(id, value)
    notice:    text         status for the user ("Voice is off: ...")
    quit:                   the app should close
"""
import queue
import re
import threading
import time
import traceback
from collections import deque

from agent import persona
from agent.understand import Cancelled, choice_in, is_cancel, yes_or_no
from agent.voice.loop import COMMAND, VoiceIO, spoken, strip_wake_words, wants_goodbye, wants_sleep

CANCEL_ANSWER = "__cancel__"   # the Cancel button on a question card
# answers to "Anything else?" that end the conversation
FOLLOW_UP_DONE = re.compile(r"^\W*(?:(?:no+|nope|nah|okay|ok)\W+)?(?:no+|nope|nah|nothing(?: else)?|that'?s (?:it|all)|that will be all|i'?m (?:done|good)|"
                            r"all good|done|no,? thanks?(?: you)?|thanks?(?: you)?(?: so much)?|that'?s enough|"
                            r"yes,? that'?s (?:it|all)|we'?re done|not now)(?:\W+(?:jarvis|thanks|thank you))?\W*$",
                            re.I)


# what to say before listening again after something was done: the first time, then later times
FOLLOW_UP_FIRST = "Anything else?"
FOLLOW_UP_LATER = ("What next?", "Anything more?", "Anything else?")


def follow_up_prompt(last_reply, did_something, round_):
    """What to say before listening again, or None to listen without a word.

    His reply asked something ("How about you?"): it waits for the answer, so no "Anything
    else?" on top of it. A plain answer or a chat: just listen (the ring and "Listening..."
    show it). Only after doing something: "Anything else?", then varied, so it isn't the same
    words every time."""
    if (last_reply or "").rstrip().endswith("?") or not did_something:
        return None
    return FOLLOW_UP_FIRST if round_ == 0 else FOLLOW_UP_LATER[(round_ - 1) % len(FOLLOW_UP_LATER)]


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
        self.last_cancelled = False
        self.last_reply, self.last_did_something = "", False   # for the follow-up after a spoken command
        self.near_try = self.near_frame = -100.0          # wake word near-misses (see _woke)
        self._dead_since, self._mic_warned = None, False  # microphone sending nothing (see _mic_health)
        self.mic_retry_seconds = 5.0                      # a microphone that won't open is tried again this often
        self._mic_change_at, self._new_mic = None, ""     # a microphone plugged in or removed (see mic_changed)
        self._inputs, self._inputs_now = None, []         # microphones Windows lists: before / after a change
        self._mic_device, self._mic_plan = None, None     # None = Windows' default; or a microphone's name
        self.mic_test = threading.Event()    # "Test microphone" from the menu
        self._answers = {}
        self._next_id = 0
        self.thread = None

    # ------------------------------------------------------------ called by the window
    def start(self):
        self.thread = threading.Thread(target=self._run, name="brain", daemon=True)
        self.thread.start()

    def mic_changed(self, name="", inputs=None, initial=False):
        """(Qt thread) A microphone was plugged in or removed. `name`: Windows' default one now;
        `inputs`: every microphone Windows lists. `initial`: just the list at start, no change.
        The change is handled once things settle (Bluetooth connects in a few steps)."""
        if inputs is not None:
            self._inputs_now = [str(n) for n in inputs]
            if initial or self._inputs is None:
                self._inputs = set(self._inputs_now)
        if initial:
            return
        self._new_mic = name or ""
        self._mic_change_at = time.monotonic()

    def _plan_mic_change(self):
        """What to do about a settled microphone change. A new one (a headset): ask, and jump to it
        if they say yes. One removed: back to Windows' default. Otherwise: follow the default."""
        self._mic_change_at = None
        before = self._inputs or set()
        added = [n for n in self._inputs_now if n not in before]
        removed = [n for n in before if n not in set(self._inputs_now)]
        if self._inputs_now:
            self._inputs = set(self._inputs_now)
        if added:
            name = added[0]
            if self._ask_mic_jump(name):
                return {"kind": "jump", "name": name, "device": name}     # by name: it may not be the default
            self.log(f"   staying on {self.voice.get('mic_name', 'this microphone')}")
            return {"kind": "stay", "name": self.voice.get("mic_name", ""), "device": self.voice.get("mic_name")}
        if removed and (self._mic_device is None or any(self._mic_device.lower() in r.lower() or
                                                        r.lower() in self._mic_device.lower() for r in removed)):
            return {"kind": "back", "name": self._new_mic, "device": None}
        return {"kind": "follow", "name": self._new_mic, "device": self._mic_device}

    def _apply_hints(self):
        """Your app, game and folder names help speech recognition spell them; so does your English
        (standard or Indian, agent/voice/accent.py)."""
        if not (self.voice and self.voice.get("stt") is not None):
            return
        try:
            from agent.voice import accent  # noqa: PLC0415
            from agent.voice.__main__ import known_names  # noqa: PLC0415
            from agent.voice.stt import hint_text  # noqa: PLC0415
            choice = accent.resolve(self.settings)
            names = known_names(self.settings)
            try:
                names += self.tools.folder_names()
            except Exception as e:
                self.log(f"   (folder hints skipped: {e})")
            if hasattr(self.voice["stt"], "set_hints"):
                self.voice["stt"].set_hints(names, accent=choice)
            else:
                self.voice["stt"].prompt = hint_text(names, limit=80, accent=choice)
            self.log(f"   speech recognition: {accent.spoken(choice)} ({accent.setting(self.settings)})")
        except Exception as e:
            self.log(f"   (hints skipped: {e})")

    def _known_inputs(self):
        """The sound library's microphones as it last listed them (to see which one is new)."""
        try:
            from agent.voice import audio  # noqa: PLC0415
            return audio.input_names()
        except Exception:
            return None

    def _ask_mic_jump(self, name):
        """ "I see your headset just connected. Shall I move over to it?" Said and shown; a spoken or
        typed yes or no."""
        io = VoiceIO(self._speak, self._hear_answer, show=self.log,
                     show_question=lambda kind, q, options: self.emit(
                         "question", id=None, kind=kind, text=q, options=options, voice=True))
        try:
            from agent.voice.devices import spoken_name  # noqa: PLC0415
            return bool(io.confirm(f"I see your {spoken_name(name)} just connected. Shall I move over to it?"))
        except Cancelled:
            return False

    def _switch_mic_now(self):
        """True once a microphone change has settled (1.5 s): listening then closes and reopens."""
        return self._mic_change_at is not None and time.monotonic() - self._mic_change_at > 1.5

    def send_text(self, text):
        if text.strip():
            self.inbox.put(text.strip())
            self.wakeup.set()

    # -- the routine window (Qt thread): reading and saving are quick; running goes through the inbox
    def routines(self):
        tools = getattr(self, "tools", None)
        return dict((tools.settings if tools else self.settings).get("routines") or {})

    def describe_step(self, text):
        from agent import routines  # noqa: PLC0415
        tools = getattr(self, "tools", None)
        try:
            return routines.describe(text, tools.settings if tools else self.settings)
        except Exception:                   # a half-typed step must never break the window
            return "I'll work this out when it runs.", None

    def step_kind(self, text):
        from agent import routines  # noqa: PLC0415
        tools = getattr(self, "tools", None)
        try:
            return routines.kind(text, tools.settings if tools else self.settings)
        except Exception:
            return "unknown"

    def save_routine(self, name, steps, old_name=None):
        tools = getattr(self, "tools", None)
        if tools is None:
            return None, "Still starting up. Try again in a moment."
        label, result = tools.save_routine(name, steps, old_name=old_name)
        if label:
            self.log(f"   routine saved: {label} ({len(result)} steps)")
        return label, result

    def delete_routine(self, name):
        tools = getattr(self, "tools", None)
        if tools is not None and name in self.routines():
            tools._forget_routine(name)
            self.log(f"   routine deleted: {name}")

    def run_routine(self, name):
        self.send_text(f"start the {name} routine")

    def answer(self, question_id, value):
        slot = self._answers.get(question_id)
        if slot:
            slot["value"] = value
            slot["done"].set()

    def test_microphone(self):
        self.mic_test.set()
        self.wakeup.set()

    def sleep(self):
        self.log("(asleep: microphone off, from the menu)")
        self.asleep.set()
        self.wakeup.set()

    def wake(self):
        self.log("(awake, from the menu)")
        self.asleep.clear()
        self.wakeup.set()

    def quit(self):
        self.quitting.set()
        self.wakeup.set()
        for slot in list(self._answers.values()):   # unblock a question that waits for a click
            slot["done"].set()

    # ------------------------------------------------------------ helpers
    def wake_phrase(self):
        from agent.voice.wake import phrase_for  # noqa: PLC0415
        v = self.settings.get("voice") or {}
        return v.get("wake_phrase") or phrase_for(v.get("wake_word", "hey_jarvis"))

    def _state(self, value):
        if value != self.state:
            self.state = value
            self.emit("state", value=value)

    def _ask_window(self, kind, text, options=None, timeout=None):
        """Show a question in the chat window and wait for the click or typed answer."""
        self._next_id += 1
        qid = self._next_id
        slot = {"done": threading.Event(), "value": None}
        self._answers[qid] = slot
        self.emit("question", id=qid, kind=kind, text=text, options=list(options or []))
        waited = 0.0
        while not slot["done"].wait(0.2):
            waited += 0.2
            if self.quitting.is_set() or (timeout and waited >= timeout):
                self.emit("answered", id=qid)
                break
            if not self.inbox.empty():            # typed instead of clicked: that's the answer
                typed = self.inbox.get_nowait()
                slot["value"] = (yes_or_no(typed) if kind == "confirm" else
                                 choice_in(typed, options) if kind == "choose" else typed)
                if is_cancel(typed):
                    slot["value"] = CANCEL_ANSWER
                self.emit("answered", id=qid)
                break
        self._answers.pop(qid, None)
        if slot["value"] == CANCEL_ANSWER or (kind == "ask" and is_cancel(slot["value"])):
            raise Cancelled()
        return slot["value"]

    def _confirm_on_screen(self, question):
        """A risky action asked for by voice: a spoken "yes" isn't enough (anyone in the room, or a
        video, can say it). A click on screen, or your PIN if you chose that (security.py)."""
        from agent import security  # noqa: PLC0415
        mode = str((self.settings.get("security") or {}).get("confirm_risky", "screen")).lower()
        if mode == "pin" and security.has_pin():
            self._speak(f"{question} To confirm, say your PIN.")
            self.log(f"   {question} (needs your PIN)")
            for attempt in range(3):
                said = self._hear_answer() or ""
                if is_cancel(said) or yes_or_no(said) is False:
                    return False
                if security.check_pin(said):
                    self.log("   PIN accepted")
                    return True
                if attempt < 2:
                    self._speak("That's not it. Try again, or say cancel.")
            self.log("   PIN wrong three times: not done")
            return False
        self._speak("That one needs a click on screen to confirm.")
        self.log(f"   {question} (needs a click on screen)")
        return bool(self._ask_window("confirm", question, timeout=90))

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
        if hasattr(self.tools, "policy"):        # the guardrails: anything ignored in config, and the audit log
            from agent import guardrails  # noqa: PLC0415
            for note in self.tools.policy.notes:
                self.log(f"   {note}")
            if self.tools.policy.locked:
                self.emit("notice", text="My safety rules were edited, so I won't do anything on this PC "
                                         "until they're put back. Run Install Jarvis.cmd to fix it.")
            ok, message = guardrails.verify(self.tools.audit.path)
            self.log(("   " if ok else "⚠ ") + "Audit log: " + message)
            from agent import security  # noqa: PLC0415
            exposed = security.ollama_exposed(self.settings)   # can other devices use the AI model?
            if exposed:
                self.log("⚠ " + exposed)
                self.emit("notice", text="Security: " + exposed)
        if hasattr(self.tools, "on_routine"):    # the routine window follows along as routines run
            self.tools.on_routine = lambda event, **data: self.emit("routine", event=event, **data)
        try:
            self.voice = self.load_voice(self.settings, self.log)
        except Exception as e:   # no microphone, voice files missing, ...: chat still works
            self.log(f"Voice is off: {e}")
            self.voice = None
            self.emit("notice", text=f"Voice is off ({e}). You can still type to me.")
        self._apply_hints()
        if hasattr(self.tools, "on_accent"):     # "I speak Indian English": used from the next thing you say
            self.tools.on_accent = lambda choice: self._apply_hints()
        if self.voice:
            self._warm_up_voice()
        name = persona.name(self.settings)
        self.emit("reply", text=f"{name} here. " + (f"Say \"{self.wake_phrase()}\" or type to me." if self.voice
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

    def _warm_up_voice(self):
        """Run the wake word, speech recognition and voice once, on silence, before saying
        "ready": each part's first run is slow, and the wake word needs a second or two of
        audio before it can hear anything. (24 Dec: right after start, "Hey Jarvis" was missed
        several times; once he'd woken up once, it was quick.)"""
        start = time.monotonic()
        for part in ("wake", "stt", "speaker"):
            warm = getattr(self.voice.get(part), "warm_up", None)
            if warm:
                try:
                    warm()
                except Exception as e:          # never stops him from starting
                    self.log(f"   (warming up {part} skipped: {e})")
        self.log(f"Voice warmed up in {time.monotonic() - start:.1f} s")

    def _keep_up(self, mic, wake):
        """If checking for the wake word falls behind the microphone (a busy PC right after
        sign-in), it would be listening to audio from seconds ago, and a new "Hey Jarvis"
        wouldn't be heard until it caught up. Skip ahead to now instead."""
        backlog = getattr(mic, "backlog", None)
        if not backlog or backlog() <= 12:              # under a second behind: fine
            return
        dropped = mic.skip_to_latest(keep=4)   # no wake.reset(): it would be deaf while it refills
        now = time.monotonic()
        if now - getattr(self, "_behind_logged", -100.0) > 10:
            self._behind_logged = now
            self.log(f"   (listening fell {dropped * 0.08:.1f} s behind; skipped ahead to now)")

    def _listen_with_microphone(self):
        """Listen for the wake word, and handle typed messages in between."""
        voice = self.voice
        if self._switch_mic_now():              # changed while asleep or before listening: decide now
            self._mic_plan = self._plan_mic_change() if self.voice.get("mic_name") is not None else \
                {"kind": "follow", "name": self._new_mic, "device": None}
        plan, self._mic_plan = self._mic_plan, None
        device = self._mic_device
        if plan:                                # see the new microphone: the sound library lists devices once
            try:
                from agent.voice import audio  # noqa: PLC0415
                before = self._known_inputs()
                audio.refresh_devices()
                if plan["kind"] == "jump":
                    audio.whoosh()              # the jump, heard in the headset
                device = plan["device"]
                if isinstance(device, str):     # a microphone by name: its number in the new list
                    device = audio.find_input(device)
                    if device is None and plan["kind"] == "jump":    # not by name: whatever appeared just now
                        device = audio.newest_input(before)
                        if device is not None:
                            self.log(f"   {plan['device']} not found by name; using the microphone that just appeared")
                    if device is None:
                        self.log(f"⚠ Couldn't find {plan['device']} in the sound library's list; using the default. "
                                 "It lists: " + " | ".join(audio.input_names()))
            except Exception as e:
                self.log(f"   (couldn't refresh the microphone list: {e})")
                device = None
            self._mic_device = plan["device"] if device is not None else None
        try:                                    # closed while asleep: the mic is really off
            opened = voice["microphone"](device) if device is not None else voice["microphone"]()
            mic = opened.__enter__()
        except Exception as e:                  # 24 Dec: mic access off when he started: it didn't open
            self._no_microphone(e)
            return
        try:
            self.mic = mic
            if plan:                            # which device really opened, for the log
                try:
                    from agent.voice.audio import device_name  # noqa: PLC0415
                    self.log(f"   listening on: {device_name(device)}")
                except Exception as e:          # only for the log: never stops listening
                    self.log(f"   (couldn't name the microphone: {e})")
            if plan and plan["kind"] != "stay":
                name = plan["name"] or "the default microphone"
                self.voice["mic_name"] = name
                self.log(f"Microphone: {name} ({plan['kind']})")
                if plan["kind"] == "jump":      # his first words, in the headset
                    self._speak("I'm on your headset now. I'm with you, talk to me.")
                    from agent.voice.devices import is_bluetooth  # noqa: PLC0415
                    if is_bluetooth(name):
                        self.emit("notice", text="You're on a Bluetooth headset mic. It's not as clear as your "
                                                 "laptop's, so I may mishear you sometimes, more so as you move away "
                                                 "or the signal gets weak. Stay close if I miss words.")
                elif plan["kind"] == "back":
                    self.emit("notice", text=f"Your headset's gone, so I'm listening on {name} again.")
                else:
                    self.emit("notice", text=f"Now listening on {name}.")
            self._state("listening")
            voice["wake"].reset()
            mic.clear()
            from agent.voice.audio import level  # noqa: PLC0415
            self.background = deque(maxlen=30)      # the last ~2.4 s while waiting: the room's level
            self._dead_since = None
            for frame in self._mic_frames(mic):
                if self.quitting.is_set() or self.asleep.is_set():
                    return
                if self._switch_mic_now():
                    self._mic_plan = self._plan_mic_change()     # may ask: "Shall I move over to it?"
                    return                              # closed below, then opened again
                self._mic_health(mic, frame)
                if frame is not None:
                    self.background.append(level(frame))
                    self._keep_up(mic, voice["wake"])
                if self.mic_test.is_set():
                    self._run_mic_test(mic)
                elif not self.inbox.empty():
                    self.handle(self.inbox.get_nowait(), "chat")
                elif frame is not None and self._woke(voice["wake"], frame) and not self._deaf_for_fullscreen():
                    text = self._hear()
                    if not text and self.said_only_wake_words and self.inbox.empty():
                        self._speak("Yes?")          # "Hey Jarvis" twice: they're waiting for me
                        text = self._hear()
                    if text:
                        self.misses = 0
                        self.handle(text, "voice")
                        self._follow_up()
                    elif self.inbox.empty():
                        self._missed()
                else:
                    continue
                if self.quitting.is_set() or self.asleep.is_set():
                    return
                self._state("listening")
                voice["wake"].reset()
                mic.clear()
        finally:
            opened.__exit__(None, None, None)

    def _no_microphone(self, error):
        """The microphone wouldn't open: say so once, keep answering typed messages, try again in 5 s."""
        if not getattr(self, "_mic_warned", False):
            self._mic_warned = True
            self.log(f"⚠ The microphone didn't open ({error})")
            self.emit("notice", text="I can't hear anything from the microphone. It may be turned off: open "
                                     "Windows Settings, Privacy & security, Microphone, and turn on microphone "
                                     "access and \"Let desktop apps access your microphone\". Or it's muted or "
                                     "unplugged. You can still type to me.")
        self._state("text-only")
        until = time.monotonic() + self.mic_retry_seconds    # answer typing meanwhile, then try again
        while time.monotonic() < until and not self.quitting.is_set() and not self.asleep.is_set():
            self.wakeup.wait(0.1)
            self.wakeup.clear()
            while not self.inbox.empty() and not self.quitting.is_set():
                self.handle(self.inbox.get_nowait(), "chat")

    @staticmethod
    def _mic_frames(mic):
        """The microphone's frames, with None every quarter second when nothing comes, so typed
        messages are handled even when the microphone sends nothing (24 Dec: mic access turned off
        in Windows, and the chat stopped answering too)."""
        try:
            return mic.frames(timeout=0.25)
        except TypeError:                   # a simple microphone (tests)
            return mic.frames()

    def _mic_health(self, mic, frame, now=None):
        """Nothing at all from the microphone for 3 s (or pure digital silence, which is what Windows
        sends when microphone access is off): say so once, and say when it's back."""
        from agent.voice.audio import Microphone  # noqa: PLC0415
        now = time.monotonic() if now is None else now
        dead = frame is None or (isinstance(mic, Microphone) and not frame.any())
        if dead:
            if self._dead_since is None:
                self._dead_since = now
            elif now - self._dead_since > 3 and not self._mic_warned:
                self._mic_warned = True
                self.log("⚠ No sound from the microphone (turned off, muted or blocked)")
                self.emit("notice", text="I can't hear anything from the microphone. It may be turned off: open "
                                         "Windows Settings, Privacy & security, Microphone, and turn on microphone "
                                         "access and \"Let desktop apps access your microphone\". Or it's muted. "
                                         "You can still type to me.")
        else:
            self._dead_since = None
            if self._mic_warned:
                self._mic_warned = False
                self.log("   The microphone works again")
                self.emit("notice", text=f"I can hear the microphone again. Say \"{self.wake_phrase()}\".")

    def _deaf_for_fullscreen(self):
        """voice: listen_when_fullscreen: false: a video or game in full screen can't wake Jarvis
        (someone saying "Hey Jarvis" in a film, a stream, a game)."""
        if (self.settings.get("voice") or {}).get("listen_when_fullscreen", True):
            return False
        now = time.time()
        if now - getattr(self, "_fullscreen_checked", 0) > 2:
            from agent.app.desktop import fullscreen_app_running  # noqa: PLC0415
            self._fullscreen_checked, self._fullscreen = now, bool(fullscreen_app_running())
        if self._fullscreen:
            self.log("   (wake word ignored: something is full screen)")
        return self._fullscreen

    def _run_mic_test(self, mic, seconds=5.0):
        """Five seconds of loudness readings, shown in the chat."""
        from agent.voice.audio import FRAME_SECONDS, level  # noqa: PLC0415
        self.mic_test.clear()
        name = self.voice.get("mic_name", "the default microphone")
        self.emit("notice", text=f"Testing {name}. Talk normally for {seconds:.0f} seconds…")
        mic.clear()
        levels, start = [], time.monotonic()
        for frame in self._mic_frames(mic):
            if frame is None:                       # nothing from the microphone at all
                if time.monotonic() - start >= seconds:
                    break
                continue
            levels.append(level(frame))
            if len(levels) % 12 == 0:   # about once a second
                self.emit("notice", text="level " + "█" * min(30, int(max(levels[-12:]) / 150)) +
                          f"  {max(levels[-12:]):.0f}")
            if len(levels) * FRAME_SECONDS >= seconds:
                break
        loud, quiet = (max(levels), min(levels)) if levels else (0, 0)
        self.log(f"mic test on {name}: quietest {quiet:.0f}, loudest {loud:.0f}")
        if loud < 50:
            verdict = ("I hear nothing at all: the microphone is muted, blocked, or not the right one. Check "
                       "Windows Settings → Privacy & security → Microphone → \"Let desktop apps access your "
                       "microphone\", and Settings → System → Sound → Input.")
        elif loud < 600:
            verdict = "I hear you, but quietly. Move closer, or turn the input volume up (Settings → System → Sound)."
        else:
            verdict = "The microphone works. ✓"
        self.emit("notice", text=f"Quietest {quiet:.0f}, loudest {loud:.0f}. {verdict}")

    def _woke(self, wake, frame, now=None):
        """Did the wake word just end? Also: two near-misses within a few seconds count, since
        people say it again, a bit louder, when the first try isn't heard (music, a quiet voice)."""
        if not hasattr(wake, "score"):                     # a simple detector (tests)
            return wake.heard(frame)
        score = wake.score(frame)
        if getattr(wake, "last_note", ""):
            self.log("   " + wake.last_note)
        threshold = getattr(wake, "threshold", 0.4)
        now = time.monotonic() if now is None else now
        if score >= threshold:
            self.log(f"wake word heard (score {score:.2f})")
            self.near_try = -100.0
            return True
        if score >= max(0.2, 0.6 * threshold):            # almost
            new_try = now - self.near_frame > 0.8
            self.near_frame = now
            if new_try:
                if now - self.near_try < 10:               # people pause before saying it again
                    self.log(f"wake word heard on the second try (score {score:.2f})")
                    self.near_try = -100.0
                    return True
                self.near_try = now
                self.log(f"   almost heard the wake word (score {score:.2f}, needs {threshold:.2f})")
        return False

    def _missed(self):
        """Woke up but heard nothing. Several in a row = it's waking up by itself."""
        self.misses = getattr(self, "misses", 0) + 1
        self.log(f"   heard nothing after the wake word ({self.misses} in a row)")
        if self.misses == 3:
            phrase = self.wake_phrase()
            wake = (self.voice or {}).get("wake")
            now = float(getattr(wake, "threshold", 0.4))
            self.emit("notice", text=f"I woke up 3 times but heard nothing after \"{phrase}\". If you said it, "
                                     f"say what you want right after it, like \"{phrase}, what's the time?\". "
                                     f"If you didn't, something nearby sounds like it: raise wake_threshold in "
                                     f"config.local.yaml (it's {now:.2f} now; try {min(0.9, now + 0.1):.2f}).")

    def _frames_until_typed(self, skip=3):
        """The microphone, but it stops as soon as you type, so typing never waits on listening.
        The first `skip` frames (~0.25 s) are dropped: they can hold the beep's echo.
        It also notes how loud the recording was, for the log."""
        from agent.voice.audio import level  # noqa: PLC0415
        self.heard_levels = []
        for frame in self._mic_frames(self.mic):
            if not self.inbox.empty() or self.quitting.is_set() or self.asleep.is_set():
                return
            if frame is None:
                continue
            if skip:
                skip -= 1
                continue
            self.heard_levels.append(level(frame))
            yield frame

    def _room_level(self):
        """The background level from just before the wake word (a low percentile, so the
        wake word itself doesn't count)."""
        levels = sorted(getattr(self, "background", None) or [])
        return levels[len(levels) // 4] if len(levels) >= 5 else None

    def _follow_up(self):
        """After a spoken command: "Anything else?" and listen again, no wake word needed.
        A new command is done and asked again; "no", "that's it", "thanks" or silence ends it."""
        v = self.settings.get("voice") or {}
        if not v.get("follow_up", True):
            return
        seconds = float(v.get("follow_up_seconds", 6))
        prompted = 0
        for _ in range(20):                         # a long conversation still ends somewhere
            if self.quitting.is_set() or self.asleep.is_set() or not self.inbox.empty() or self.last_cancelled:
                return
            asked_me = (self.last_reply or "").rstrip().endswith("?")
            prompt = follow_up_prompt(self.last_reply, self.last_did_something, prompted)
            if prompt:
                self._speak(prompt, quiet=True)
                prompted += 1
            text = self._hear(start_timeout=seconds)
            if not text:
                self.log("   (follow-up: nothing more)")
                return
            if asked_me:                            # "How about you?" "I'm good": an answer, not "I'm done"
                self.handle(text, "voice")
                continue
            if FOLLOW_UP_DONE.match(text) or (len(text.split()) == 1 and not COMMAND.match(text)):
                self.emit("heard", text=text, source="voice")
                self._speak("Okay.", quiet=True)
                return
            if yes_or_no(text) is True and len(text.split()) <= 3:     # "yes" / "yes please"
                self._speak("Go ahead.", quiet=True)
                text = self._hear(start_timeout=seconds)
                if not text:
                    return
            self.handle(text, "voice")

    def _hear(self, start_timeout=7.0):
        from agent.voice.listen import record_utterance  # noqa: PLC0415
        self.said_only_wake_words = False
        if self.voice.get("beep"):
            self.voice["beep"]()
        self.mic.clear()
        self._state("hearing")                      # orange ring + "Listening…": talk now
        room = self._room_level()
        audio = record_utterance(self._frames_until_typed(), start_timeout=start_timeout, noise_floor=room)
        levels = getattr(self, "heard_levels", None) or [0.0]
        summary = (f"{len(levels) * 0.08:.1f}s, room {room or 0:.0f}, quietest {min(levels):.0f}, "
                   f"loudest {max(levels):.0f}")
        if audio is None:
            self.log(f"   recording: no speech found ({summary})")
            return ""
        self._state("thinking")
        text = self.voice["stt"].transcribe(audio)
        raw = getattr(self.voice["stt"], "last_raw", text)
        self.log(f"   recording: {len(audio) / 16000:.1f}s of speech ({summary}); words: {raw!r}")
        command = strip_wake_words(text)
        self.said_only_wake_words = bool(text) and not command
        return command

    def _speak(self, text, quiet=False):
        """Show it in full, say a shortened version. `quiet`: a small note in the chat, not a
        message ("Anything else?" shouldn't fill the chat)."""
        if not text:
            return
        self.emit("notice" if quiet else "reply", text=text)
        if self.voice:
            self._state("speaking")
            self.voice["speaker"].say(spoken(text))
            self.mic.clear()   # don't hear ourselves

    # ------------------------------------------------------------ one command
    def handle(self, text, source):
        self.emit("heard", text=text, source=source)
        self.log(f"you ({source})> {text}")
        self.last_cancelled = False
        self.last_reply, self.last_did_something = "", False
        if wants_goodbye(text):
            self._say("Goodbye.", source)
            self.quitting.set()
            self.emit("quit")
            return
        if wants_sleep(text):
            if re.search(r"\btimers?\b", text, re.I) and hasattr(self.tools, "tool_cancel_timer"):
                self.log("   " + self.tools.tool_cancel_timer().text)       # "stop the timer and go to sleep"
            self._say("Going to sleep, microphone off. Click me and choose Wake.", source)
            self.log("(asleep: microphone off)")
            self.asleep.set()
            return
        io = None
        if source == "voice":
            io = VoiceIO(self._speak, self._hear_answer, show=self.log,
                         show_question=lambda kind, q, options: self.emit(
                             "question", id=None, kind=kind, text=q, options=options, voice=True))
            try:                                  # risky actions: a click (or PIN), not a spoken yes
                self.tools.use(io.confirm, io.ask, io.choose, io.inform, confirm_on_screen=self._confirm_on_screen)
            except TypeError:                     # tools without that option
                self.tools.use(io.confirm, io.ask, io.choose, io.inform)
        else:
            self.tools.use(*self.chat_io())          # typed: every question is already on screen
        self._state("thinking")
        start = time.time()
        try:
            reply = self.agent.handle(text)
        except Cancelled:                      # safety net: "leave it" never crashes anything
            reply = type("Reply", (), {"text": "OK, I've stopped that.", "actions": [], "route": "fast"})()
        except Exception as e:                 # one command going wrong must never stop Jarvis
            self.log("   " + "".join(traceback.format_exception(e)).rstrip().replace("\n", "\n   "))
            why = "my AI model ran out of room" if "context" in str(e).lower() else "something went wrong"
            reply = type("Reply", (), {"text": f"Sorry, {why} with that one. I'm still here, try again.",
                                       "actions": [], "route": "error"})()
        if any(getattr(r, "data", {}).get("cancelled") for _, _, r in reply.actions) or \
                reply.text == "OK, I've stopped that.":
            self.last_cancelled = True             # no "Anything else?" after "leave it"
            if io is not None:                     # ...and nothing said earlier runs after it
                io.redirect = io.then = None
        for tool, args, result in reply.actions:
            line = f"{'✓' if result.ok else '✗'} {tool}({', '.join(f'{k}={v!r}' for k, v in args.items())})"
            friendly = f"{'✓' if result.ok else '✗'} {tool.replace('_', ' ')}"
            if args:
                friendly += ": " + ", ".join(str(v) for v in args.values() if v not in ("", None))[:80]
            self.emit("action", text=friendly, ok=result.ok)
            self.log(f"   {line}")
            data = result.data if isinstance(getattr(result, "data", None), dict) else {}
            if data.get("source"):
                self.log(f"      answered by {data['source']}")
            for problem in data.get("problems") or []:
                self.log(f"      {problem}")
        self.log(f"{persona.name(self.settings).lower()}> {reply.text}   ({reply.route}, {time.time() - start:.1f}s)")
        if io is not None and io.redirect:       # "open WhatsApp" given as an answer: do that instead
            self.handle(io.redirect, source)
            return
        self.last_reply = reply.text or ""
        self.last_did_something = any(getattr(r, "ok", False) for _, _, r in reply.actions)
        self._say(reply.text, source)
        if io is not None and io.then:           # "yes, and create a folder…": now the rest
            self.handle(io.then, source)

    def _say(self, text, source):
        if source == "voice":
            self._speak(text)
        elif text:
            self.emit("reply", text=text)

    def _hear_answer(self):
        """The answer to a spoken question: said, or typed in the chat (a web address is
        easier to paste than to say). Typing stops the listening at once."""
        text = self._hear()
        if not text and not self.inbox.empty():
            text = self.inbox.get_nowait()
            self.log(f"   typed answer: {text}")
            return text                       # already shown in the chat when it was sent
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
    try:
        import sounddevice as sd  # noqa: PLC0415
        device = sd.query_devices(v["input_device"] if v["input_device"] is not None else None, kind="input")
        mic_name = device["name"]
    except Exception as e:
        mic_name = f"the default microphone ({e})"
    log(f"Microphone: {mic_name}")
    return {
        "mic_name": mic_name,
        "speaker": Speaker(model, v["effect"]),
        "stt": Transcriber(v["stt_model"], hints=known_names(settings), beam_size=v["stt_beam"], accent=v["accent"]),
        "wake": WakeWord(v["wake_word"], v["wake_threshold"], v["wake_vad"]),
        "microphone": lambda device=None: Microphone(device if device is not None else v["input_device"]),
        "beep": beep,
    }
