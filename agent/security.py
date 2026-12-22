"""Security helpers: the PIN for risky actions, hiding secrets in logs, and checking that
Ollama can't be reached from other devices.

    .venv\\Scripts\\python -m agent.security set-pin     choose a PIN (asked, not shown); then set
                                                       security: confirm_risky: pin  in config.local.yaml
    .venv\\Scripts\\python -m agent.security remove-pin
    .venv\\Scripts\\python -m agent.security check       is Ollama private? are the guardrails sealed?

Risky actions (deleting, emptying the Recycle Bin, running a program or a command, importing
routines, saving a routine that runs commands) never accept a spoken "yes": anyone in the room,
or a video, can say yes. They need a click on screen (the default) or your PIN.
"""
import getpass
import hashlib
import hmac
import ipaddress
import os
import re
import secrets
import socket
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
PIN_FILE = "security.local.yaml"
ITERATIONS = 200_000


# ---------------------------------------------------------------------------------------- the PIN
def pin_path(root=ROOT):
    return Path(root) / PIN_FILE


def set_pin(pin, root=ROOT):
    """Store a salted hash of the PIN (never the PIN itself)."""
    pin = re.sub(r"\D", "", str(pin))
    if not 4 <= len(pin) <= 12:
        raise ValueError("A PIN is 4 to 12 digits.")
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode(), bytes.fromhex(salt), ITERATIONS).hex()
    pin_path(root).write_text(yaml.safe_dump({"pin": {"salt": salt, "hash": digest, "iterations": ITERATIONS}}),
                              encoding="utf-8")


def has_pin(root=ROOT):
    try:
        data = yaml.safe_load(pin_path(root).read_text(encoding="utf-8")) or {}
        return bool((data.get("pin") or {}).get("hash"))
    except (OSError, yaml.YAMLError):
        return False


SPOKEN_DIGITS = {"zero": "0", "oh": "0", "o": "0", "one": "1", "won": "1", "two": "2", "to": "2", "too": "2",
                 "three": "3", "four": "4", "for": "4", "five": "5", "six": "6", "seven": "7", "eight": "8",
                 "ate": "8", "nine": "9"}


def digits_in(text):
    """'one two three four', '1 2 3 4', '1234.' -> '1234'."""
    out = []
    for word in re.findall(r"[a-z]+|\d", str(text or "").lower()):
        if word.isdigit():
            out.append(word)
        elif word in SPOKEN_DIGITS:
            out.append(SPOKEN_DIGITS[word])
    return "".join(out)


def check_pin(said, root=ROOT):
    try:
        data = (yaml.safe_load(pin_path(root).read_text(encoding="utf-8")) or {}).get("pin") or {}
        digest = hashlib.pbkdf2_hmac("sha256", digits_in(said).encode(), bytes.fromhex(data["salt"]),
                                     int(data.get("iterations", ITERATIONS))).hex()
        return hmac.compare_digest(digest, data["hash"])
    except (OSError, KeyError, ValueError, yaml.YAMLError):
        return False


# ---------------------------------------------------------------------------------------- hiding secrets
_SECRETS = [
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S), "[private key]"),
    (re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b|\bgithub_pat_[A-Za-z0-9_]{20,}\b"), "[token]"),
    (re.compile(r"\bsk-(?:ant-)?[A-Za-z0-9_-]{20,}\b|\bAKIA[0-9A-Z]{16}\b|\bAIza[0-9A-Za-z_-]{35}\b"), "[key]"),
    (re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b"), "[token]"),
    (re.compile(r"(?i)\b(password|passcode|passwd|pin|otp|one[- ]time code|api key|secret|token)(\s*(?:is|:|=|was)\s*)"
                r"(\S+)"), r"\1\2[hidden]"),
    (re.compile(r"\b(?:\d[ -]?){13,19}\b"), "[card number]"),
    (re.compile(r"\b[0-9a-f]{40,}\b|\b[A-Za-z0-9+/]{48,}={0,2}"), "[long code]"),
]


def redact(text):
    """Hide things that look like passwords, keys, tokens or card numbers before writing a log."""
    text = str(text)
    for pattern, replacement in _SECRETS:
        text = pattern.sub(replacement, text)
    return text


# ---------------------------------------------------------------------------------------- Ollama's door
def _lan_addresses():
    found = set()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:      # no packet is sent
            s.connect(("192.0.2.1", 9))
            found.add(s.getsockname()[0])
    except OSError:
        pass                    # no network: no LAN address from this route
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            found.add(info[4][0])
    except OSError:
        pass                    # the PC's name doesn't resolve: use what we found above
    return [a for a in found if not ipaddress.ip_address(a).is_loopback]


def ollama_exposed(settings=None, port=11434, timeout=0.4):
    """A warning (str) if Ollama could be used from other devices, else None."""
    host_env = os.environ.get("OLLAMA_HOST", "")
    if host_env and not re.match(r"^(?:https?://)?(?:127\.0\.0\.1|localhost|\[?::1\]?)(?::\d+)?/?$", host_env):
        return (f"OLLAMA_HOST is set to {host_env}: Ollama listens beyond this PC, so other devices on your "
                "network could use it. Remove OLLAMA_HOST (or set it to 127.0.0.1) and restart Ollama.")
    configured = str(((settings or {}).get("llm") or {}).get("host") or "")
    if configured and not re.search(r"127\.0\.0\.1|localhost|\[?::1\]?", configured):
        return f"llm: host is {configured}: Jarvis would send what you say to another machine."
    for address in _lan_addresses():
        try:
            with socket.create_connection((address, port), timeout=timeout):
                return (f"Ollama answers on {address}:{port}, so other devices on your network could use it. "
                        "In the Ollama app's settings, turn off 'Expose Ollama to the network', or remove "
                        "OLLAMA_HOST, then restart Ollama.")
        except OSError:
            continue
    return None


# ---------------------------------------------------------------------------------------- command line
def main(argv):
    command = (argv or ["check"])[0]
    if command == "set-pin":
        first = getpass.getpass("New PIN (4-12 digits, not shown): ")
        if getpass.getpass("Same PIN again: ") != first:
            print("They didn't match. Nothing changed.")
            return 1
        try:
            set_pin(first)
        except ValueError as e:
            print(e)
            return 1
        print(f"PIN saved (only a salted hash, in {PIN_FILE}). To use it, set  security: confirm_risky: pin  "
              "in config.local.yaml.")
        return 0
    if command == "remove-pin":
        pin_path().unlink(missing_ok=True)
        print("PIN removed. Risky actions ask for a click on screen.")
        return 0
    from agent import guardrails  # noqa: PLC0415
    from agent.settings import load_settings  # noqa: PLC0415
    problems = []
    exposed = ollama_exposed(load_settings())
    print(exposed or "Ollama only answers this PC.")
    problems += [exposed] if exposed else []
    sealed, message = guardrails.integrity()
    print(message)
    problems += [] if sealed else [message]
    ok, message = guardrails.verify(ROOT / "logs" / "audit.jsonl")
    print(message)
    problems += [] if ok else [message]
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
