## What and why

<!-- What does this change, and why? -->

## Security checklist

- [ ] Tests pass (`python -m pytest -q`), on Windows too if it touches files, windows or the installer.
- [ ] No passwords, keys or tokens committed (`python scripts/scan_secrets.py`).
- [ ] Every new action on the PC goes through `self.system` (the guardrails' gate), not around it.
- [ ] New things Jarvis *reads* (web, files, titles) are treated as information, never instructions.
- [ ] New risky actions (deleting, running programs or commands) use `confirm_sensitive`.
- [ ] If `agent/guardrails.py` changed: it's on purpose, re-sealed (`python -m agent.guardrails seal`), a test added, and the reason is above.
- [ ] New dependencies: added to a requirements file and `requirements.lock` regenerated (`scripts/lock_requirements.py`).
