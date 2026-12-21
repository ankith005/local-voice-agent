# Roadmap

Each phase ends with something that works on its own. Tick items as they land.

## Phase 0 – Pick the model ← current
- [x] Repo, config, tool list
- [x] Benchmark of candidate models on real commands (accuracy, latency, VRAM)
- [ ] Run the benchmark on the laptop
- [ ] Record the choice in `docs/decisions/001-model.md`

## Phase 1 – Text agent
- [ ] Agent loop: text in → tool call or answer out
- [ ] Fast path: exact known commands skip the LLM
- [ ] Tools wired to real actions (Daily Launcher modes, games, apps, sites)
- [ ] Action log (`logs/`) of everything it did

## Phase 2 – Voice
- [ ] Wake word (openWakeWord), English
- [ ] Speech-to-text (faster-whisper on CPU)
- [ ] Speech output (Piper on CPU)
- [ ] Runs in the background from sign-in, tray icon, "stop" phrase

## Phase 3 – Teaching it your data
- [ ] `teach/` folder: notes, docs, Q&A files
- [ ] Local index (embeddings via Ollama) rebuilt daily
- [ ] `search_notes` tool answers from it, citing the file

## Phase 4 – Bounds and internet
- [ ] `rules.yaml`: allowed actions, allowed folders, what needs confirmation
- [ ] `web_search` gated: says the query, waits for yes/no, logs it
- [ ] Firewall: only the search tool may reach the internet

## Phase 5 – Optional
- [ ] Fine-tune a small model on collected examples (monthly, not daily)
- [ ] Unload the model in Games mode to free the GPU
- [ ] Screen awareness experiments
