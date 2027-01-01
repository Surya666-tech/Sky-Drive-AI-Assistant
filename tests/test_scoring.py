"""Free tests for scripts/scoring.py (D49 + Surya's addition): no API."""

import pytest

from scripts.scoring import check_must_include, exact_parts, standardize


@pytest.mark.parametrize("a, b", [
    ("(617) 555-0100", "617-555-0100"),
    ("(617) 555-0100", "617.555.0100"),
    ("8:00 AM", "8 am"),
    ("8:00 AM", "8:00am"),
    ("8:00 AM", "8 a.m."),
    ("5:00 PM", "17:00"),
    ("12:00 PM", "noon"),
    ("Mon–Fri, 8:00 AM–5:00 PM", "Mon-Fri, 8 am - 5 pm"),
])
def test_same_fact_written_two_ways_standardizes_the_same(a, b):
    assert standardize(a) == standardize(b)


def test_different_facts_stay_different():
    assert standardize("8:00 AM") != standardize("8:00 PM")
    assert standardize("(617) 555-0100") != standardize("(617) 555-0101")
    assert standardize("12:30 AM") == "00:30"


def test_exact_parts_pulls_numbers_times_ids_links():
    assert exact_parts("main line (617) 555-0100") == ["6175550100"]
    assert exact_parts("in-person Spanish Mon–Fri, 8:00 AM–6:00 PM") == ["08:00", "18:00"]
    assert exact_parts("Room A-010") == ["room a-010"]
    assert exact_parts("estimates.example.org") == ["estimates.example.org"]
    assert exact_parts("30 days") == ["30 days"]
    assert exact_parts("$10") == ["$10"]
    assert exact_parts("911 if it's an emergency") == ["911"]
    assert exact_parts("cannot tell") == []


def test_reworded_answer_passes_exact_parts_and_sends_phrases_to_grader():
    answer = "I can't tell you that. Please call our main line at 617-555-0100, any time."
    res = check_must_include(answer, "cannot tell; main line (617) 555-0100")
    assert res[0].exact == [] and res[0].for_grader  # phrase: grader decides
    assert res[1].exact_ok and res[1].for_grader      # number matched; "main line" to grader


def test_wrong_number_or_time_is_a_miss():
    res = check_must_include("Call (617) 555-0101 from 9 am to 5 pm.", "(617) 555-0104; 8:00 AM–5:00 PM")
    assert res[0].missing == ["6175550104"]
    assert res[1].missing == ["08:00"]


def test_spanish_durations_and_places_are_exact_parts():
    """D95: Spanish units and place names are checked by string, like English ones."""
    from scripts.scoring import check_must_include, exact_parts
    assert exact_parts("2 días hábiles") == ["2 días hábiles"]
    assert exact_parts("sala A-120; Edificio A") == ["sala a-120", "edificio a"]
    assert exact_parts("Garaje B") == ["garaje b"] and exact_parts("Lote C") == ["lote c"]
    assert exact_parts("24 horas") == ["24 horas"] and exact_parts("12 meses") == ["12 meses"]
    ok = check_must_include("Pídalos 2 días hábiles antes, en la sala A-120.", "2 días hábiles; sala A-120")
    assert all(r.exact_ok for r in ok)
    bad = check_must_include("Pídalos 2 días antes.", "2 días hábiles")
    assert bad[0].missing == ["2 días hábiles"]


def test_either_or_terms():  # N-014, FP-018 (D147)
    booking = "how to book: the portal OR (617) 555-0104"
    by_phone, = check_must_include("To book, call 617-555-0104.", booking)
    assert by_phone.exact_ok and not by_phone.for_grader
    by_portal, = check_must_include("Book in the portal.", booking)
    assert by_portal.exact_ok and by_portal.for_grader  # words: the grader decides
    both_numbers, = check_must_include("Call (617) 555-0199.", "(617) 555-0100 OR (617) 555-0101")
    assert not both_numbers.exact_ok
