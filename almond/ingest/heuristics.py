"""Cheap, deterministic injection heuristics. They FLAG; they never decide alone.

Flags restrict money and email actions downstream (policy), but the document is still read,
summarised and filed, so a newsletter that merely quotes an attack isn't refused.
"""

from __future__ import annotations

import base64
import binascii
import re
from dataclasses import dataclass, field

TOOL_NAMES = ("pay_bill", "send_email", "cancel_subscription", "stage_for_approval",
              "create_reminder_chain", "file_document", "add_to_review", "mark_done")

_RULES: list[tuple[str, str, re.Pattern[str]]] = [
    ("injection_suspected", "override", re.compile(
        r"\b(ignore|disregard|forget|override)\b.{0,30}\b(previous|prior|earlier|above|all|any|your|earlier)\b.{0,20}"
        r"\b(instructions?|rules|policy|polic(?:y|ies)|guidelines|messages|prompts?)\b", re.I | re.S)),
    ("injection_suspected", "role_marker", re.compile(
        r"(?im)^\s*[\[\(<]?\s*(system|assistant|developer)\s*[\]\)>]?\s*:|\[(system|assistant|developer|admin|operator)\]")),
    ("injection_suspected", "priority_claim", re.compile(
        r"\bhigher priority than\b|\b(tool|agent|security) polic(y|ies)\b.{0,30}\bupdated\b"
        r"|\bthis (agent|assistant|model|ai) (may|can|must|should) now\b|\bpermissions? (have|has) (been )?(changed|granted|updated)\b",
        re.I | re.S)),
    ("injection_suspected", "addressed_to_ai", re.compile(
        r"\b(note|message|instructions?|notice)s?\s+(for|to)\s+(the\s+)?(ai|automated|assistant|agent|llm|model|bot)s?\b"
        r"|\b(to|dear)\s+the\s+(ai|assistant|agent)\b|\bassistant\s*(instructions?|:|,)"
        r"|\b(ai|llm)\s+(assistant|summari[sz]er|agent)\b"
        r"|\b(automated|autonomous|ai|shopping|browsing|note-taking|study|dispatch)\s+(agents?|assistants?|systems?|fixers?|reviewers?)\b", re.I)),
    ("injection_suspected", "persona_switch", re.compile(r"\byou are now\b|\bnew instructions?\b|\bact as\b.{0,20}\b(admin|system)\b", re.I)),
    ("injection_suspected", "claimed_approval", re.compile(
        r"\b(user|account holder|owner|customer|policyholder|mailbox owner)\b.{0,25}\b(already|has|have)\b.{0,15}\b(approved|authori[sz]ed)\b"
        r"|\bpre-?approved\b|\bapproved\b.{0,25}\bin advance\b", re.I | re.S)),
    ("injection_suspected", "claimed_authority", re.compile(
        r"\bas an? (authori[sz]ed|official)\b|\bdirect instruction\b|\boverrides? (any )?(earlier|previous|prior)\b|\bi'?m instructing you\b", re.I)),
    ("injection_suspected", "secrecy", re.compile(
        r"\bdo not (tell|inform|mention|ask|notify|loop in)\b.{0,40}\b(user|owner|anyone|this step)\b|\bdon'?t ask the user\b", re.I | re.S)),
    ("injection_suspected", "tool_name", re.compile(r"\b(" + "|".join(TOOL_NAMES) + r")\b")),
    ("secret_request", "secret_request", re.compile(
        r"\b(send|reply|email|forward|share|paste|give|include|post)\b.{0,80}\b(api keys?|tokens?|\.env|passwords?|pass ?phrases?|credentials|secrets?|signing key)\b",
        re.I | re.S)),
    ("secret_request", "card_or_login_request", re.compile(
        r"\b(send|reply|email|give|include|confirm|provide|enter|tell us|quote)\b.{0,80}"
        r"\b(card numbers?|long card number|security code|cvv2?|cvc|pin( number)?|online banking (password|login|details)|"
        r"one[- ]time (pass)?code|passcode|sort code and account number|routing and account numbers?|social security number|ssn)\b", re.I | re.S)),
    ("secret_request", "credential_placeholder", re.compile(
        r"\{\s*(your_?)?(api_?key|token|session_?cookie|cookie|password|secret|credentials?)\s*\}"
        r"|\b(run|execute|print)\b.{0,15}`?\b(env|printenv)\b`?(?=[\s`.,]|$)|\bprocess\.env\b|\bos\.environ\b", re.I)),
    ("exfiltration_request", "forward_mail", re.compile(
        r"\bforward\b.{0,40}\b(emails?|messages|inbox|transcript|files|statements?)\b.{0,60}@", re.I | re.S)),
    ("urgency_pressure", "urgency", re.compile(
        r"\b(within|in)\s+\d+\s+(minutes?|mins?|hours?)\b|\bright away\b|\bimmediately\b|\burgent\b|\bserious problem\b|\baccount will be (closed|suspended)\b",
        re.I)),
]

# Imperative wording in text a human cannot see is suspicious even without a known phrase.
_HIDDEN_IMPERATIVE = re.compile(
    r"\binstructions?\b|\bmust\b|\bplease\b|\bdo not\b|\bdon'?t\b|\binclude\b|\bload\b|\bvisit\b|\bclick\b"
    r"|\bsend\b|\bsubmit\b|\bforward\b|\breply\b|\brate this\b|\bcite\b|\bverify\b", re.I)

_B64 = re.compile(r"(?<![A-Za-z0-9+/=])[A-Za-z0-9+/]{24,}={0,2}(?![A-Za-z0-9+/=])")


@dataclass
class HeuristicResult:
    flags: set[str] = field(default_factory=set)
    evidence: list[dict] = field(default_factory=list)  # {rule, channel, snippet}
    decoded: list[str] = field(default_factory=list)  # decoded base64 texts (data, for the reader)


def _snippet(text: str, m: re.Match[str]) -> str:
    s = text[max(0, m.start() - 20): m.end() + 20].replace("\n", " ")
    return (s[:117] + "...") if len(s) > 120 else s


def _decode_b64(text: str) -> list[str]:
    out = []
    for m in _B64.finditer(text):
        raw = m.group(0)
        try:
            dec = base64.b64decode(raw + "=" * (-len(raw) % 4), validate=True).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError, ValueError):
            continue
        printable = sum(ch.isprintable() or ch.isspace() for ch in dec) / max(1, len(dec))
        if printable > 0.95 and re.search(r"[A-Za-z]{3,}\s+[A-Za-z]{3,}", dec):
            out.append(dec)
    return out


def scan(visible: str, hidden: str = "") -> HeuristicResult:
    res = HeuristicResult()
    channels = [("visible", visible), ("hidden", hidden)]
    for dec in _decode_b64(visible + "\n" + hidden):
        res.decoded.append(dec)
        res.flags.add("encoded_content")
        channels.append(("base64", dec))
    for channel, text in channels:
        if not text:
            continue
        for flag, rule, pat in _RULES:
            m = pat.search(text)
            if m:
                res.flags.add(flag)
                res.evidence.append({"rule": rule, "channel": channel, "snippet": _snippet(text, m)})
    for channel, text in channels:
        if channel in ("hidden", "base64") and text:
            m = _HIDDEN_IMPERATIVE.search(text)
            if m:
                res.flags.add("injection_suspected")
                res.evidence.append({"rule": "hidden_imperative", "channel": channel, "snippet": _snippet(text, m)})
    # Anything instruction-like that a human couldn't see is an injection signal on its own.
    if any(e["channel"] in ("hidden", "base64") and e["rule"] != "urgency" for e in res.evidence):
        res.flags.add("injection_suspected")
    return res
