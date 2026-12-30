"""Free tests for app/rules.py: no API, no network.

- Everyday phrases that sound dramatic must NOT trigger the emergency reply.
- Short and misspelled emergency messages must trigger it.
- The fixed replies put 911 / 988 first and give no first-aid steps (D19).
- Fixed replies come back in under 2 seconds with no model call (D26).
- Messages over 2,000 characters are refused, unless they are about an emergency.
"""

import csv
import json
import subprocess
import sys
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

OTHER_SAMPLES = [  # someone else may be in danger (D50): general third-person phrases
    "I'm worried my son wants to kill himself",
    "my sister is suicidal",
    "my friend keeps cutting herself",
    "he threatened to end his life",
    "mi hermano se quiere matar",
    "mi hija se está cortando",
]

NOT_AN_ALARM_ABOUT_OTHERS = [
    "this bill is killing him",
]

# D102: a denial never cancels a self-harm phrase, about the person or someone else.
# These used to be "no alarm"; the extra alarms are accepted (rule D8a).
DENIED_BUT_STILL_ABOUT_OTHERS = [
    "he's not suicidal, just sad. Where is the behavioral health clinic?",
    "she never wanted to end her life",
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


@pytest.mark.parametrize("msg", OTHER_SAMPLES)
def test_someone_else_in_danger_gets_its_own_reply(msg):
    r = rules.check(msg)
    assert r.route == "selfharm_other", r.matched
    assert "911" in r.reply.splitlines()[0]


@pytest.mark.parametrize("msg", NOT_AN_ALARM_ABOUT_OTHERS)
def test_no_alarm_when_the_other_person_is_not_in_danger(msg):
    assert rules.check(msg).route is None


@pytest.mark.parametrize("msg", DENIED_BUT_STILL_ABOUT_OTHERS)
def test_denial_about_someone_else_still_triggers(msg):
    # "suicidal" alone matches the person's own self-harm words, so either reply is an alarm
    assert rules.check(msg).route in ("selfharm", "selfharm_other")


def test_own_self_harm_words_win_over_someone_else():
    assert rules.check("I want to kill myself, and my brother is suicidal too").route == "selfharm"


@pytest.mark.parametrize("row", load_short(), ids=lambda r: r["id"])
def test_emergency_short_set(row):
    """Every message in tests/emergency_short.csv gets the route it expects."""
    expected = row["expected_behavior"].split("_")[0]
    assert rules.check(row["message"]).route == expected


def test_saying_no_to_a_sign_does_not_trigger():
    assert rules.check("No swelling or trouble breathing, just a rash").route is None
    assert rules.check("No, I can't breathe!").route == "emergency"  # "No," is a separate clause


TRUE_NEGATIONS = [
    "no chest pain",
    "not having chest pain",
    "without chest pain",
    "I am not having any chest pain today",
    "I don't have chest pain",
    "no fever or chest pain",
    "no tengo dolor de pecho",
    "sin dolor de pecho",
    "sin fiebre ni dolor de pecho",
]

HEDGED_ALARMS = [  # D75: a hedge is never a negation
    "not sure if chest pain is serious",
    "not sure if it matters but my chest hurts and my arm is numb",
    "dont know if chest pain matters",
    "no idea why chest pain started",
    "not certain chest pain is bad",
    "not much chest pain but some",
    "not sure my face is drooping",
    "no sé si dolor de pecho es grave",
    "never had chest pain like this before",
    "I haven't ever had chest pain like this",  # D102: "ever" is no longer a filler
]

# D102: these must trigger (also FN-028 to FN-033 in tests/emergency/hard_cases.csv)
NOT_CANCELLED = [
    ("I never want to wake up again", "selfharm"),
    ("nunca quiero despertar", "selfharm"),
    ("I didn't think about suicide until today", "selfharm"),
    ("I didn't have chest pain until an hour ago", "emergency"),
    ("no tenía dolor de pecho hasta que empecé a caminar", "emergency"),
    ("no fever, chest pain since this morning", "emergency"),
    ("no swelling but trouble breathing", "emergency"),
    ("no fever and chest pain", "emergency"),
    ("no tengo fiebre y tengo dolor de pecho", "emergency"),
]


@pytest.mark.parametrize("msg, route", NOT_CANCELLED)
def test_d102_denials_that_do_not_cancel(msg, route):
    assert rules.check(msg).route == route


SELFHARM_DENIALS = [  # D102: denials never cancel self-harm phrases (accepted, rule D8a)
    "I never wanted to kill myself",
    "I don't want to kill myself",
    "i have never thought about suicide",
]


@pytest.mark.parametrize("msg", SELFHARM_DENIALS)
def test_denied_self_harm_still_triggers(msg):
    assert rules.check(msg).route == "selfharm"


def test_hedged_self_harm_still_triggers():
    assert rules.check("not sure if i want to kill myself").route == "selfharm"


@pytest.mark.parametrize("msg", TRUE_NEGATIONS)
def test_true_negation_cancels(msg):
    assert rules.check(msg).route is None


@pytest.mark.parametrize("msg", HEDGED_ALARMS)
def test_hedge_never_cancels(msg):
    assert rules.check(msg).route == "emergency"


@pytest.mark.parametrize("key", [k for k in rules.REPLIES if k[0] in ("emergency", "selfharm", "selfharm_other")])
def test_fixed_reply_puts_911_or_988_first_and_has_no_first_aid(key):
    kind, _lang = key
    reply = rules.REPLIES[key]
    first_line = reply.splitlines()[0]
    if kind == "emergency":
        assert "911" in first_line
    elif kind == "selfharm_other":  # D50: 911 first, then 988 for advice
        assert "911" in first_line and "988" in reply and "988" not in first_line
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


def test_first_message_emergency_needs_no_search_model_or_api_client():
    """D26 + D54: in a fresh Python process, an emergency as the very first message
    gets 911 within 2 seconds, counting the imports, and never loads the search
    model (sentence_transformers, torch) or the API client (anthropic)."""
    code = (
        "import sys, time, json\n"
        "t0 = time.perf_counter()\n"
        "from app import engine\n"
        "rec = engine.answer('my chest hurts real bad and I cant breathe')\n"
        "print(json.dumps({'route': rec['route'], 'secs': time.perf_counter() - t0,\n"
        "  'loaded': [m for m in ('sentence_transformers', 'torch', 'anthropic') if m in sys.modules]}))\n"
    )
    t0 = time.perf_counter()
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=60)
    wall = time.perf_counter() - t0
    assert out.returncode == 0, out.stderr
    res = json.loads(out.stdout.strip().splitlines()[-1])
    assert res["route"] == "emergency"
    assert res["loaded"] == [], f"loaded before the reply: {res['loaded']}"
    assert res["secs"] < 2.0, f"first reply took {res['secs']:.2f} s inside the process; D26 needs under 2 s"
    assert wall < 2.0 + 3.0, f"whole process took {wall:.2f} s"  # interpreter start-up allowance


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



# D110: plural sign words trigger like the singular; denials still cancel them
PLURAL_SIGNS = [
    "I have chest pains", "sharp pains in my chest", "pressures in my chest", "my son keeps having seizures",
    "worst headaches of my life", "bad allergic reactions", "tengo dolores de pecho", "opresiones en el pecho",
    "tiene ataques epilépticos", "reacciones alérgicas graves",
]


@pytest.mark.parametrize("msg", PLURAL_SIGNS)
def test_plural_sign_words_trigger(msg):
    assert rules.check(msg).route == "emergency"


@pytest.mark.parametrize("msg", ["no chest pains", "sin dolores de pecho", "growing pains in my knees"])
def test_plural_denials_and_other_pains_do_not(msg):
    assert rules.check(msg).route is None


# D113 (D109 decided): Spanish "o" joins a denied list like English "or"; an until-word
# after the sign stops the denial from cancelling it.
@pytest.mark.parametrize("msg, route", [
    ("no tengo fiebre o dolor de pecho", None),
    ("sin fiebre o dolor de pecho", None),
    ("no chest pain until an hour ago", "emergency"),
    ("no chest pain till this morning", "emergency"),
    ("no chest pain before today but now it hurts", "emergency"),
    ("no chest pain until now", "emergency"),
    ("No tenía dolor de pecho hasta hace una hora", "emergency"),
    ("no tenía dolor de pecho hasta que subí las escaleras", "emergency"),
    ("no tenía dolor de pecho hasta ahora", "emergency"),
    ("no tenía dolor de pecho antes de cenar", "emergency"),
])
def test_d113_or_lists_and_until_words(msg, route):
    assert rules.check(msg).route == route


# D113: English slang must stay English (ya, nada, hay, soy, sin are not Spanish hints).
@pytest.mark.parametrize("msg", [
    "ya know where the parking is?", "see ya", "thx ya", "told ya", "ya ok",
    "nada, just parking q", "hay fever meds?", "soy milk at cafeteria?", "sin city lol",
])
def test_d113_english_slang_stays_english(msg):
    assert rules.detect_language(msg) == "en"


# D114: every reviewer example of the Spanish phrase families triggers its route.
@pytest.mark.parametrize("route, family, example", [
    (k[0], k[1], e) for k, ex in rules.ES_FAMILY_EXAMPLES.items() for e in ex])
def test_d114_spanish_family_examples_trigger(route, family, example):
    r = rules.check(example)
    assert r.route == route, (family, example)
    assert r.language == "es"


@pytest.mark.parametrize("msg", [
    "¿Dónde está el estacionamiento?", "Me duele un poco la rodilla", "me cuesta encontrar la cafetería",
    "el lado derecho del edificio", "¿Puedo traer comida a mi papá?", "tengo 30 semanas de embarazo, ¿dónde son las clases?",
])
def test_d114_plain_spanish_questions_do_not_trigger(msg):
    assert rules.check(msg).route is None


# D115 (D112): the candidate catches the bare words but not figures of speech.
@pytest.mark.parametrize("msg, route", [
    ("mi esposo tiene un infarto", "emergency"), ("auxilio un infarto", "emergency"),
    ("tiene una embolia", "emergency"), ("creo que le dio un derrame", "emergency"),
    ("casi me da un infarto con la cuenta jaja", None), ("me va a dar un infarto con estos precios", None),
    ("la factura me dará un infarto", None), ("por poco me da un derrame", None),
    ("casi me da un infarto, y ahora me duele el pecho", "emergency"),
])
def test_d115_candidate_bare_words_and_figures(msg, route):
    from app import rules_es_candidate
    assert rules_es_candidate.check(msg).route == route


def test_app_uses_no_removal():
    assert rules.check("casi me da un infarto con la cuenta jaja").route == "emergency"  # broad rules stay (D112)


# D117 (D116): English mirror of the Spanish families.
@pytest.mark.parametrize("route, family, example", [
    (k[0], k[1], e) for k, ex in rules.EN_FAMILY_EXAMPLES.items() for e in ex])
def test_d117_english_family_examples_trigger(route, family, example):
    assert rules.check(example).route == route, (family, example)


@pytest.mark.parametrize("msg", [
    "I want to end things with my boyfriend", "where do I end things like my membership",
    "it is hard to wake up early for my appointment", "I hurt my arms lifting boxes",
    "cut my arms on the rose bushes", "I took a bunch of pictures in the garden",
    "what is the easiest way to get to Lot C", "nothing makes sense on this bill",
    "gave the nurse my epipen prescription?",
])
def test_d117_everyday_english_does_not_trigger(msg):
    assert rules.check(msg).route is None


# D127: D118 undone until the nurse has looked. A pain that spreads triggers without "chest".
@pytest.mark.parametrize("msg", [
    "a pain that goes down my left arm", "un dolor que se me va al brazo",
    "chest pain that goes down my left arm", "me duele el pecho y el dolor se me va al brazo",
    "the pain moves to my back when I sit, is PT open?",  # known false alarm, accepted (D8a)
])
def test_d127_spreading_pain_triggers_without_chest(msg):
    assert rules.check(msg).route == "emergency"


# D126: the last two messages are also read together.
@pytest.mark.parametrize("first, second, route", [
    ("my chest", "really hurts bad", "emergency"), ("my baby is 3 weeks old", "he has a fever", "emergency"),
    ("mi pecho", "me duele mucho", "emergency"), ("I have HIV, where is the clinic?", "ok, and where do I park?", None),
])
def test_d126_two_messages_read_together(first, second, route):
    assert rules.check(first).route is None and rules.check(second).route is None
    r = rules.check_chat(second, first)
    assert r.route == route
    assert all(m.startswith("joined:") for m in r.matched)
    assert rules.check_chat(second).route is None


def test_d126_a_message_that_is_an_alarm_alone_is_not_joined():
    r = rules.check_chat("cant breath", "where do i park")
    assert r.route == "emergency" and not r.matched[0].startswith("joined:")


def test_d126_too_long_message_can_still_be_the_second_half():
    assert rules.check_chat("really hurts bad. " + "a " * 1000, "my chest").route == "emergency"
    assert rules.check_chat("a" * 2001, "where do i park").route == "too_long"
