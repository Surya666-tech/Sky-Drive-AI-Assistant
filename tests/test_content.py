"""pytest runs the free checks on every FAQ page, plus the D23 anchor guard.

  - content checks a-g (scripts/check_content.py)
  - reading level, grade 8 or lower (scripts/check_readability.py)
  - tests/anchors.csv is unchanged (D23)

Run from the repo root:
    .venv/bin/pytest
"""
from __future__ import annotations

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


@pytest.mark.parametrize("path", PAGES, ids=PAGE_IDS)
def test_page_reading_level(path):
    score = check_readability.score_page(path)
    assert not score.flagged, (
        f"{score.page_id}: grade {score.grade:.1f}, target {check_readability.MAX_GRADE:g} or lower"
    )


def test_anchor_cases_unchanged():
    """D23: tests/anchors.csv stays unchanged in every run."""
    expected = (ROOT / "tests" / "anchors.sha256").read_text(encoding="utf-8").split()[0]
    actual = hashlib.sha256((ROOT / "tests" / "anchors.csv").read_bytes()).hexdigest()
    assert actual == expected, (
        "tests/anchors.csv changed. D23 says anchors stay unchanged. "
        "If the change is on purpose, log a decision in docs/DECISIONS.md and update tests/anchors.sha256."
    )
