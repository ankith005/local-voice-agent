# Your own wake word ("Hey Shiro")

Shiro wakes up to **"Hey Jarvis"** because that's one of openWakeWord's ready-made
models. You can train a model for any phrase, once, in about an hour, for free, on Google
Colab (Google's free cloud computers). Nothing from your PC is uploaded: the training uses
made-up voices (synthetic speech), not yours.

## 1. Train it

1. Open a working openWakeWord training notebook on Colab. The original one from 2023
   no longer runs as-is; the Home Assistant community keeps a fixed version:
   https://community.home-assistant.io/t/colab-notebooks-to-train-your-custom-openwakeword-or-microwakeword/1026635
   (use the **openWakeWord** one, not microWakeWord).
2. Set the phrase to **`hey shiro`**. Two words work much better than one: a single short
   word like "shiro" is easily confused with "zero" or "hero", so it wakes up by mistake more.
3. Choose *Runtime → Run all* and wait (about an hour).
4. Download the `.onnx` file it makes, e.g. `hey_shiro.onnx`.

## 2. Use it

1. Put it in the Shiro folder at `models\wake\hey_shiro.onnx`.
2. In `config.local.yaml`, inside your existing `voice:` section:
   ```yaml
   voice:
     wake_word: models/wake/hey_shiro.onnx
   ```
   The app, the bubbles and the menus now say "Hey Shiro".
3. Tune it for your voice: `.venv\Scripts\python -m agent.voice check wake` and put the
   `wake_threshold` it suggests in the same section.
4. Restart Shiro.

A home-made model is usually less accurate than the ready-made "Hey Jarvis". If it wakes
up by mistake, raise `wake_threshold`; if it misses you, lower it, or train again with more
examples (the notebook has a setting for that).
