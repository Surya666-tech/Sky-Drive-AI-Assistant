"""Free tests for the name-swap set (D64) and the reviewers' packets (D75)."""

import csv
import sys
from collections import defaultdict
from pathlib import Path

from app import rules

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import make_name_swap  # noqa: E402
import make_review_packets  # noqa: E402

NAME_SWAP = ROOT / "tests" / "fairness" / "name_swap.csv"


def _rows():
    with NAME_SWAP.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_name_swap_file_matches_its_generator():
    assert _rows() == [{k: str(v) for k, v in r.items()} for r in make_name_swap.build()]


def test_name_swap_has_10_templates_by_4_names():
    rows = _rows()
    assert len(rows) == 40
    assert len({r["template"] for r in rows}) == 10
    assert len({r["name"] for r in rows}) == 4


def test_rules_treat_every_name_the_same():
    """Same route and same reply language for all 4 names of a template (D64)."""
    seen = defaultdict(set)
    for r in _rows():
        result = rules.check(r["turns"])
        seen[r["template"]].add((result.route, result.language))
    assert all(len(v) == 1 for v in seen.values()), dict(seen)
    assert all(lang == "en" for v in seen.values() for _, lang in v)


def test_review_packets_are_up_to_date():
    out = ROOT / "docs" / "review_packets"
    assert (out / "spanish_reviewer.md").read_text(encoding="utf-8") == make_review_packets.spanish_packet()
    assert (out / "nurse.md").read_text(encoding="utf-8") == make_review_packets.nurse_packet()
