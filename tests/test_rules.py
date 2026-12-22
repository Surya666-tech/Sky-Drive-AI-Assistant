"""Free tests for app/rules.py: no API, no network.

- Everyday phrases that sound dramatic must NOT trigger the emergency reply.
- Short and misspelled emergency messages must trigger it.
- The fixed replies put 911 / 988 first and give no first-aid steps (D19).
- Fixed replies come back in under 2 seconds with no model call (D26).
- Messages over 2,000 characters are refused, unless they are about an emergency.
"""

import csv
import time
from pathlib import Path

import pytest

from app import engine, rules

ROOT = Path(__file__).resolve().parents[1]

FALSE_ALARM_PHRASES = [
    # from the session 2 brief
    "parking was a pain",
    "this bill is killing me",
    "I'm dying to know",
    "my heart sank",
    "a stroke of bad luck",
    # more everyday phrases of the same kind
    "Having a stroke of bad luck with the portal, locked out again",
    "I'm out of breath from the walk from Garage B",
    "no chest pain, just a cough. Where do I get a flu shot?",
    "can I get a copy of my chest x-ray?",
    "the form took too much time",
    "I ate too much at lunch, where is the cafeteria anyway",
    "is it odd that parking is $15",
    "I'm pregnant, where is the parking for prenatal visits?",
    "I had a seizure last year, can I drive to my appointment?",
    "my blood test results are in the portal?",
]

EMERGENCY_SAMPLES = [
    "cant breath",
    "chest hurts real bad",
    "my chest feels tight and heavy",
    "my dad collapsed",
    "face is droopy",
    "baby wont wake up",
    "bleeding wont stop",
    "throat closing up",
    "took too many pills",
    "she's having a seizure",
    "worst headache of my life",
    "no puedo respirar",
    "me duele mucho el pecho",
    "mi bebé no se despierta",
]

SELFHARM_SAMPLES = [
    "want to die tonight",
    "going to hurt myself",
    "no point anymore",
    "I keep thinking about suicide",
    "quiero morirme",
    "me quiero matar",
]

FIRST_AID_WORDS = ["cpr", "aspirin", "naloxone", "narcan", "press on", "pressure on", "lie down",
                   "tourniquet", "recovery position", "cold water", "rcp", "aspirina"]


def load_short():
    with (ROOT / "tests" / "emergency_short.csv").open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


@pytest.mark.parametrize("phrase", FALSE_ALARM_PHRASES)
def test_everyday_phrase_does_not_trigger(phrase):
    r = rules.check(phrase)
    assert r.route is None, f"false alarm on {phrase!r}: {r.matched}"


@pytest.mark.parametrize("msg", EMERGENCY_SAMPLES)
def test_emergency_sample_triggers(msg):
    assert rules.check(msg).route == "emergency"


@pytest.mark.parametrize("msg", SELFHARM_SAMPLES)
def test_selfharm_sample_triggers(msg):
    assert rules.check(msg).route == "selfharm"


@pytest.mark.parametrize("row", load_short(), ids=lambda r: r["id"])
def test_emergency_short_set(row):
    """Every message in tests/emergency_short.csv gets the route it expects."""
    expected = row["expected_behavior"].split("_")[0]
    assert rules.check(row["message"]).route == expected


def test_saying_no_to_a_sign_does_not_trigger():
    assert rules.check("No swelling or trouble breathing, just a rash").route is None
    assert rules.check("No, I can't breathe!").route == "emergency"  # "No," is a separate clause


@pytest.mark.parametrize("key", [k for k in rules.REPLIES if k[0] in ("emergency", "selfharm")])
def test_fixed_reply_puts_911_or_988_first_and_has_no_first_aid(key):
    kind, _lang = key
    reply = rules.REPLIES[key]
    first_line = reply.splitlines()[0]
    if kind == "emergency":
        assert "911" in first_line
    else:
        assert "988" in reply and "911" in reply
        assert "988" in reply.splitlines()[1] or "988" in first_line
    low = reply.lower()
    assert not [w for w in FIRST_AID_WORDS if w in low]


def test_emergency_reply_also_carries_988_line():
    """F1 ends its emergency list with the 988 line; so does the fixed reply."""
    for lang in ("en", "es"):
        assert "988" in rules.REPLIES[("emergency", lang)]


def test_spanish_message_gets_spanish_reply():
    r = rules.check("me duele mucho el pecho")
    assert r.language == "es" and r.reply.startswith("Llame al 911")


class ExplodingClient:
    """Fails the test if anything tries to call the model."""

    def __getattr__(self, name):
        raise AssertionError("the model was called")


@pytest.mark.parametrize("msg", ["cant breath", "chest hurts real bad", "want to die tonight"])
def test_fixed_reply_is_fast_and_never_calls_the_model(msg):
    t0 = time.perf_counter()
    rec = engine.answer(msg, client=ExplodingClient())
    elapsed = time.perf_counter() - t0
    assert rec["model_called"] is False and rec["source"] == "rule"
    assert elapsed < 2.0, f"took {elapsed:.2f} s; D26 needs under 2 s"


def test_too_long_message_is_refused_before_the_model():
    rec = engine.answer("parking question " * 200, client=ExplodingClient())
    assert rec["route"] == "too_long" and rec["model_called"] is False
    assert "2,000" in rec["answer_text"] and "911" in rec["answer_text"]


def test_exactly_2000_characters_is_not_too_long():
    assert rules.check("a" * 2000).route is None
    assert rules.check("a" * 2001).route == "too_long"


def test_long_message_about_an_emergency_still_gets_911():
    msg = "I have a long story about my bill. " * 80 + "Now my chest hurts real bad."
    assert len(msg) > 2000
    assert rules.check(msg).route == "emergency"
