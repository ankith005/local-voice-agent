# Roadmap

Each phase ends with something that works on its own. Tick items as they land.

## Phase 0 – Pick the model ✅ (v0.0.1)
- [x] Repo, config, tool list
- [x] Benchmark of candidate models on real commands (accuracy, latency, VRAM)
- [x] Run the benchmark on the laptop
- [x] Record the choice in `docs/decisions/001-model.md` → qwen3.5:4b
- [x] CI: tests run on every pull request

## Phase 1 – Text agent ✅ (v0.1.0)
- [x] Agent loop: text in → tool call or answer out
- [x] Fast path: exact known commands skip the LLM
- [x] Tools wired to real actions (modes, games, apps, sites, timers, notes search)
- [x] Allowlist: only acts on what's in config.local.yaml
- [x] Unknown app/game/site: find it in Start menu/Desktop shortcuts or ask where it is
      (path, folder, spoken folder, link), save to added.local.yaml; "add game …" command
- [x] Web search asks first, then reads the results and answers
- [x] Weather (Open-Meteo, free, no account), also asks first
- [x] After adding an app/game/site, offers to launch it
- [x] Guardrail: asks "Did you mean…?" when the model picks something the user didn't say
- [x] Unknown "open X" / "launch X" go straight to find-or-ask; readable launch errors
- [x] Action log (`logs/actions.jsonl`) and `--dry-run`
- [x] Mode setup by conversation ("start work" / "set up study"): project folders by
      path or name (allowed folders, VS Code recents), detected start command, VS Code,
      git (GitHub page, git status), extra sites; saved and re-run
- [x] Permissions: only reads inside folders/files the user allowed
- [x] Daily Launcher `--mode` option, optional (docs/daily-launcher.md)
- [x] Tested on the laptop with real apps and games → release v0.1.0

## Phase 2 – Voice ← current
- [x] 2a: building blocks + `python -m agent.voice check` for each part on the user's PC
- [x] Wake word (openWakeWord, "hey jarvis"), English
- [x] Speech-to-text (faster-whisper small.en, CPU int8, hinted with the user's names)
- [x] Speech output (Piper; voice and robot effect chosen with `try-voices`)
- [x] Checked on the laptop: mic, speak, wake (calibrated), stt
- [x] 2b: voice loop: wake → listen → agent → speak; spoken questions and answers (`--voice`, `--ptt`)
- [x] Runs in the background from sign-in, tray icon, "go to sleep" closes the mic
- [x] Checked on the laptop: tray, sleep/wake, start at sign-in
- [x] 2c: desktop app: floating draggable face with animations, speech bubbles, chat window
      with clickable questions; one-click installer (`Install Jarvis.cmd`)
- [ ] Checked on the laptop: installer from scratch, app, bubbles, chat
- [ ] Later: nicer graphics (animated character)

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
