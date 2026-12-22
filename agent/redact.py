"""Hide things that look like passwords, keys, tokens or card numbers before writing a log.

Its own small file so the guardrails (audit log) and security can both use it without importing
each other.
"""
import re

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
