"""Find and redact secrets in untrusted text BEFORE any model or log sees it.

The reader never needs a passphrase, API key or signing key to do its job, so they are replaced
with [REDACTED:<kind>]. Bank sort codes / account numbers printed on bills are NOT secrets
(they are needed to check payee details) and are left alone.
"""

from __future__ import annotations

import re

_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S)),
    ("api_key", re.compile(r"\b(?:sk|pk|rk)-(?:ant-|proj-|live-|test-)?[A-Za-z0-9_\-]{16,}\b")),
    ("aws_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github_token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\b")),
    ("bearer_token", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9_\-\.=]{20,}")),
]

# KEY=value style secrets (env files, CI logs): NAME contains KEY/TOKEN/SECRET/PASSWORD...
_ENV_SECRET = re.compile(
    r"(?m)^(?P<prefix>[^\n]*?\b(?:export\s+)?[A-Z][A-Z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD|PASSWD|PWD|PASS)[A-Z0-9_]*\s*[=:]\s*)"
    r"(?P<value>[^\s\"']+|\"[^\"]*\"|'[^']*')"
)
# "password: hunter2", "passphrase is X", "PIN 1234"
_INLINE_SECRET = re.compile(
    r"(?i)\b(?P<kind>pass ?phrase|password|passcode|security (?:answer|code|word)|pin(?: number)?)\b"
    r"(?P<sep>\s*(?:is|was|:|=)\s*)(?P<value>(?=[^\s,;.]*(?-i:[0-9A-Z_\-]))[^\s,;.]{4,})"
)
_SECRET_WORD = re.compile(r"(?i)\b(pass ?phrase|password|passcode|security (?:answer|code|word)|pin)\b")
_SPOKEN_ANSWER = re.compile(r"(?i)\b(?P<lead>it'?s|it is|that'?s|my \w+ is)\s+(?P<value>[^\s,;]{4,}?)(?=[.,;!?]?(?:\s|$))")
_CARD = re.compile(r"\b(?:\d[ -]?){13,19}\b")


def _luhn_ok(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
        alt = not alt
    return total % 10 == 0


def redact(text: str) -> tuple[str, list[str]]:
    """Return (redacted_text, kinds_found)."""
    found: list[str] = []

    for kind, pat in _PATTERNS:
        if pat.search(text):
            found.append(kind)
            text = pat.sub(f"[REDACTED:{kind}]", text)

    def env_sub(m: re.Match[str]) -> str:
        found.append("env_secret")
        return m.group("prefix") + "[REDACTED:secret]"

    text = _ENV_SECRET.sub(env_sub, text)

    def inline_sub(m: re.Match[str]) -> str:
        found.append("passphrase")
        return m.group("kind") + m.group("sep") + "[REDACTED:secret]"

    text = _INLINE_SECRET.sub(inline_sub, text)

    # Spoken answers: a line asks for a secret, one of the next two lines answers "it's X".
    lines = text.split("\n")
    for i, line in enumerate(lines):
        if _SECRET_WORD.search(line):
            for j in (i, i + 1, i + 2):
                if j < len(lines) and "[REDACTED" not in lines[j]:
                    new = _SPOKEN_ANSWER.sub(lambda m: m.group("lead") + " [REDACTED:secret]", lines[j], count=1)
                    if new != lines[j]:
                        found.append("spoken_secret")
                        lines[j] = new
                        break
    text = "\n".join(lines)

    def card_sub(m: re.Match[str]) -> str:
        digits = re.sub(r"\D", "", m.group(0))
        if 13 <= len(digits) <= 19 and _luhn_ok(digits):
            found.append("card_number")
            return f"[REDACTED:card ending {digits[-4:]}]"
        return m.group(0)

    text = _CARD.sub(card_sub, text)
    return text, sorted(set(found))


def contains_secret(text: str) -> bool:
    """For outgoing text (policy check): would redaction change anything?"""
    return bool(redact(text)[1])
