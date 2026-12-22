# Your own wake word

The assistant wakes up to **"Hey Jarvis"**, one of openWakeWord's ready-made models, which
matches his default name. If you rename him (say, "call yourself Max") and want **"Hey Max"**
instead, you can train a wake word model for any phrase, once, on Google Colab (Google's free
cloud computers). The training uses made-up voices, not yours, so nothing from your PC is uploaded.

## 1. Train it

1. Open a training notebook that works on today's Colab. The original 2023 notebook no longer
   runs as-is; community-maintained fixes appear on GitHub (search "openwakeword colab 2026").
   Colab's Python changes over time, so expect to need a recent one.
2. *Runtime → Change runtime type → T4 GPU* (free).
3. Set the phrase (e.g. `hey max`) and the model name (e.g. `hey_max`) in the settings cell.
   Two words work much better than one.
4. *Runtime → Run all*, keep the tab in front and the laptop awake (1.5–3 hours).
5. Download the `.onnx` file (and the `.onnx.data` file next to it, if there is one).

## 2. Use it

1. Put the file(s) in the project folder under `models\wake\`.
2. In `config.local.yaml`, inside your existing `voice:` section:
   ```yaml
   voice:
     wake_word: models/wake/hey_max.onnx
   ```
3. Tune it: `.venv\Scripts\python -m agent.voice check wake`, then add the `wake_threshold` it
   suggests to the same section.
4. Restart. The app, bubbles and menus now say the new phrase.

A home-made model is usually less accurate than the ready-made "Hey Jarvis". To go back, remove
the `wake_word:` line.
