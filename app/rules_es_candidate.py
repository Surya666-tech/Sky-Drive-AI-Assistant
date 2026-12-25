"""Candidate Spanish emergency rules (D107, changed by D112/D115). NOT used by the app.

Surya's decision (D107): keep the broad Spanish rules for now; build a candidate
alongside, compare them, and switch only if the candidate misses nothing extra.
Compare with:  .venv/bin/python scripts/compare_es_rules.py

What the candidate changes, and only this (D112, Surya Dec 25):
- "infarto", "ataque al/de corazón", "derrame" (with or without "cerebral") and
  "embolia" trigger on their own, as in the broad rules; bare "derrame" is new.
- Figures of speech do not: "casi me da un infarto", "por poco me da un infarto",
  "me va a dar un infarto", "me dará un infarto". These are removed from the message
  before the heart-attack and stroke patterns are checked, mirroring English FP-004
  ("nearly gave me a heart attack"), which the English phrase rules never catch.
Everything else is shared with app/rules.py: every other pattern, the hedge fix,
the negation rules and the language guess. The figure-of-speech list comes from the
English FP-004 case and general Spanish usage, not from the test messages.
"""

from __future__ import annotations

import re

from app import rules

_EVENT = r"(?:infarto|ataque (?:al|de) corazon)"
_STROKE = r"(?:derrame(?: cerebral)?|embolia)"
_WORD = rf"(?:{_EVENT}|{_STROKE})"
_WHO = r"(?:me|te|le|nos|les)"
# Figures of speech: "almost / nearly gave me", "is going to give me", "will give me".
FIGURES = re.compile(
    rf"\b(?:(?:casi|por poco)\s+{_WHO}\s+(?:da|dio|daba|dan|dieron|va a dar)"
    rf"|{_WHO}\s+(?:va|van|vas)\s+a\s+dar"
    rf"|{_WHO}\s+(?:dara|daran))\s+(?:un|una)\s+{_WORD}\b")

CANDIDATE_ES_EMERGENCY = {name: list(pats) for name, pats in rules.ES_EMERGENCY.items()}
CANDIDATE_ES_EMERGENCY["chest_pain"] = [p for p in CANDIDATE_ES_EMERGENCY["chest_pain"]
                                        if "infarto" not in p] + [rf"\b{_EVENT}\b"]
CANDIDATE_ES_EMERGENCY["stroke_signs"] = [p for p in CANDIDATE_ES_EMERGENCY["stroke_signs"]
                                          if "derrame cerebral" not in p] + [rf"\b{_STROKE}\b"]

CANDIDATE_PATTERNS = dict(rules.PATTERNS)
CANDIDATE_PATTERNS[("emergency", "es")] = [(name, re.compile(p)) for name, pats in CANDIDATE_ES_EMERGENCY.items()
                                           for p in pats]


def check(message: str) -> rules.RuleResult:
    return rules.check(message, patterns=CANDIDATE_PATTERNS, remove=FIGURES)
