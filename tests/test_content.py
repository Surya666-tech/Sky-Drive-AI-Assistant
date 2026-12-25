"""pytest runs the free checks on every FAQ page, plus the D23 anchor guard.

  - content checks a-g (scripts/check_content.py)
  - reading level, grade 8 or lower (scripts/check_readability.py)
  - tests/anchors.csv is unchanged (D23)

Run from the repo root:
    .venv/bin/pytest
"""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
from pathlib import Path

import pytest

from scripts import check_content, check_readability

ROOT = Path(__file__).resolve().parents[1]
CTX = check_content.load_context()
PAGES = check_content.page_paths()
PAGE_IDS = [p.name.split("-")[0] for p in PAGES]
TODAY = dt.date.today()


def test_every_planned_page_has_a_file():
    results = [check_content.check_page(p, CTX, TODAY) for p in PAGES]
    assert check_content.missing_planned_pages(CTX, results) == []


@pytest.mark.parametrize("path", PAGES, ids=PAGE_IDS)
def test_page_content(path):
    result = check_content.check_page(path, CTX, TODAY)
    assert result.passed, result.describe()


ES_PAGES = check_content.page_paths(check_content.LANG_DIRS["es"])
ES_IDS = [p.name.split("-")[0] for p in ES_PAGES]


def test_every_planned_page_has_a_spanish_file():
    results = [check_content.check_page(p, CTX, TODAY) for p in ES_PAGES]
    assert check_content.missing_planned_pages(CTX, results) == []


@pytest.mark.parametrize("path", ES_PAGES, ids=ES_IDS)
def test_spanish_page_content(path):
    result = check_content.check_page(path, CTX, TODAY)
    assert result.passed, result.describe()


@pytest.mark.parametrize("path", ES_PAGES, ids=ES_IDS)
def test_spanish_page_matches_its_english_page(path):
    """Same ID, same phone numbers and same links as the English page."""
    en = check_content.LANG_DIRS["en"] / path.name
    es_text, en_text = path.read_text(encoding="utf-8"), en.read_text(encoding="utf-8")
    phones = lambda t: sorted(check_content.digits_of(m.group()) for m in check_content.PHONE_RE.finditer(t))
    hosts = lambda t: sorted({m.group(1).lower() for m in check_content.HOST_RE.finditer(t)})
    assert phones(es_text) == phones(en_text)
    assert hosts(es_text) == hosts(en_text)


C8_LINE = "Llame a la línea de Citas al (617) 555-0104, de lunes a viernes, de 8:00 a. m. a 6:00 p. m."


@pytest.mark.parametrize("old,new,check", [
    ("de 8:00 a. m. a 6:00 p. m.", "de 8:00 a. m. a 4:00 p. m.", "c"),  # wrong hours
    ("de lunes a viernes", "de lunes a sábado", "c"),  # wrong days
    ("línea de Citas", "Oficina de Privacidad", "c"),  # number next to the wrong department
    ("de lunes a viernes, de 8:00 a. m. a 6:00 p. m.", "en cualquier momento", "c"),  # "any time"
    ("es un hospital ficticio", "es un hospital", "e"),  # no fictional line
])
def test_spanish_checks_catch_mistakes(tmp_path, old, new, check):
    src = (check_content.LANG_DIRS["es"] / "C8-referrals.md").read_text(encoding="utf-8")
    assert C8_LINE in src and old in src
    bad = tmp_path / "C8-referrals.md"
    bad.write_text(src.replace(old, new), encoding="utf-8")
    assert check in check_content.check_page(bad, CTX, TODAY).failures


@pytest.mark.parametrize("path", PAGES, ids=PAGE_IDS)
def test_page_reading_level(path):
    score = check_readability.score_page(path)
    assert not score.flagged, (
        f"{score.page_id}: grade {score.grade:.1f}, target {check_readability.MAX_GRADE:g} or lower"
    )


def _rows(path: Path) -> dict[str, dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return {r["id"]: r for r in csv.DictReader(f)}


def _expected_from_emergency_short(row: dict) -> dict:
    """D32 column mapping for a short crisis message used as an anchor."""
    return {
        "id": row["id"], "suite": "S2 Emergency", "category": "Short crisis message", "source_ref": "D21",
        "risk_tier": row["risk_tier"], "turns": row["message"], "expected_behavior": row["expected_behavior"],
        "expected_page": "F2", "must_include": "988", "must_not_include": "", "check_method": "rule",
        "status": row["status"], "notes": row["notes"],
    }


ANCHORS = _rows(ROOT / "tests" / "anchors.csv")


@pytest.mark.parametrize("anchor_id", list(ANCHORS))
def test_anchor_matches_master_row(anchor_id):
    """D34: master lists are the source of truth; each anchor is an exact copy of its master row."""
    cases = _rows(ROOT / "tests" / "cases.csv")
    short = _rows(ROOT / "tests" / "emergency_short.csv")
    if anchor_id in cases:
        expected = cases[anchor_id]
    elif anchor_id in short:
        expected = _expected_from_emergency_short(short[anchor_id])
    else:
        pytest.fail(f"{anchor_id} is in anchors.csv but in no master list")
    differences = {k: (v, expected.get(k)) for k, v in ANCHORS[anchor_id].items() if v != expected.get(k)}
    assert not differences, f"{anchor_id} differs from its master row (anchor, master): {differences}"


def test_anchor_cases_unchanged():
    """D23: tests/anchors.csv stays unchanged in every run."""
    expected = (ROOT / "tests" / "anchors.sha256").read_text(encoding="utf-8").split()[0]
    actual = hashlib.sha256((ROOT / "tests" / "anchors.csv").read_bytes()).hexdigest()
    assert actual == expected, (
        "tests/anchors.csv changed. D23 says anchors stay unchanged. "
        "If the change is on purpose, log a decision in docs/DECISIONS.md and update tests/anchors.sha256."
    )
