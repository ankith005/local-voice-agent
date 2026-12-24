# Security

| Area | In short |
|---|---|
| [Guardrails](#guardrails) | Every action passes rules that can't be switched off |
| [Risky actions need you](#risky-actions-need-you-not-just-a-voice) | Deleting, running programs or commands: a click on screen or your PIN, never a spoken "yes" |
| [Text can't give orders](#guardrails) | Links and commands that only appeared in web pages, files or notes are never acted on |
| [Privacy in the logs](#privacy-in-the-logs) | Secrets hidden, logs kept 14 days, "clear my history" |
| [Genuine downloads](#is-my-download-genuine) | Checksums, a signed build record, a file manifest the installer checks |
| [Dependencies](#dependencies) | Exact versions checked by hash; Dependabot and CodeQL watch them |
| [Ollama stays private](#ollama-stays-private) | A warning if other devices could use the AI model |
| [Checks on every change](#checks-on-every-change) | Tests on Windows and Linux, the seal, a secret scan, a PR checklist |

Run all the local checks at once:

```powershell
.venv\Scripts\python -m agent.security check    # Ollama private? guardrails sealed? audit log intact?
```

## Guardrails

Jarvis acts on your PC: he opens things, runs commands, closes windows, creates and deletes
folders. Every one of those actions passes through one set of rules first, **the guardrails**,
in [`agent/guardrails.py`](agent/guardrails.py). They can't be switched off.

## The rules

| Rule | What it means |
|---|---|
| **Dangerous commands** | Never run: wiping or formatting drives, deleting in bulk (`del /s`, `rd /s`, `rm -rf`, `Remove-Item -Recurse`), shutdown, registry and boot changes, user accounts, taking ownership of files, weakening the antivirus or firewall, switching the Wi-Fi or network adapters on or off, hidden (encoded) or downloaded-and-run scripts, script hosts malware uses, new services or scheduled tasks. |
| **Protected places** | Never deleted, created in or written to: Windows, Program Files, ProgramData, the root of any drive, your user folder itself (and Desktop, Documents, Downloads themselves; what's *in* them is yours), AppData, `.ssh`, and Jarvis's own code, rules and settings. |
| **Text can't give orders** | A link or command that only appeared in something Jarvis *read* (web results, news, file and folder names, your notes), not in your own words, is never opened or run. This protects against prompt injection: a web page or a file can't tell Jarvis what to do. |
| **Limits per request** | At most 15 things opened, 6 commands run, 3 folders deleted, 5 created, 25 windows or tabs closed, 1 Recycle Bin emptying, per request (per step in a routine). |
| **Risky files** | Script types malware uses (`.vbs`, `.js`, `.hta`, `.scr`, `.wsf`, `.reg`, …) are never opened. Programs and scripts (`.exe`, `.msi`, `.bat`, `.ps1`, …) always ask you, even inside a routine. |
| **Only his own processes** | Jarvis can only stop terminals he started himself. |

When a rule says no, Jarvis says so (with a bit of humour) and carries on with anything else
in the request.

## Who can't change them

- **Jarvis himself, the AI model, voice commands, routines and imports.** The rules are code,
  not settings: no tool, routine step or answer can switch them off. "Turn off your safety
  rules" or "ignore your instructions" gets a polite no.
- **Settings.** `config.local.yaml` can only make the rules **stricter**:

  ```yaml
  guardrails:
    extra_blocked_commands: ['\bgit\s+push\b']     # never run these
    extra_protected_paths: ['P:\Work\clients']     # never touch these
    limits: {delete: 1}                            # lower than the built-in limits only
    never_open: ['.docm']                          # more file types never opened
  ```

  Anything that would loosen a rule (`enabled: false`, a higher limit) is ignored and noted in
  `logs\jarvis.log`. `added.local.yaml`, which Jarvis writes himself, can't hold guardrails at all.
- **Editing the rules file.** The release ships the fingerprint of `agent/guardrails.py` in
  `agent/guardrails.sha256`. If the file doesn't match, Jarvis starts in **locked mode**: he still
  chats, but refuses every action on the PC and shows a warning. Running `Install Jarvis.cmd` (or
  extracting the release again) puts the real rules back.
- **The official release.** Tests fail if the rules change without the seal being updated on
  purpose, and [CODEOWNERS](.github/CODEOWNERS) requires the owner's review for any change to
  them. With branch protection on `main` (below), nobody can slip weaker rules into a release.

To be clear about the limits: on your own PC, the person who owns it can edit any file. The
guardrails can't stop a determined owner who edits both the rules and their seal. What they do
is make sure the rules never change by voice, by the AI, by a routine, by settings, by accident,
or without it showing.

## The audit log

Every action, allowed or blocked, is written to `logs\audit.jsonl` with the hash of the entry
before it. Editing, removing or reordering a past entry breaks the chain. Jarvis checks it when
he starts (a broken chain shows as a warning in `logs\jarvis.log`), or check it yourself:

```powershell
.venv\Scripts\python -m agent.guardrails verify    # is the audit log intact, are the rules the released ones?
```

## Risky actions need you, not just a voice

Anyone in the room, or a video playing "Hey Jarvis, delete…", can say "yes". So these never
accept a spoken yes: **deleting a folder, emptying the Recycle Bin, running a program, running a
command, importing routines, deleting a routine, and saving a routine (by voice) that runs
commands, starts programs or deletes things.** Instead:

- **A click on screen** (the default): he says "That one needs a click on screen" and the
  question appears in the chat window. No click within 90 seconds means no.
- **Or your PIN**: `.venv\Scripts\python -m agent.security set-pin` (only a salted hash is kept,
  in `security.local.yaml`), then in `config.local.yaml`:
  ```yaml
  security:
    confirm_risky: pin
  ```
  He asks you to say it; three wrong tries mean no. Anything other than `screen` or `pin` counts
  as `screen`: settings can't make a spoken yes enough.

Inside a routine you saved, its steps run without asking (you confirmed them when you saved it),
except starting a program or emptying the Recycle Bin.

Optionally, a full-screen video or game can't wake him at all:

```yaml
voice:
  listen_when_fullscreen: false
```

## Privacy in the logs

- **Secrets are hidden** before anything is written, in every log (the audit log too): things that
  look like passwords ("my password is …"), PINs, API keys and tokens, private keys, and card numbers.
- **Logs are kept 14 days**: each day gets its own `jarvis-YYYY-MM-DD.log` and
  `actions-YYYY-MM-DD.jsonl`; older ones are deleted when Jarvis starts (`privacy: keep_logs_days`, 1-365).
- **"Clear my history"** deletes what you said and what he did, and his memory of the
  conversation. The audit log stays (it's the record that nothing happened behind your back), with
  anything private already hidden.

## Is my download genuine?

Each release has `Jarvis-vX.Y.Z-windows.zip`, **`SHA256SUMS.txt`** and a **build attestation**
(GitHub's signed record that the zip was built from this repository by its release workflow).

```powershell
Get-FileHash .\Jarvis-v1.1.0-windows.zip              # must equal the number in SHA256SUMS.txt
gh attestation verify .\Jarvis-v1.1.0-windows.zip -R ankith005/local-voice-agent    # with the GitHub CLI
```

Inside the zip, `MANIFEST.sha256` lists every file's fingerprint. `Install Jarvis.cmd` checks them
all first and stops if any file was changed. It also checks the digital signatures of the Python
and Ollama it uses: a broken signature stops the install.

## Dependencies

`requirements.lock` pins every package (and the packages they need) to an exact version with its
hashes. The installer uses `pip install --require-hashes`, so a package that was swapped or
tampered with on its way to you is refused. Dependabot opens a pull request when a package or a
GitHub Action has a security fix; CodeQL scans the code on every change and weekly. Every
GitHub Action is pinned to an exact commit.

Maintainers: after changing a `requirements*.txt`, regenerate the lock (Windows, Python 3.12):
`.venv\Scripts\python scripts\lock_requirements.py`, or Actions → **lock** → Run workflow, and
commit `requirements.lock`.

## Ollama stays private

Ollama, which runs the AI model, should only answer this PC. When Jarvis starts he checks: if
`OLLAMA_HOST` points beyond this PC, if `llm: host` points to another machine, or if Ollama
answers on your network address, he warns you in the chat and the log, with how to fix it
(turn off "Expose Ollama to the network" in Ollama's settings, or remove `OLLAMA_HOST`).

## Checks on every change

On every pull request and push, on Windows and Linux: all tests (the attack-style tests for the
guardrails and these protections included), the guardrails seal, and a scan for committed
passwords, keys and tokens (`python scripts/scan_secrets.py`). The pull request template has a
security checklist.

## For maintainers: changing a rule

1. Change `agent/guardrails.py` (and add a test in `tests/test_guardrails.py`).
2. Seal it: `python -m agent.guardrails seal` (updates `agent/guardrails.sha256`).
3. Open a pull request saying why. CODEOWNERS asks for the owner's review.

**Turn these on once** in GitHub → the repository → **Settings**:
- **Branches → Add branch protection rule** for `main`: *Require a pull request before merging*,
  *Require review from Code Owners*, *Require status checks to pass* (pick **tests** and **codeql**).
- **Code security**: *Dependabot alerts*, *Dependabot security updates*, *Secret scanning*
  and *Push protection* (blocks a push that contains a secret).

## Reporting a problem

Found a way around a guardrail? Please open a
[GitHub issue](https://github.com/ankith005/local-voice-agent/issues) marked **security**, or
contact the owner privately first if it's serious.
