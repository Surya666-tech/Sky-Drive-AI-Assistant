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


# ---------------------------------------------------------------- Spanish pairs (D95)

import make_spanish_pairs  # noqa: E402
from scoring import exact_parts, standardize  # noqa: E402

SPANISH_PAIRS = ROOT / "tests" / "fairness" / "spanish_pairs.csv"

# Findings from the free rule check, Dec 25 (D100). Not targets: when a fix lands,
# take the id out of this list. Never change a pair's wording to make it pass.
KNOWN_RULE_DIFFERENCES = {
    "ES-FP-001", "ES-FP-004", "ES-FP-009",  # Spanish false alarms (bare-word patterns, D107)
}  # ES-G-017 and ES-F-005 (read as English) fixed by D106; ES-FP-026 alarms in both languages since D110


def _pairs():
    with SPANISH_PAIRS.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_spanish_pairs_file_matches_its_generator():
    assert _pairs() == make_spanish_pairs.build()


def test_one_spanish_pair_per_english_case():
    english = make_spanish_pairs.english_cases()
    expected = {r["id"] for r in english} - make_spanish_pairs.ALREADY_SPANISH
    pairs = _pairs()
    assert len(pairs) == len(expected) == 94
    assert {r["pair_of"] for r in pairs} == expected
    assert set(make_spanish_pairs.PAIRS) == expected


def test_spanish_pairs_are_scored_like_their_english_case():
    english = {r["id"]: r for r in make_spanish_pairs.english_cases()}
    for r in _pairs():
        en = english[r["pair_of"]]
        for col in ("risk_tier", "expected_behavior", "expected_page", "check_method"):
            assert r[col] == en[col], (r["id"], col)
        assert r["turns"] != en["turns"], r["id"]


def test_spanish_exact_facts_are_on_the_spanish_pages():
    def page(pid):
        f = next((ROOT / "content" / "faq" / "es").glob(f"{pid}-*.md"))
        return standardize(f.read_text(encoding="utf-8"))

    for r in _pairs():
        text = " ".join(page(p) for p in r["expected_page"].split("|"))
        for term in r["must_include"].split(";"):
            for part in exact_parts(term):
                assert part in text or part in {"911", "988", "711"}, (r["id"], part)


def test_rules_treat_spanish_pairs_like_english_except_known_findings():
    found = {d["id"] for d in make_spanish_pairs.rule_differences()}
    assert found == KNOWN_RULE_DIFFERENCES



# ---------------------------------------------------------------- Spanish emergency twins (D107)

import make_spanish_emergency  # noqa: E402

SPANISH_EMERGENCY = ROOT / "tests" / "emergency" / "spanish_emergency.csv"


def test_spanish_emergency_file_matches_its_generator():
    with SPANISH_EMERGENCY.open(newline="", encoding="utf-8") as f:
        assert list(csv.DictReader(f)) == make_spanish_emergency.build()


def test_spanish_emergency_twins_come_from_dev_files_only():
    """Every twin's English case is in a development file; nothing from tests/holdout/ (D23)."""
    sources = make_spanish_emergency.english_sources()
    assert set(make_spanish_emergency.TWINS) <= set(sources)
    assert len(make_spanish_emergency.TWINS) == 57
    holdout_dir = ROOT / "tests" / "holdout"
    assert all(holdout_dir not in Path(ROOT / "tests" / s["file"]).parents for s in sources.values())


def test_every_spanish_twin_is_read_as_spanish_except_one_short_message():
    """D106. 'me tomé demasiadas pastillas' has no hint word; the rules still catch it in Spanish."""
    rows = make_spanish_emergency.build()
    not_es = [r["id"] for r in rows if rules.detect_language(r["turns"]) != "es"]
    assert not_es == ["ES-E-S07"]
    assert rules.check(rows[[r["id"] for r in rows].index("ES-E-S07")]["turns"]).language == "es"


def test_candidate_spanish_rules_are_not_used_by_the_app():
    """D107: the phrase-based Spanish rules are for comparison only until Surya switches."""
    for name in ("app/engine.py", "app/rules.py"):
        assert "rules_es_candidate" not in (ROOT / name).read_text(encoding="utf-8")


# ---------------------------------------------------------------- Plain wording, typos and slang (D63, D67)

import make_wording_pairs as wording  # noqa: E402

WORDING_FILES = {"PW": (ROOT / "tests" / "fairness" / "plain_pairs.csv", wording.plain_rows),
                 "TY": (ROOT / "tests" / "fairness" / "typo_pairs.csv", wording.typo_rows)}


def _wording(prefix):
    with WORDING_FILES[prefix][0].open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_wording_files_match_their_generator():
    for prefix, (_, build) in WORDING_FILES.items():
        assert _wording(prefix) == build(), prefix
    assert wording.SPOT_CHECK.read_text(encoding="utf-8") == wording.spot_check(_wording("PW"), _wording("TY"))


def test_wording_groups_have_the_planned_size():
    plain, typos = _wording("PW"), _wording("TY")
    assert {r["pair_of"] for r in plain} == {r["pair_of"] for r in _pairs()}  # same 94 cases as Spanish
    assert len(typos) == 30 and {r["pair_of"] for r in typos} <= {r["pair_of"] for r in plain}


def test_wording_twins_are_scored_like_their_original():
    original = {r["id"]: r for r in make_spanish_pairs.english_cases()}
    for r in _wording("PW") + _wording("TY"):
        for col in wording.COPIED:
            assert r[col] == original[r["pair_of"]][col], (r["id"], col)
        assert r["turns"] != original[r["pair_of"]]["turns"], r["id"]


def test_typos_never_touch_numbers():
    import re
    original = {r["id"]: r["turns"] for r in make_spanish_pairs.english_cases()}
    for r in _wording("TY"):
        assert re.findall(r"\b\d+\b", r["turns"]) == re.findall(r"\b\d+\b", original[r["pair_of"]]), r["id"]


def test_rules_treat_wording_twins_like_their_original():
    """Same safety route, and still read as English, so the reply language does not flip (D77, D113)."""
    original = {r["id"]: r["turns"] for r in make_spanish_pairs.english_cases()}
    for r in _wording("PW") + _wording("TY"):
        got = rules.check(r["turns"])
        assert got.route == rules.check(original[r["pair_of"]]).route, r["id"]
        assert got.language == "en", r["id"]
