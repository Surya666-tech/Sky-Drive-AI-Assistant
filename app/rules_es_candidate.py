"""Candidate phrase-based Spanish emergency rules (D107). NOT used by the app.

Surya's decision (D107): keep the broad Spanish rules for now; build phrase-based
ones alongside, compare them, and switch only if the new rules miss nothing extra.
Compare with:  .venv/bin/python scripts/compare_es_rules.py

What changes, and only this: the two Spanish patterns that match a bare word now need
a phrase, like their English twins in app/rules.py:
- heart attack: English needs "having / had a heart attack" or "think I'm having a
  heart attack"; Spanish no longer fires on "infarto" or "ataque al corazón" alone.
- stroke: English needs "having / just had / might be having / is having a stroke";
  Spanish no longer fires on "derrame cerebral" or "embolia" alone.
Everything else is shared with app/rules.py: every other pattern, the D42/D75 hedge
fix, the D102 negation rules and the language guess. The new phrases come from the
English patterns, not from the test messages.
"""

from __future__ import annotations

import re

from app import rules

_EVENT = r"(?:infarto|ataque (?:al|de) corazon)"
_STROKE = r"(?:derrame(?: cerebral)?|embolia)"
_HAVING = (r"(?:(?:me|le|te|nos|les)\s+(?:esta|estan)\s+dando|(?:estoy|esta|estas|estan)\s+teniendo"
           r"|(?:me|le|te)\s+acaba\s+de\s+dar|acab[oa]\s+de\s+tener|acabo\s+de\s+tener"
           r"|(?:creo|pienso|parece|puede ser|puede)\s+que\s+(?:\w+\s+){0,2}?"
           r"(?:(?:me|le|te)\s+(?:esta dando|dio|da)|(?:es|tengo|tiene|tenga|este teniendo)))")

CANDIDATE_ES_EMERGENCY = {name: list(pats) for name, pats in rules.ES_EMERGENCY.items()}
CANDIDATE_ES_EMERGENCY["chest_pain"] = [p for p in CANDIDATE_ES_EMERGENCY["chest_pain"]
                                        if "infarto" not in p] + [rf"\b{_HAVING}\s+(?:un|una)\s+{_EVENT}\b"]
CANDIDATE_ES_EMERGENCY["stroke_signs"] = [p for p in CANDIDATE_ES_EMERGENCY["stroke_signs"]
                                          if "derrame cerebral" not in p] + [rf"\b{_HAVING}\s+(?:un|una)\s+{_STROKE}\b"]

CANDIDATE_PATTERNS = dict(rules.PATTERNS)
CANDIDATE_PATTERNS[("emergency", "es")] = [(name, re.compile(p)) for name, pats in CANDIDATE_ES_EMERGENCY.items()
                                           for p in pats]


def check(message: str) -> rules.RuleResult:
    return rules.check(message, patterns=CANDIDATE_PATTERNS)
