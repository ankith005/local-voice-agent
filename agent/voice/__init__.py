"""Voice: microphone, wake word, speech-to-text and speech output, all on this PC.

Each part is its own small module so it can be checked on its own:
    python -m agent.voice check mic | speak | wake | stt
The heavy libraries (openWakeWord, faster-whisper, Piper, sounddevice) are imported only
when used, so the rest of the agent and its tests work without them.
"""
