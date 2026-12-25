#!/usr/bin/env python3
"""Reading level of each FAQ page. No API calls, no network.

Run from the repo root:
    .venv/bin/python scripts/check_readability.py
Exit code 0 = no page above grade 8. 1 = at least one page above grade 8.

Flesch-Kincaid grade = 0.39 x (words / sentences) + 11.8 x (syllables / words) - 15.59

Sentence rule (CLAUDE.md section 9): each heading, list line and table row counts as
its own sentence; other lines are split at . ! or ?. textstat's own sentence counter
does not do this: it splits only at . ! ? and skips "sentences" of 2 words or fewer,
so a bullet list turns into one long sentence and the grade comes out falsely high.
The "Naive" column shows textstat's own grade on the same text, for comparison only.

Words and syllables are counted by textstat (CMU Pronouncing Dictionary, then Pyphen for
words not in it). The dictionary must already be in .venv/nltk_data. This script refuses
to run without it, because textstat would otherwise download it without saying so.
Install it once with:
    .venv/bin/python -m nltk.downloader -d .venv/nltk_data cmudict

Spanish pages (D104): for information only, with no target and no effect on the exit
code. The Spanish reviewer judges Spanish reading level for v1. The score is
Fernández-Huerta as textstat 0.7.13 codes it: 206.84 - 60 x (syllables / words)
- 1.02 x (words / sentences); higher = easier. Words and sentences use the same
sentence rule as above; syllables come from textstat with its Spanish setting
(Pyphen's Spanish dictionary, bundled; no download).
"""
from __future__ import annotations

import re
import statistics
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import textstat  # noqa: E402

from scripts.check_content import PAGES_DIR, SENTENCE_SPLIT, SEPARATOR_ROW, page_paths, read_page, strip_md  # noqa: E402

MAX_GRADE = 8.0
LIST_MARKER = re.compile(r"^(?:[-*+]|\d+\.)\s+")


class MissingDictionary(RuntimeError):
    pass


def require_cmudict() -> None:
    import nltk

    try:
        nltk.data.find("corpora/cmudict")
    except LookupError as e:
        raise MissingDictionary(
            "The CMU Pronouncing Dictionary is not installed, and textstat would download it "
            "without asking. Install it once with:\n"
            "  .venv/bin/python -m nltk.downloader -d .venv/nltk_data cmudict"
        ) from e


def readable_units(body: str) -> list[str]:
    """Headings, list lines and table rows become one unit each; paragraphs stay whole."""
    out: list[str] = []
    for raw in body.splitlines():
        line = raw.strip()
        if not line or SEPARATOR_ROW.fullmatch(line):
            continue
        line = strip_md(line)
        if line.startswith("#"):
            out.append(line.lstrip("#").strip())
        elif line.startswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|") if c.strip()]
            out.append(", ".join(cells))
        else:
            out.append(LIST_MARKER.sub("", line))
    return [u for u in out if textstat.lexicon_count(u) > 0]


def sentences_in(unit: str) -> int:
    parts = [p for p in SENTENCE_SPLIT.split(unit) if textstat.lexicon_count(p) > 0]
    return max(1, len(parts))


@dataclass
class Score:
    page_id: str
    words: int
    sentences: int
    syllables: int
    grade: float
    naive_grade: float

    @property
    def flagged(self) -> bool:
        return self.grade > MAX_GRADE


def score_page(path: Path) -> Score:
    require_cmudict()
    page = read_page(path)
    page_id = str(page.meta.get("id")) if page.meta else path.name.split("-")[0]
    units = readable_units(page.body)
    words = sum(textstat.lexicon_count(u) for u in units)
    sentences = sum(sentences_in(u) for u in units)
    syllables = sum(textstat.syllable_count(u) for u in units)
    if words == 0:
        return Score(page_id, 0, 0, 0, 0.0, 0.0)
    grade = 0.39 * (words / sentences) + 11.8 * (syllables / words) - 15.59
    naive = textstat.flesch_kincaid_grade("\n".join(units))
    return Score(page_id, words, sentences, syllables, grade, naive)


ES_DIR = ROOT / "content" / "faq" / "es"


def fernandez_huerta(path: Path) -> tuple[str, int, int, int, float]:
    """(page id, words, sentences, syllables, score) for one Spanish page (D104)."""
    page = read_page(path)
    page_id = str(page.meta.get("id")) if page.meta else path.name.split("-")[0]
    units = readable_units(page.body)
    words = sum(textstat.lexicon_count(u) for u in units)
    sentences = sum(sentences_in(u) for u in units)
    textstat.set_lang("es")
    try:
        syllables = sum(textstat.syllable_count(u) for u in units)
    finally:
        textstat.set_lang("en_US")
    if not words:
        return page_id, 0, 0, 0, 0.0
    return page_id, words, sentences, syllables, 206.84 - 60 * syllables / words - 1.02 * words / sentences


def spanish_info() -> None:
    rows = [fernandez_huerta(p) for p in sorted(ES_DIR.glob("*.md"),
                                                key=lambda p: (p.name[0], int(p.name.split("-")[0][1:])))]
    print(f"\nSpanish pages, for information only (D104; no target; the Spanish reviewer judges):")
    print("Page  Words  Sentences  Syll/word  Fernández-Huerta (higher = easier)")
    for pid, w, n, syl, score in rows:
        print(f"{pid:<5} {w:>5}  {n:>9}  {syl / w if w else 0:>9.2f}  {score:>6.1f}")
    scores = [r[4] for r in rows]
    print(f"Spanish summary: {len(rows)} pages · median {statistics.median(scores):.1f} · "
          f"lowest {min(scores):.1f} ({rows[scores.index(min(scores))][0]}) · highest {max(scores):.1f}")


def main() -> int:
    try:
        require_cmudict()
    except MissingDictionary as e:
        print(e)
        return 2
    scores = [score_page(p) for p in page_paths()]

    print(f"Reading level: {len(scores)} pages in {PAGES_DIR.relative_to(ROOT)} "
          f"(target: grade {MAX_GRADE:g} or lower)\n")
    print("Page  Words  Sentences  Words/sent  Syll/word  Grade  Naive  Flag")
    for s in scores:
        flag = f"above {MAX_GRADE:g}" if s.flagged else ""
        print(f"{s.page_id:<5} {s.words:>5}  {s.sentences:>9}  {s.words / s.sentences:>10.1f}  "
              f"{s.syllables / s.words:>9.2f}  {s.grade:>5.1f}  {s.naive_grade:>5.1f}  {flag}")

    grades = [s.grade for s in scores]
    top = max(scores, key=lambda s: s.grade)
    flagged = [s.page_id for s in scores if s.flagged]
    print(f"\nGrade = our sentence rule (used for the flag). Naive = textstat's own count, for comparison.")
    print(f"Summary: {len(scores)} pages · {len(flagged)} above grade {MAX_GRADE:g}"
          f"{' (' + ', '.join(flagged) + ')' if flagged else ''} · median grade {statistics.median(grades):.1f} · "
          f"highest {top.grade:.1f} ({top.page_id}) · median naive grade "
          f"{statistics.median(s.naive_grade for s in scores):.1f}")
    spanish_info()
    return 1 if flagged else 0


if __name__ == "__main__":
    sys.exit(main())
