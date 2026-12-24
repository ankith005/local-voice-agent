# Changelog

All notable changes, newest first. Versions follow [semantic versioning](https://semver.org):
MAJOR.MINOR.PATCH. While the version starts with 0, anything may still change.

## v1.2.1 – Fixes from Batch 3 (2026-12-24)

### Fixed
- **"Good afternoon" changed your name.** The AI model called "remember your name" for a greeting.
  Now a name is only saved when you said it ("call me…", "my name is…").
- **"Open P drive, then the Auto Run folder, then the daily launcher folder"** failed when speech
  recognition wrote "PE drive", "p-drive" or "pdrive": the drive was dropped from the chain.
  Spoken letters ("pe", "dee", "see"...) now count, and a chain that names a drive starts there.
  "...then open day launcher in that folder" works too.
- **"that folder"**: "create a folder in that previous folder" uses the folder you were just in,
  and "delete that folder" right after making one deletes the one you made (still asking for a
  click). "Delete that folder, test folder" finds "test".
- **"Open the README in local voice agent"** and "open the readme file in that folder" looked for a
  folder called README. When there's no such folder, a matching file is opened with its normal
  app (programs still ask first).
- **"Cancer", "Kansan"**: speech recognition's spellings of "cancel" now cancel.

### Added
- **More websites out of the box**: Gmail, Spotify, Netflix, Prime Video, Hotstar, Instagram,
  WhatsApp, LinkedIn, ChatGPT, Google Drive and Google Maps. "Open Gmail" just works, and an app
  that isn't installed but is a known website ("open Spotify") opens on the web instead of asking
  for a file path.

## v1.2.0 – Headset switching, Indian English, and a smoother Jarvis (2026-12-24)

From testing v1.1.3 (Batches 1 and 2): new features, and fixes for everything the tests found.

### Added
- **Repair or Clean reinstall.** Repair Jarvis now asks which you want:
  - **Repair**: checks everything and puts back only what's missing or broken (as before).
  - **Clean reinstall**: deletes the Python packages and voice files, then installs them fresh.
    Your settings, routines and the AI model are kept, unless you also tick **Also reset my
    settings and routines** (a copy goes to Documents first).
  The installer has `-Clean` and `-ResetSettings` for this.
- **"You're offline" over the whole window.** Without internet, the setup window says so in a
  message over a blurred copy of the window, before anything starts, with **Try again**. A
  repair can carry on offline (it checks what's installed); a first install or a clean
  reinstall needs the internet. If setup stops for the internet halfway, the same message shows.
- **He says when the Wi-Fi is off.** Asked to search the internet, check the weather or play
  a YouTube video while offline, Jarvis used to try several sites and then open a browser page
  that couldn't load. Now he checks first and says what's wrong, straight away: "Your Wi-Fi is
  turned off, so I can't search the internet for ... Turn it on from the network icon at the
  bottom right of the taskbar, then ask me again." He also tells apart Wi-Fi on but not
  connected, the Wi-Fi adapter turned off in Windows, and connected but no internet.
- **Indian English.** Speech recognition can listen for Indian English: it's told the speaker has
  an Indian accent and may say Hindi words and Indian names (Barsaat, Kesariya, Arijit Singh,
  lakh, crore...), so "Barsaat" stops coming out as "berserk". `voice: accent: auto` (the
  default) follows Windows' region (India: Indian English); or `standard` / `indian`. Or just
  say "I speak Indian English" or "switch to normal English": it's your preference, like your
  name, so he changes it himself, from the next thing you say.
- **Every install has your own settings file.** The installer makes `config.local.yaml` (never
  overwriting one you have), with a short note on how to use it, so changing a setting never
  means making a file first.
- **Ask Jarvis to change a setting** ("lower your wake word threshold", "change your settings")
  and he kindly says he can't change his own settings, tells you exactly where to (for the wake
  word: the line and a value to try), and asks you not to edit his other files.
- **A small request, where people look**: the top of `config.yaml`, the new file's note, the
  README and a "Your settings" card in the setup window ask, politely, to make changes in
  `config.local.yaml` only, since the installer checks the other files and a repair or an update
  would put them back.
- **He never switches the Wi-Fi on or off himself**: a new guardrail blocks commands that turn
  network adapters on or off (`netsh interface set interface`, `Enable-NetAdapter`, `netsh
  wlan connect`, ...). Looking (`netsh wlan show`, `Get-NetAdapter`, `ipconfig`) is fine.

### Fixed
- **"Hey Jarvis" heard about half the time** (Batch 2, test 2.2). Real tries scored 0.26 to
  0.98, many just under the 0.5 needed, while normal talk stayed under 0.25. The wake
  threshold is now **0.4**, and two near-misses count as a wake within 10 s (was 6 s), since
  people pause before saying it again.
- **Microphone turned off: no message, and the chat stopped answering too** (Batch 2, test
  2.11). With microphone access off, Windows sends no sound at all (or pure silence), and the
  listening loop waited for sound before it looked at typed messages. Now typing is handled
  at least four times a second whatever the microphone does, and after 3 s with nothing from it
  Jarvis says once how to turn it back on (Settings, Privacy & security, Microphone), and that
  you can still type; when it works again he says so.
  If the microphone won't even open (access already off when he starts: "Error opening
  InputStream"), it no longer stops his listening: he says the same, answers typing, and tries
  the microphone again every 5 s.
- **Jarvis follows your headset** (Batch 2, test 2.12: a headset connected while he ran was
  ignored, as he kept the microphone that was the default when he started). Now, when a new
  microphone connects (a Bluetooth headset), he asks: "I see your <headset> just connected. Shall
  I move over to it?" Yes: a short whoosh, he moves to it, and his first words, in the headset,
  are "I'm on your headset now. I'm with you, talk to me." No: he stays on the microphone he's
  on. When the headset goes, he moves back by himself and says so.
  He reads Windows' own list of microphones every 2 s (Qt's device events didn't fire for a
  Bluetooth headset). `python -m agent.voice mics` prints that list.
  Saying yes opens the headset by name (it's often Windows' default for calls only, not the
  default microphone), and the log shows the microphone that really opened. Names are matched
  on letters and digits only, since Windows' sound systems cut them short and spell ® as (R) or
  garble it. And the name is the one Windows shows ("Headset (Noise Airwave Max 5)"), not the
  Bluetooth adapter's ("Intel® Smart Sound Technology for Bluetooth® Audio"), which is why the
  headset wasn't found; he says it short: "I see your Noise Airwave Max 5 just connected." If
  Windows only gives the adapter's name, he says "your headset", and if the name still doesn't
  match the sound library's, he uses the microphone that just appeared in its list.
  On a Bluetooth headset, a note says its mic isn't as clear as the laptop's, and less so as you
  move away or the signal gets weak.
- **"Close YouTube" said "I don't see youtube open"** (also "close YouTube on Chrome"): a site's
  name now closes its tabs, as "close the YouTube tabs in Chrome" did. Apps are still apps.
- **Deaf for over a minute after a long loud sound** (Batch 2, test 2.7). The wake word's voice
  check (is someone speaking?) keeps a memory that openWakeWord's reset never cleared, and it
  could stay stuck on "nobody is speaking", so every "Hey Jarvis" scored 0. Jarvis now runs the
  check himself and resets it with the wake word; if it blocks a clear "Hey Jarvis" twice in
  10 s, it's reset and the second one gets through (both are logged).
- **The "I keep waking up" note gave the wrong advice** ("try 0.5", which was already the
  setting) and came up when you said "Hey Jarvis" with nothing after it. Now it says to say
  what you want right after "Hey Jarvis", and if it's waking by itself, shows the current
  threshold and a higher one to try.
- **"Hey Jarvis" missed right after he started** (several tries needed; quick once he'd woken
  up once). Two causes, both fixed:
  - Nothing was warmed up before "ready". Now the wake word, speech recognition and voice each
    run once on silence first (a few seconds, while the orb shows he's starting), so the first
    "Hey Jarvis" is heard like any other.
  - The microphone kept up to 32 s of audio waiting. On a busy PC (just after sign-in) the
    wake word check fell behind and listened to audio from seconds ago, and when the queue
    filled up it threw away the *newest* audio, your "Hey Jarvis". Now it drops the oldest,
    and listening skips ahead to now whenever it's more than a second behind (logged as
    "skipped ahead").
- **The offline card was invisible** and its buttons had white corners; the blur didn't show.
  Now the card has a soft shadow and a smooth rounded edge, the buttons are filled, the blur
  is taken from the screen as you see it, and pressing **Try again** while still offline says
  **Still offline**.
- **The left column of the setup and uninstall windows** never got its own, slightly lighter
  colour. (Both bugs: PowerShell ignores case, so a panel named `$side` replaced the colour
  `$Side`. A test now checks that no variable reuses a colour's name.)

## v1.1.3 – Modern setup and uninstall windows (2026-12-23)

### Added
- **An uninstall window.** `Uninstall Jarvis.cmd` (and the Uninstall shortcut, and Settings >
  Apps > Uninstall) opens a window in the same style as the setup window, in three pages:
  - **Confirm**: what gets removed, with choices: delete the Jarvis folder, keep a copy of your
    settings and routines in Documents, and also delete the AI model. A developer copy (a git
    folder) is never deleted.
  - **Uninstalling**: each step ticks off (or shows as skipped), with a progress bar.
  - **Goodbye**: "Sorry to see you go", a note from Ankith asking what went wrong, with links to
    GitHub issues and LinkedIn, and where to get Jarvis again.
  If you chose to delete the folder, **it is deleted right away**, before the window closes.
  `Uninstall Jarvis.cmd /console` still uninstalls in the console.

### Changed
- **Smoother setup window.** The steps on the left are drawn circles on a line, which fill in as
  each step finishes, with a turning ring on the current step. The progress bar glides to each
  new value, with a soft shine while it works. The cards slide and fade in rather than jumping,
  with dots to show which card is showing.
- The setup and uninstall windows share one toolkit, `scripts\ui_common.ps1`.
- **Tick boxes drawn to match**: rounded, filling with the accent colour, with a tick that
  draws itself; they no longer sit on a darker band inside a card.
- **"Anything else?" only when it makes sense.** After a spoken command Jarvis asked "Anything
  else?" every time, even right after asking you something ("How about you?"). Now, after his
  own question he just listens for your answer, and "I'm good" is taken as that answer rather
  than as "I'm done". After a plain answer or a chat he listens quietly (the ring shows it).
  Only after doing something does he ask, and then in different words each time.

- **README**: the setup and uninstall windows, where to extract (not a OneDrive folder), and
  when Jarvis asks "Anything else?".

### Fixed
- **The "!" on "Python packages" in test builds**: they were built without `requirements.lock`,
  so the packages weren't installed at the exact, hash-checked versions.
- **The setup window is a three-page installer**, like a modern app's:
  - **Welcome**: where Jarvis installs, the download size, how long it takes and your free disk
    space, with two choices (a Desktop shortcut, start at sign-in). Nothing starts until
    **Install**. It warns if the folder is in **OneDrive** (which would upload 6 GB and can lock
    files) or the disk is too full.
  - **Installing**: the steps on the left, the current step with its own detail, a rounded
    progress bar, and the cards.
  - **Finished**: a tick, how long it took, **Start Jarvis now** and **Finish**.
- A dark title bar; rounded buttons, cards and progress bar; and **its own taskbar icon** (the
  orb), not PowerShell's.
- **Repair Jarvis** opens it as "Repair Jarvis", saying your settings and routines are kept.
- **A note from Ankith** among the cards, with a link to connect on LinkedIn, and "Made by
  R.Ankith Rao" on the last page.
- The installer has `-NoDesktop` and `-NoStartup` for the welcome page's choices.

- **The setup window didn't appear** on some PCs: only a console flashed. `Install Jarvis.cmd`
  starts the window hidden, so that no console shows, and Windows then also hid the first window
  the setup showed: the setup window itself. It now shows itself explicitly, in front.
- **The orb in the setup window's header showed as noise**: it now comes from a plain PNG
  (`assets\jarvis.png`), since .NET can't read the compressed images inside the .ico.
- The setup window keeps a log, `logs\setup-window.log`, so a problem that stops it from showing
  can still be found.

## v1.1.2 – The setup window (2026-12-23)

v1.1.1 was released without the setup window; this release adds it.

### Added
- **A setup window.** `Install Jarvis.cmd` now opens a proper installer window instead of a
  console. It shows:
  - the 7 steps, with a tick as each one finishes;
  - one progress bar for the whole install, with real progress for the 3 GB model download;
  - what is happening right now;
  - cards that explain the choices while you wait: why it's big, what Ollama is, why it's
    private, why it takes a few minutes.

  When something goes wrong it says what and why, with **Try again** and **Show details**. At the
  end, **Start Jarvis**. The install underneath is the same one, with the same checks. The
  console installer is still there: `Install Jarvis.cmd /console`.

### Changed
- **A tidier Jarvis folder after installing**: `Install Jarvis.cmd` is hidden, and a **Repair
  Jarvis** shortcut (the setup again, putting back anything missing) sits next to **Jarvis** and
  **Uninstall Jarvis**. Uninstalling shows `Install Jarvis.cmd` again.
- **The model download shows real progress**, "1.2 of 3.4 GB (35%)", through Ollama's own API.
- **Download size**: the README and the setup window say about 6 GB for a first install (Ollama alone
  is about 2 GB), not 4 to 5 GB.

## v1.1.1 – Fixes from the first clean install (2026-12-23)

Found by installing Jarvis on a brand-new Windows account (test plan, Batch 1).

### Fixed
- **No internet while installing**: the installer checks the connection first and says plainly
  that it needs the internet once, instead of a minute of pip retry warnings ending in a
  misleading "did not match its recorded hash" message. A real hash mismatch still says so.
- **Installing again** no longer downloads the wake word and speech recognition again; it says
  "already here".
- **"What you do?", "what are you?", "what do you do for me"** now get the help list. Before,
  the AI answered by itself. It's also told never to claim an ability it has no tool for.
- **App icon**: the orb's glow fades out before the icon's edge, so Windows no longer shows it
  inside a square.

### Changed
- **The package step shows progress**: "12 of 56 packages, downloading (0:40)", instead of
  nothing for two minutes. pip's own output goes to `logs\pip.log`.
- **Ollama's welcome window is closed** after it installs, and our window explains what Ollama
  is: it runs the AI model on your PC, and you never need to open it or sign in.
- **Quieter install**: winget uses only its own source (no Microsoft Store terms), its licence
  text goes to `logs\winget.log`, and the voice download hides the Hugging Face warnings and
  progress bars (one line per file). The developer hint "Next: python -m agent.voice check" is
  gone from the install.
- **Speech bubbles are readable over any wallpaper**: solid dark bubbles with white text, a
  larger font, and contrast checked by a test.
- **A "Thinking…" bubble** with moving dots while Jarvis works out an answer, replaced by the
  reply. It waits 0.6 s first, so quick answers don't flash it.
- **Settings > Apps** shows the publisher as R.Ankith Rao, and **Uninstall Jarvis** has its own
  icon (the orb, grey, with a red minus).
- **The uninstaller offers to delete the Jarvis folder too** (default: keep), after offering to
  copy your settings and routines to Documents. It never offers this for a developer copy
  (a git folder).

## v1.1.0 – Security: guardrails and safer by default (2026-12-22)

No new features: this release makes Jarvis safe to trust with your PC. Every action now passes
safety rules nobody can switch off, risky actions need you (not just a voice), your logs stay
private, and you can check that what you downloaded is genuine. See SECURITY.md.

### New
- **Guardrails** every action passes, which can't be switched off (see SECURITY.md): dangerous
  commands are never run, protected places are never touched, links and commands that only came
  from a web page are never acted on, limits per request, script files malware uses are never
  opened and programs always ask. Refusals come with a little humour.
- **Nobody loosens them at run time**: not Jarvis, the AI, a voice command, a routine or an import.
  Settings can only make them stricter. "Turn off your safety rules" gets a no.
- **Editing the rules file locks Jarvis** (sealed by `agent/guardrails.sha256`) until the real
  rules are back; CODEOWNERS requires review for any change to them.
- **Tamper-evident audit log** (`logs/audit.jsonl`), checked at start and by
  `python -m agent.guardrails verify`.
- **Risky actions need you, not just a voice**: deleting, emptying the bin, running programs or
  commands, importing routines and saving routines that run commands need a click on screen or
  your PIN (`python -m agent.security set-pin`), never a spoken "yes". Optionally, a full-screen
  video can't wake him (`voice: listen_when_fullscreen: false`).
- **Text can't give orders**: links and commands from file and folder names and your notes are
  treated like web text.
- **Privacy**: secrets (passwords, PINs, keys, tokens, card numbers) hidden in every log; daily log
  files kept 14 days (`privacy: keep_logs_days`); "clear my history".
- **Genuine downloads**: each release has SHA256SUMS.txt and a signed build attestation; the zip's
  MANIFEST.sha256 is checked by the installer, which also checks Python's and Ollama's signatures.
- **Dependencies**: exact versions with hashes (`requirements.lock`, installed with
  `--require-hashes`), Dependabot, CodeQL, and every GitHub Action pinned to a commit.
- **Ollama stays private**: a warning if other devices on your network could use it.
- **Checks on every change**: guardrail seal and secret scan in CI on Windows and Linux, a
  security checklist in pull requests, `python -m agent.security check`.

### Fixed
- **Protected places on Windows**: the Temp folder is still treated as Temp when Windows gives it
  by its short name (`C:\Users\RUNNER~1\...`) and the files in it by the full name. Before, things
  in Temp could be refused as AppData. The rest of AppData is as protected as before.
- **Seal check with Windows line endings**: the test now works whether git checked the file out
  with Unix or Windows line endings.
- **Tests with the lock file**: the "install missing packages" test covers both cases, with and
  without `requirements.lock`.

### Changed
- **README**: the minimum requirements now include RAM (8 GB, 16 GB recommended) and that
  installing needs internet.
- **No import loops** (found by CodeQL): `normalize` and `lookup` moved to `agent/names.py`, and
  hiding secrets moved to `agent/redact.py`. The modules no longer import each other in a circle.
- **Code-scanning tidy-ups**: every deliberately empty `except` says why, unused imports removed,
  and a test with an always-false condition simplified.
- **CI**: Windows installs from `requirements.lock`, checked by hash, exactly as people get it.
  Linux and the release build install the core packages for the tests, since the lock is
  resolved for Windows.

## v1.0.0 – Jarvis: voice, the desktop app and routines (2026-12-22)

A big step from the text-only v0.1.0, so a new major version: Jarvis hears you, talks back,
lives on your desktop, and runs your own routines.

### New
- **The desktop app.** A small glowing Jarvis orb floats above your windows. Click him for a chat
  window, drag him anywhere, right-click for Sleep/Wake, Start when I sign in, Show log
  and Quit. A ring around him shows whether he's listening, thinking, speaking or asleep.
- **Voice.** Say "Hey Jarvis", then a command. He answers out loud, and with the chat
  closed, what you said and his reply appear as speech bubbles above him. His questions
  ("May I look inside…?", "Which folder?") are spoken, and you answer by voice, or with
  buttons in the chat window.
- **One-click install.** `Install Jarvis.cmd` sets up everything: Python, Ollama, the AI
  model, the voice files and the shortcuts. `Uninstall Jarvis.cmd` removes him again.
- **Sleep.** "Go to sleep" turns the microphone off completely until you choose Wake.
- **Close apps and games:** "close endless space 2", "quit spotify". He asks first, then
  closes the window the gentle way, like clicking its X.
- **Meet Jarvis.** Ask "who are you?". Rename him anytime: "call yourself Max".
- **Voice tools** for tuning: `python -m agent.voice check` tests the microphone, speech,
  wake word and speech recognition, and `check wake` suggests a sensitivity for your voice.

- **Stop anything:** "leave it", "cancel" or "never mind" ends the whole task, at any step.
- **Folders by voice:** "the 7th one", names heard a bit wrong ("loadcamp" for loadkom),
  chains ("android, then loadkom, then web app"), and "open X" inside the folder you're in.
- **Smoother and nicer app:** cached drawing at 60 fps, no blur effects, a chat window with
  status, "thinking" dots, suggestions, and clickable answers for spoken questions too.

- **Meet Jarvis:** the assistant is now called Jarvis (matching the "Hey Jarvis" wake word),
  drawn as a glowing orb with turning rings that speed up when you hover.
- **Follow-ups:** after a spoken command he asks "Anything else?" and keeps listening;
  "the same folder" means the one you just used.
- **Lighter:** hides during full-screen videos and games, fewer frames when idle, and the
  model leaves the graphics card after 5 idle minutes (`use_gpu: false` keeps it off).

- **Every window counts:** two VS Code windows or several terminals are separate choices, with
  "All of them"; "close the terminals you opened" closes them with what runs in them.
- **VS Code already open?** He asks: a new window, add to the current one, or replace.
- **Hears better:** speech recognition weighs a few readings and knows your app and folder names;
  saying "Hey Jarvis" twice, when the first is only almost heard, wakes him.

- **Knows what day it is** (and says the time); knows who built him and what he runs on.
- **"Stop the timer"**, and "go to sleep" understood inside longer sentences.

- **One tab per site:** searching YouTube or Amazon again reuses the tab already showing it;
  "close the YouTube tabs" closes them (each tab's title is checked first).
- **Folders:** create a folder, delete one (to the Recycle Bin, after asking), drives like
  "p-drive", and "open X and do Y" as two steps.

- **Routines.** "Create a routine called morning", give the steps by voice or in one sentence
  ("…: open YouTube, then set a timer for 25 minutes"), then just say "morning". Steps are
  ordinary commands, plus "wait 10 seconds". You can also list, show, add to and delete routines.
- **The routine window.** "Start routine" (or right-click → Routines) shows your routines as a
  map of steps to edit by hand. Each step says what Jarvis understood, has "if it works" and
  "if it fails" (go on, stop, ask me, go to step N), and lights up as it runs. A failed step
  asks what to do instead, and can keep your fix.
- **A modern routine window.** A canvas you can zoom (Ctrl + wheel, or − / + / Fit) and pan. Cards
  start in rows that fill the window and can be dragged anywhere (they stay there; ⟲ Tidy puts them
  back), arrows stick to the cards' edges and follow them; coloured cards (an icon and colour per kind of step), "works /
  fails" chips, drag ⠿ to reorder, ⧉ to duplicate, (+) on an arrow to insert, long steps shortened
  with "…" and shown whole in a popup when clicked, dark rounded tooltips, and a glow on the
  running step.
- **Routines follow their steps without asking**: folders open straight away, VS Code adds to the
  open window, "are you sure?" counts as yes (except emptying the Recycle Bin). One step going wrong
  fails that step, not the whole routine.
- **Tabs, not new windows**: folders open as a new File Explorer tab, terminals as Windows Terminal tabs.
- **Jarvis's icon everywhere.** His windows show it in the taskbar (not Python's), the icon ships with
  him, the installer adds Jarvis and Uninstall shortcuts with it in his folder (a .cmd file can't
  have its own icon) and the Start menu, gives the folder his icon, and lists him in Settings → Apps.
- **Daily Launcher modes as routines.** "Import my daily launcher" turns each mode's links, folders,
  projects (terminal + command + VS Code) and waits into a routine.
- Steps (and commands) can open links like `steam://…`, files by path (programs ask first),
  `~` and `%USERPROFILE%` paths, "open a terminal in P:\app" and "run npm start in P:\app"
  (outside a routine, running a command asks first).

### Fixed along the way
- Routine terminals opened but never ran their command (npm start): the hidden marker that finds
  the tab again was a `rem`, which makes cmd ignore the rest of the line. In a routine, VS Code now
  opens each folder in its own new window (`vscode_in_routines`).
- Routine cards came out grey on the canvas; they're white now.
- Clicking a routine (or a card's buttons) could close the whole app: the window replaced the list
  row or card that was still handling the click. Changes now wait until the click is over. Hard
  crashes also leave a report in `logs/crash.log`, and window errors go to `logs/jarvis.log`.
- A long request no longer stops Jarvis ("the prompt is longer than the context length"): the model
  gets only the tools it needs, has twice the room, and any error is now a spoken "sorry", not a crash.
- "Where is it?" for an app can be answered with a website ("www.primevideo.com"); "open primevideo.com
  on Google" opens it; "close the tabs related to Amazon"; "what can you do?"; "uhm" and cut-off words
  are ignored; an app saved as "name it as work teams" is renamed "work teams".
- "Open YouTube" no longer opens the site twice when it isn't open yet.
- **Your name.** "Call me Ankith" and "what's my name?". Jarvis no longer claims you're Jarvis.
- **Empty the Recycle Bin**, after asking first.
- "Open the P drive, create a test folder there" (comma or "and") runs as two steps.
- "Leave it" at the end of a sentence cancels, and nothing queued runs after a cancel.
- An answer Jarvis can't understand, followed by silence, stops the task instead of guessing.
- Replies are spoken in full; only long lists are shortened. Emojis aren't read aloud.
- Permission questions are asked in the same way as everything else (voice or chat).

## v0.1.0 – Text agent (2026-12-21)

The first working version: type a command, and it happens on your PC. Everything
runs locally with `qwen3.5:4b` through Ollama.

### What it can do
- **Start your setups:** say `start work` the first time and it sets one up with you
  (project folders, how each starts, VS Code, GitHub page / git status, extra sites),
  then runs it every time after. Any name works: `set up study`.
- **Open apps, games and sites.** Unknown ones are found in your Start menu and Desktop
  shortcuts, or it asks where they are (a path, a folder, a spoken folder, a link) and
  remembers them. `add game <name>` adds one directly.
- **Folders:** `open android folder` finds it and lets you open it in File Explorer,
  look through it step by step (down to a file), or open it in VS Code.
  `list P:`, `open webApp in that`, `run this`, `open a terminal here`.
- **Weather and web search,** after you approve the exact query, answered in a sentence.
- **Timers** and a simple **notes search** (`teach/` folder).

### Guardrails
- Only acts on apps, games, sites and setups you've approved (allowlist).
- Only reads inside folders you've allowed (`permissions.local.yaml`).
- Asks "Did you mean…?" when the model picks something you didn't say.
- Goes online only for web search or weather, after you approve the exact query.
- Logs every action (`logs/actions.jsonl`); `--dry-run` shows actions without doing them.

### For developers
- Model chosen by benchmark (`bench/`), see `docs/decisions/001-model.md`.
- 112 tests, run by CI on Linux and Windows for every pull request.

## v0.0.1 – Phase 0 (2026-12-21)
- Repository, model benchmark, choice of `qwen3.5:4b`.
