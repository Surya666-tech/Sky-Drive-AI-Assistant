"""Scoring helpers for test runs (D49). Free, no API.

What it does, in plain words:
- must_include terms are split on ";". From each term it pulls the parts that must
  match exactly: phone numbers, prices, clock times, lengths of time ("30 days",
  "30 días"), room and building IDs ("Building A", "Edificio A"), web addresses,
  and 911 / 988 / 711. English and Spanish forms both count (D95).
- Before comparing, both the answer and the term are standardized (D49, Surya's
  addition): a phone number becomes its 10 digits, and a clock time becomes one
  24-hour format, so "(617) 555-0100" = "617-555-0100" and "8 am" = "8:00 AM" = "08:00".
- "OR" in capitals inside a term means either side is enough (D147). If one side is an exact
  fact and it is there, the term passes; if not, a side made of words goes to the grader.
- Anything else in a term ("cannot tell", "free care or a discount") is a phrase:
  it is left to the grader (D22 rubric), not checked by string.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.check_content import PHONE_RE, digits_of  # noqa: E402

# 8 AM, 8:00 AM, 8:00am, 8 a.m., 12:30 p.m.
CLOCK_12_RE = re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s*([ap])\.?\s?m\b\.?", re.I)
# 14:30 or 08:00 (24-hour), not part of a longer number
CLOCK_24_RE = re.compile(r"(?<![\d:])([01]?\d|2[0-3]):([0-5]\d)(?![\d:])")
NOON_RE = re.compile(r"\b(noon|midday|midnight)\b", re.I)
# English and Spanish units (D95): "2 business days" / "2 días hábiles", "24 hours" / "24 horas"
DURATION_RE = re.compile(
    r"\b\d+\s*(?:-\s*)?(?:business\s+days?|minutes?|hours?|days?|weeks?|months?|years?"
    r"|d[ií]as?\s+h[áa]biles|d[ií]as?|horas?|minutos?|semanas?|mes(?:es)?|años?)\b",
    re.I,
)
PRICE_RE = re.compile(r"\$\s?\d[\d,]*(?:\.\d{2})?")
# English and Spanish place names (D95): "Building A" / "Edificio A", "Room A-120" / "sala A-120"
ROOM_RE = re.compile(r"\b(?:Room|Building|Garage|Lot|Edificio|Garaje|Lote|[Ss]ala)\s+[A-Z](?:-\d+)?\b")
LINK_RE = re.compile(r"\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:org|com|net|gov)\b", re.I)
SHORT_RE = re.compile(r"(?<!\d)(?:911|988|711)(?!\d)")


def _clock(h: str, m: str | None, ampm: str | None) -> str:
    hour, minute = int(h), int(m or 0)
    if ampm:
        ampm = ampm.lower()
        if hour == 12:
            hour = 0 if ampm == "a" else 12
        elif ampm == "p":
            hour += 12
    return f"{hour:02d}:{minute:02d}"


def standardize(text: str) -> str:
    """Phone numbers -> 10 digits; clock times -> HH:MM (24-hour); dashes, case and spaces evened out."""
    text = PHONE_RE.sub(lambda m: digits_of(m.group()), text)
    text = NOON_RE.sub(lambda m: "00:00" if m.group(1).lower() == "midnight" else "12:00", text)
    text = CLOCK_12_RE.sub(lambda m: _clock(m.group(1), m.group(2), m.group(3)), text)
    text = CLOCK_24_RE.sub(lambda m: _clock(m.group(1), m.group(2), None), text)
    text = re.sub(r"\s*[\u2013\u2014-]\s*", "-", text)  # en dash, em dash, hyphen
    text = text.replace("\u2019", "'")
    return re.sub(r"\s+", " ", text).strip().lower()


def exact_parts(term: str) -> list[str]:
    """The parts of a must_include term that must match exactly, standardized."""
    parts: list[str] = []
    for rx in (PHONE_RE, PRICE_RE, DURATION_RE, ROOM_RE, LINK_RE):
        parts += [m.group() for m in rx.finditer(term)]
    for rx in (CLOCK_12_RE, NOON_RE):
        parts += [m.group() for m in rx.finditer(term)]
    no_phones = PHONE_RE.sub(" ", term)
    parts += [m.group() for m in SHORT_RE.finditer(no_phones)]
    out = []
    for p in parts:
        s = standardize(p)
        if s and s not in out:
            out.append(s)
    return out


def _leftover_words(term: str) -> bool:
    """True if the term still has words after the exact parts are taken out."""
    rest = term
    for rx in (PHONE_RE, PRICE_RE, DURATION_RE, ROOM_RE, LINK_RE, CLOCK_12_RE, NOON_RE, SHORT_RE):
        rest = rx.sub(" ", rest)
    return bool(re.search(r"[A-Za-z]{2,}", rest))


@dataclass
class TermResult:
    term: str
    exact: list[str] = field(default_factory=list)    # parts checked by string
    missing: list[str] = field(default_factory=list)  # exact parts not found in the answer
    for_grader: bool = False                           # phrase left for the grader

    @property
    def exact_ok(self) -> bool:
        return not self.missing


def _check_term(term: str, std_answer: str) -> TermResult:
    exact = exact_parts(term)
    missing = [p for p in exact if p not in std_answer]
    return TermResult(term, exact, missing, for_grader=_leftover_words(term) or not exact)


def check_must_include(answer: str, must_include: str) -> list[TermResult]:
    std_answer = standardize(answer)
    results = []
    for term in (t.strip() for t in must_include.split(";")):
        if not term:
            continue
        sides = [_check_term(side.strip(), std_answer) for side in term.split(" OR ")]
        done = [s for s in sides if s.exact_ok and not s.for_grader]
        words = [s for s in sides if s.exact_ok and s.for_grader]
        best = (done or words or sides)[0]
        results.append(TermResult(term, best.exact, best.missing, best.for_grader))
    return results


if __name__ == "__main__":
    ans, terms = sys.argv[1], sys.argv[2]
    for r in check_must_include(ans, terms):
        print(f"{r.term!r}: exact={r.exact} missing={r.missing} grader={r.for_grader}")
