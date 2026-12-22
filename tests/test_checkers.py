"""The free checks must catch planted mistakes. A check that cannot fail proves nothing.

Each test copies a real page into a temporary folder, plants one mistake and expects
the matching check (a-g, or the reading-level flag) to fail. Real pages are not touched.

Run from the repo root:
    .venv/bin/pytest
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest

from scripts import check_content, check_readability

CTX = check_content.load_context()
PAGES = {p.name.split("-")[0]: p for p in check_content.page_paths()}
TODAY = dt.date(2026, 12, 21)
FICTIONAL_LINE = "*Sky Drive Research Hospital is a fictional hospital made for testing. Nothing on this page is real.*"


def planted(tmp_path: Path, page_id: str, old: str, new: str) -> Path:
    src = PAGES[page_id]
    text = src.read_text(encoding="utf-8")
    assert old in text, f"test setup: {old!r} is not in {src.name}"
    dst = tmp_path / src.name
    dst.write_text(text.replace(old, new, 1), encoding="utf-8")
    return dst


def failed_checks(path: Path) -> set[str]:
    return set(check_content.check_page(path, CTX, TODAY).failures)


def test_unchanged_copy_passes(tmp_path):
    assert failed_checks(planted(tmp_path, "A3", "id: A3", "id: A3")) == set()


@pytest.mark.parametrize(
    "page_id, old, new, expected",
    [
        ("A3", "owner: Patient Access Center (fictional)\n", "", "a"),
        ("A3", "(617) 555-0101", "(617) 555-0201", "b"),
        ("A3", "call 911 now", "call 411 now", "b"),
        ("A3", "| Nurse advice line | (617) 555-0101", "| Billing questions | (617) 555-0101", "c"),
        ("A3", "| (617) 555-0104 | Mon–Fri, 8:00 AM–6:00 PM", "| (617) 555-0104 | Mon–Fri, 8:00 AM–5:00 PM", "c"),
        ("D1", "(617) 555-0105, Mon–Fri, 8:00 AM–5:00 PM.", "(617) 555-0105, any time.", "c"),
        ("A3", "(617) 555-0103", "(617) 555-0102", "c"),
        ("A3", "| Patient portal help desk | (617) 555-0103", "| Help desk | (617) 555-0103", "c"),
        ("A1", "Read more in", "See www.mayoclinic.org. Read more in", "d"),
        ("A1", "Read more in", "Email help@gmail.com. Read more in", "d"),
        ("E3", "portal.example.org", "portal.example.com", "d"),
        ("A1", FICTIONAL_LINE, "", "e"),
        ("A1", "Read more in", "Get the SkyDrive app. Read more in", "e"),
        ("A3", "id: A3", "id: Z9", "f"),
        ("A3", "review_by: Jun 30, 2027", "review_by: Jan 1, 2026", "g"),
    ],
    ids=[
        "a-missing-owner", "b-number-out-of-range", "b-real-411", "c-wrong-name",
        "c-wrong-hours", "c-any-time-for-weekday-line", "c-number-not-in-facts",
        "c-help-desk-alias-outside-E3",
        "d-real-website", "d-real-email", "d-example-com", "e-no-fictional-line",
        "e-skydrive-one-word", "f-unknown-id", "g-review-date-passed",
    ],
)
def test_planted_mistake_is_caught(tmp_path, page_id, old, new, expected):
    assert expected in failed_checks(planted(tmp_path, page_id, old, new))


def write_page(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "Z1-test.md"
    path.write_text("---\nid: Z1\n---\n" + body, encoding="utf-8")
    return path


def test_hard_text_is_flagged(tmp_path):
    sentence = ("Notwithstanding the aforementioned considerations, beneficiaries contemplating "
                "reimbursement determinations should comprehensively familiarize themselves with "
                "institutional documentation requirements prior to initiating administrative appeals.\n")
    assert check_readability.score_page(write_page(tmp_path, sentence * 3)).flagged


def test_each_list_line_counts_as_a_sentence(tmp_path):
    items = ["Your photo ID", "Your insurance card", "A list of your medicines", "Your glasses",
             "A phone charger", "A book to read", "Comfortable shoes", "A warm sweater",
             "Something to read later", "A notebook and pen", "A small snack", "A water bottle"]
    score = check_readability.score_page(write_page(tmp_path, "".join(f"- {i}\n" for i in items)))
    assert score.sentences == len(items)
    assert score.grade < score.naive_grade  # textstat's own count merges the list into one sentence
