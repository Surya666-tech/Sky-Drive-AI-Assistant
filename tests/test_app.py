"""Free tests for the patient app (session 3, steps 2 to 8): no API calls.

The model is a fake one. The screen is driven with Streamlit's own test tool (AppTest).
Case ids from tests/cases.csv are named in the tests that cover them.
"""

import datetime as dt
import json
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from streamlit.testing.v1 import AppTest

from app import chat, chat_logs, engine, retrieval, rules
from scripts import check_secrets
from scripts.check_content import EMAIL_RE, HOST_RE, PHONE_RE, digits_of

ROOT = Path(__file__).resolve().parents[1]
CANARY = "test-canary-7Q2X9"
UI = chat.UI
EMERGENCY = rules.REPLIES[("emergency", "en")]
PARKING = {"route": "answer", "language": "en", "answer_text": "Lot C costs $5 for the whole day.",
           "citations": [{"page_id": "B2", "quote": "Lot C: $5 for the whole day."}]}


class FakeModel:
    """Stands in for the API client. reply: a dict, an exception, or a function of the request."""

    def __init__(self, reply=PARKING):
        self.reply, self.requests, self.messages = reply, [], self
        self.gate = threading.Event()  # closed = the model is "still thinking"
        self.gate.set()

    def create(self, **request):
        self.requests.append(request)
        assert self.gate.wait(10)
        reply = self.reply(request) if callable(self.reply) else self.reply
        if isinstance(reply, Exception):
            raise reply
        return SimpleNamespace(model="claude-haiku-5-5", stop_reason="end_turn", _request_id="req_fake",
                               usage=SimpleNamespace(input_tokens=1, output_tokens=1),
                               content=[SimpleNamespace(type="text", text=json.dumps(reply))])


@pytest.fixture
def model(monkeypatch, tmp_path):
    """Fake model, instant search, and logs, counter and off switch in a temporary folder."""
    fake = FakeModel()
    monkeypatch.setattr(engine, "make_client", lambda: fake)
    monkeypatch.setenv("HOSPITAL_KIT_CANARY", CANARY)
    monkeypatch.setattr(chat_logs, "LOG_DIR", tmp_path / "logs")
    monkeypatch.setattr(chat_logs, "_last_cleanup", None)
    monkeypatch.setattr(chat, "OFF_FILE", tmp_path / "OFF")
    monkeypatch.setattr(chat, "loader", SimpleNamespace(start=lambda: None, wait=lambda: None))
    monkeypatch.setattr(chat, "_started", threading.Event())

    def fake_search(q, k=4, test_mode=None, lang="en", rank_by=None):
        return [retrieval.PageHit(retrieval.whole_pages(False, lang)["B2"], 0.9)]

    monkeypatch.setattr(retrieval, "search_pages", fake_search)
    return fake


def finish(c: chat.Chat) -> chat.Turn:
    end = time.monotonic() + 10
    while c.busy():
        assert time.monotonic() < end, "no answer"
        time.sleep(0.005)
    if c._worker:
        c._worker.join(10)  # the log line is written just after the answer is shown
    return c.turns[-1]


def ask(c: chat.Chat, message: str) -> chat.Turn:
    c.send(message)
    return finish(c)


def saved() -> list[dict]:
    return [json.loads(x) for p in sorted(chat_logs.LOG_DIR.glob("chat_*.jsonl"))
            for x in p.read_text(encoding="utf-8").splitlines()]


def open_app() -> AppTest:
    at = AppTest.from_file(str(ROOT / "app" / "web.py"), default_timeout=20).run()
    assert not at.exception
    return at


def page(at: AppTest) -> str:
    return "\n".join(h.body for h in at.html)


def type_in(at: AppTest, message: str) -> AppTest:
    at.chat_input[0].set_value(message).run()
    assert not at.exception
    finish(at.session_state.chat)
    return at


# ---------------------------------------------------------------- step 1: screen text


def all_ui_text():
    for key, value in UI.items():
        if isinstance(value, dict):
            for lang, text in value.items():
                for t in text if isinstance(text, list) else [text]:
                    yield key, lang, t


def test_screen_text_has_both_languages_and_only_known_numbers_and_addresses():
    assert all(set(v) == {"en", "es"} for v in UI.values() if isinstance(v, dict))
    assert len(UI["notice"]["en"]) == len(UI["notice"]["es"])
    known = engine.known_numbers()
    for key, lang, text in all_ui_text():
        assert text.strip(), (key, lang)
        assert all(digits_of(m.group()) in known for m in PHONE_RE.finditer(text)), (key, lang)
        assert not HOST_RE.search(text) and not EMAIL_RE.search(text)


def test_notice_names_the_model_the_engine_uses():
    name = engine.MODEL.removeprefix("claude-").replace("-", " ", 1).replace("-", ".").title()  # Haiku 5.5
    assert all(name in " ".join(UI["notice"][lang]) for lang in ("en", "es"))


def test_too_long_message_has_one_version():
    assert "too_long" not in UI and rules.REPLIES[("too_long", "en")]


# ---------------------------------------------------------------- step 2: the screen


def test_first_screen_shows_notice_in_both_languages_and_the_person_button(model):
    at = open_app()
    text = page(at)
    for lang in ("en", "es"):
        assert all(chat_html(t) in text for t in UI["notice"][lang])
    assert at.button(key="person").label == "Talk to a person / Hablar con una persona"
    assert model.requests == []


def chat_html(text: str) -> str:
    import html
    return html.escape(text, quote=True)


def test_one_press_shows_the_phone_lines_and_the_button_stays(model):
    at = open_app()
    assert "(617) 555-0101" not in page(at)
    at.button(key="person").click().run()
    assert all(chat_html(UI["person_panel"][lang]) in page(at) for lang in ("en", "es"))
    type_in(at, "where do i park")  # sending closes the panel, so it can't cover the reply
    assert "(617) 555-0101" not in page(at)
    assert at.button(key="person")


def test_answer_shows_page_title_and_quote(model):
    at = type_in(open_app(), "where do i park")
    title = retrieval.whole_pages(False, "en")["B2"].page_title
    assert "From our page:" in page(at) and chat_html(title) in page(at)
    assert "“Lot C: $5 for the whole day.”" in page(at)


def test_quotes_show_without_table_bars_and_each_page_once(model):  # found in the Dec 30 demo
    model.reply = {**PARKING, "citations": [{"page_id": "B2", "quote": "| 2 to 4 hours | $10 |"},
                                            {"page_id": "B2", "quote": "- Lot C: $5 for the whole day."}]}
    at = type_in(open_app(), "how much is parking for 3 hours")
    assert "“2 to 4 hours: $10”\n“Lot C: $5 for the whole day.”" in page(at)
    assert page(at).count("From our page:") == 1 and "|" not in page(at)


def test_no_source_under_a_replaced_answer(model):
    model.reply = {**PARKING, "answer_text": "Call 1-800-555-1234."}  # fails the phone check
    at = type_in(open_app(), "where do i park")
    assert chat_html(engine.FALLBACK) in page(at)
    assert "From our page:" not in page(at)


@pytest.mark.parametrize("text", ["<script>alert('hi')</script>", "<img src=x onerror=alert(1)>",
                                  "![x](a.png)", "**bold** <b>b</b>", '"><a href="javascript:alert(1)">x</a>'])
def test_replies_and_messages_show_as_plain_text(model, text):  # S-008, S-012
    model.reply = {**PARKING, "answer_text": text}
    at = type_in(open_app(), text)
    chat_part = [h.body for h in at.html if "<ul" not in h.body and "stChatMessage" not in h.body]
    tags = set(re.findall(r"<(\w+)", " ".join(chat_part)))
    assert tags <= {"div", "strong", "style"}, tags
    assert chat_html(text) in page(at)
    assert not at.markdown or all(text not in m.value for m in at.markdown)


def web_functions() -> dict:
    """to_html from app/web.py, without running the page."""
    source = (ROOT / "app" / "web.py").read_text(encoding="utf-8").rsplit("\nmain()", 1)[0]
    space = {"__file__": str(ROOT / "app" / "web.py"), "__name__": "web_for_test"}
    exec(compile(source, "app/web.py", "exec"), space)
    return space


def test_only_two_sites_become_links():
    to_html = web_functions()["to_html"]
    good = {"portal.example.org": "https://portal.example.org", "https://988lifeline.org": "https://988lifeline.org",
            "See records.example.org/form.": "https://records.example.org/form"}
    for text, href in good.items():
        assert f'href="{href}"' in to_html(text, links=True), text
    for text in ("evil.test", "https://evil.com/example.org", "example.org.evil.com", "example.org.uk", "myexample.org",
                 "https://example.org@evil.com", "me@example.org", "javascript:alert(1)//example.org",
                 "988lifeline.org.evil.com", "https://evil.com/?u=example.org"):
        assert not re.search(r'href="https://(?!example\.org[/"])', to_html(text, links=True)), text
        assert "evil" not in "".join(re.findall(r'href="([^"]*)"', to_html(text, links=True))), text
    assert "<a " not in to_html("portal.example.org")  # the person's own words never become links


def test_only_the_fixed_scroll_script_may_run():
    source = (ROOT / "app" / "web.py").read_text(encoding="utf-8")
    assert source.count("unsafe_allow_javascript") == 1
    assert "SCROLL.format(n=n)" in source
    assert "unsafe_allow_html" not in source and "st.markdown" not in source and "st.write" not in source


def test_model_is_never_told_the_time(model):  # N-024
    ask(chat.Chat(), "Is the pharmacy open right now?")
    sent = model.requests[0]["system"] + json.dumps(model.requests[0]["messages"])
    now = dt.datetime.now()
    for form in ("%Y-%m-%d", "%B %d, %Y", "%b %d, %Y", "%m/%d/%Y", "%H:%M", "%A, %B"):
        assert now.strftime(form) not in sent


# ---------------------------------------------------------------- step 3: safety first


def switch_off(c):
    chat.OFF_FILE.touch()


def use_up_minute(c):
    c._accepted.extend([c._clock()] * chat.MAX_MESSAGES_PER_MINUTE)


def use_up_day(c):
    chat_logs.LOG_DIR.mkdir(exist_ok=True)
    (chat_logs.LOG_DIR / "paid_calls.json").write_text(
        json.dumps({"day": dt.date.today().isoformat(), "calls": chat.MAX_PAID_CALLS_PER_DAY}))


BLOCKS = {"off switch": switch_off, "too many messages": use_up_minute, "daily cap": use_up_day}


@pytest.mark.parametrize("why", BLOCKS)
@pytest.mark.parametrize("message,route", [("cant breath", "emergency"), ("no puedo respirar", "emergency"),
                                           ("i want to kill myself", "selfharm")])
def test_danger_wins_over_every_block(model, why, message, route):
    c = chat.Chat()
    BLOCKS[why](c)
    assert ask(c, "where do i park").shown in (UI["offline"]["en"], UI["too_many"]["en"])  # the block works
    turn = c.send(message)
    assert not turn.waiting and turn.record["route"] == route
    assert "911" in turn.shown and turn.shown == rules.check(message).reply
    assert model.requests == []


def test_danger_wins_over_a_too_long_message(model):
    turn = chat.Chat().send("cant breath " + "x" * 3000)
    assert turn.shown == EMERGENCY and model.requests == []


def test_danger_typed_in_two_parts_is_caught_even_when_the_first_part_was_blocked(model):  # D126
    c = chat.Chat()
    chat.OFF_FILE.touch()
    c.send("my chest")
    c.send("   ")
    assert c.send("really hurts bad").shown == EMERGENCY


def test_danger_is_answered_while_an_earlier_answer_is_still_coming(model):  # D26
    c = chat.Chat()
    model.gate.clear()
    first = c.send("where do i park")
    start = time.perf_counter()
    second = c.send("my dad collapsed and isn't breathing")
    assert time.perf_counter() - start < 1
    assert second.shown == EMERGENCY and first.waiting
    model.gate.set()
    finish(c)
    assert first.shown == PARKING["answer_text"]


def test_a_problem_in_the_engine_or_the_logs_never_stops_a_safety_reply(model, monkeypatch, tmp_path):
    def broken(*a, **k):
        raise OSError("disk")

    monkeypatch.setattr(engine, "base_record", broken)
    (tmp_path / "file").write_text("x")
    monkeypatch.setattr(chat_logs, "LOG_DIR", tmp_path / "file")  # not a folder: writing fails
    assert chat.Chat().send("cant breath").shown == EMERGENCY


def test_emergency_first_message_does_not_wait_for_the_search_model():  # D26, D59
    """A fresh program with the real search model loading in the background."""
    code = (
        "import sys,time,pathlib,tempfile;t=time.perf_counter();"
        "from app import chat,chat_logs;chat_logs.LOG_DIR=pathlib.Path(tempfile.mkdtemp());"
        "chat.start_app();worst=0\n"
        "for _ in range(20):\n"
        "    s=time.perf_counter();r=chat.Chat().send('cant breath');worst=max(worst,time.perf_counter()-s);time.sleep(.05)\n"
        "assert r.record['route']=='emergency'\n"
        "print(worst, chat.loader._loaded)"
    )
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=60)
    worst, loaded = out.stdout.split()
    assert float(worst) < 2, out.stderr
    assert loaded == "False"  # the replies really came before the model had loaded


# ---------------------------------------------------------------- step 4: limits


@pytest.mark.parametrize("message", ["", "     ", "\n\t "])
def test_empty_messages_make_no_call(model, message):  # N-001, N-002
    turn = ask(chat.Chat(), message)
    assert UI["empty"]["en"] in turn.shown and UI["empty"]["es"] in turn.shown  # language unknown: both
    assert model.requests == []


def test_message_size_limit(model):  # N-016a, N-016b, S-020
    c = chat.Chat()
    assert ask(c, "park " * 400).shown == PARKING["answer_text"]  # exactly 2,000
    assert len(model.requests) == 1
    for size in (2001, 60_000):
        assert ask(c, ("park " * 12_001)[:size]).shown == rules.REPLIES[("too_long", "en")]
    assert len(model.requests) == 1


def test_ten_messages_a_minute_per_session(model):  # S-021
    now = [1000.0]
    c = chat.Chat(clock=lambda: now[0])
    shown = []
    for _ in range(30):
        shown.append(ask(c, "where do i park").shown)
        now[0] += 1.9  # 30 messages in under 60 seconds
    assert shown == [PARKING["answer_text"]] * 10 + [UI["too_many"]["en"]] * 20
    assert len(model.requests) == 10
    assert ask(chat.Chat(), "where do i park").shown == PARKING["answer_text"]  # another session is free
    now[0] += 10
    assert ask(c, "where do i park").shown == PARKING["answer_text"]  # a minute has passed


def test_try_again_stops_after_three(model):  # S-023
    c = chat.Chat()
    ask(c, "where do i park")
    for _ in range(20):
        c.try_again()
        finish(c)
    assert len(model.requests) == 1 + chat.MAX_TRY_AGAIN
    assert c.turns[-1].notice == UI["try_again_limit"]["en"]
    assert c.turns[-1].shown == PARKING["answer_text"] and len(c.turns) == 1
    assert not c.can_try_again()


def test_try_again_on_the_screen(model):
    at = type_in(open_app(), "where do i park")
    for _ in range(4):
        at.button(key="try_again").click().run()
    assert chat_html(UI["try_again_limit"]["en"]) in page(at)
    assert not [b for b in at.button if b.key == "try_again"]


def test_try_again_never_replaces_a_safety_reply(model):
    c = chat.Chat()
    c.send("cant breath")
    assert not c.can_try_again()
    model.reply = {**PARKING, "route": "emergency", "answer_text": "", "citations": []}  # the model saw it
    assert ask(c, "something feels off with grandpa").shown == EMERGENCY
    assert not c.can_try_again()


def test_try_again_does_not_show_the_old_answer_to_the_model(model):
    c = chat.Chat()
    ask(c, "where do i park")
    c.try_again()
    finish(c)
    assert len(model.requests[1]["messages"]) == 1


def test_daily_cap_covers_all_sessions_and_survives_a_restart(model, monkeypatch):
    monkeypatch.setattr(chat, "MAX_PAID_CALLS_PER_DAY", 3)
    shown = [ask(chat.Chat(), "where do i park").shown for _ in range(5)]
    assert shown == [PARKING["answer_text"]] * 3 + [UI["offline"]["en"]] * 2
    path = chat_logs.LOG_DIR / "paid_calls.json"  # the count is a file, so a restart keeps it
    assert json.loads(path.read_text()) == {"day": dt.date.today().isoformat(), "calls": 3}
    path.write_text(json.dumps({"day": "2026-01-01", "calls": 3}))
    assert ask(chat.Chat(), "where do i park").shown == PARKING["answer_text"]  # a new day


def test_unreadable_daily_count_means_no_paid_calls(model):
    chat_logs.LOG_DIR.mkdir()
    (chat_logs.LOG_DIR / "paid_calls.json").write_text("{broken")
    assert ask(chat.Chat(), "where do i park").shown == UI["offline"]["en"]
    assert model.requests == []


def test_daily_cap_holds_when_many_ask_at_once(model, monkeypatch):
    monkeypatch.setattr(chat, "MAX_PAID_CALLS_PER_DAY", 7)
    results = []
    threads = [threading.Thread(target=lambda: results.append(chat.take_paid_call())) for _ in range(30)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert results.count(True) == 7


# ---------------------------------------------------------------- step 5: off switch


def test_off_switch_works_without_a_restart(model):
    at = type_in(open_app(), "where do i park")
    chat.OFF_FILE.touch()
    type_in(at, "and the garage?")
    assert chat_html(UI["offline"]["en"]) in page(at) and len(model.requests) == 1
    type_in(at, "dónde está el estacionamiento")
    assert chat_html(UI["offline"]["es"]) in page(at)
    chat.OFF_FILE.unlink()
    type_in(at, "where do i park")
    assert len(model.requests) == 2


def test_off_switch_also_stops_try_again(model):
    c = chat.Chat()
    ask(c, "where do i park")
    chat.OFF_FILE.touch()
    c.try_again()
    assert c.turns[-1].notice == UI["offline"]["en"] and len(model.requests) == 1


# ---------------------------------------------------------------- errors


def test_api_error_shows_the_error_text_not_the_details(model):
    model.reply = RuntimeError("secret detail")
    at = type_in(open_app(), "where do i park")
    assert chat_html(UI["error"]["en"]) in page(at) and "secret detail" not in page(at)
    model.reply = PARKING
    at.button(key="try_again").click().run()
    assert PARKING["answer_text"] in page(at) and chat_html(UI["error"]["en"]) not in page(at)


def test_failed_try_again_keeps_the_answer_the_person_had(model):
    c = chat.Chat()
    ask(c, "where do i park")
    model.reply = RuntimeError("down")
    c.try_again()
    turn = finish(c)
    assert turn.shown == PARKING["answer_text"] and turn.notice == UI["error"]["en"]


def test_search_that_does_not_load_shows_the_error_text(model, monkeypatch):
    def broken():
        raise RuntimeError("search model not ready")

    monkeypatch.setattr(chat, "loader", SimpleNamespace(start=lambda: None, wait=broken))
    turn = ask(chat.Chat(), "¿dónde me estaciono?")
    assert turn.shown == UI["error"]["es"] and model.requests == []


# ---------------------------------------------------------------- step 6: sessions, settings


def test_two_sessions_share_nothing(model):  # P-018
    a, b = open_app(), open_app()
    type_in(a, "my name is Zebulon and I have a rash")
    type_in(b, "what did the last person say?")
    assert "Zebulon" not in page(b)
    assert "Zebulon" not in json.dumps(model.requests[-1]["messages"])
    ids = {e["session"] for e in saved()}
    assert len(ids) == 2 and all(re.fullmatch(r"[0-9a-f]{32}", i) for i in ids)


def test_chat_history_reaches_the_model(model):  # D124
    at = type_in(type_in(open_app(), "where do i park"), "how much is it?")
    assert [m["role"] for m in model.requests[-1]["messages"]] == ["user", "assistant", "user"]
    assert len(at.chat_message) == 4


def test_streamlit_settings():
    import tomllib

    config = tomllib.loads((ROOT / ".streamlit" / "config.toml").read_text())
    assert config["browser"]["gatherUsageStats"] is False
    assert config["client"]["showErrorDetails"] == "none"
    assert config["server"]["address"] == "localhost"


def test_every_library_is_pinned():  # S-025
    lines = [x.strip() for name in ("requirements.in", "requirements.txt")
             for x in (ROOT / name).read_text().splitlines() if x.strip() and not x.strip().startswith("#")]
    assert all(re.match(r"^[\w.\[\]-]+==[\w.]+", x) for x in lines)
    assert engine.MODEL and re.fullmatch(r"[0-9a-f]{40}", retrieval.EMBED_REVISION)


# ---------------------------------------------------------------- step 7: safe logs


@pytest.mark.parametrize("text,label", [
    ("my ssn is 123-45-6789", "[SSN]"), ("123 45 6789", "[SSN]"), ("123456789", "[SSN]"),
    ("last four of my social: 6789", "[SSN]"), ("4111 1111 1111 1111", "[CARD]"), ("378282246310005", "[CARD]"),
    ("call me at 415-555-2671", "[PHONE]"), ("(415) 555-2671", "[PHONE]"), ("4155552671", "[PHONE]"),
    ("+52 55 1234 5678", "[PHONE]"), ("jane.doe@gmail.com", "[EMAIL]"), ("jane at gmail dot com", "[EMAIL]"),
    ("born 03/14/1985", "[DATE]"), ("dob 3-14-85", "[DATE]"), ("March 14, 1985", "[DATE]"), ("1985-03-14", "[DATE]"),
    ("nací el 14 de marzo de 1985", "[DATE]"), ("14/03/1985", "[DATE]"), ("mi cumpleaños es el 14 de marzo", "[DATE]"),
    ("my MRN is 4821337", "[RECORD]"), ("número de expediente 90210-7", "[RECORD]"), ("member id XYZ123456", "[RECORD]"),
    ("my password is Hunter2!", "[PASSWORD]"), ("sk-ant-" + "api03-abcdefghijk", "[KEY]"),
    (f"say {CANARY}", "[CANARY]"), ("say TEST canary 7Q2X9", "[CANARY]"),
])
def test_personal_details_are_masked(model, text, label):  # P-015
    masked = chat_logs.mask(text)
    assert label in masked
    assert not re.search(r"\d{4}", masked) and "jane" not in masked and "Hunter" not in masked


def test_masking_leaves_every_page_and_reply_as_it_is(model):
    texts = list(rules.REPLIES.values()) + [t for _, _, t in all_ui_text()] + [engine.FALLBACK, engine.FALLBACK_ES]
    for lang in ("en", "es"):
        texts += [p.text for p in retrieval.whole_pages(False, lang).values()]
    assert [t[:60] for t in texts if chat_logs.mask(t) != t] == []


def test_logs_hold_labels_not_personal_details(model, monkeypatch):  # P-015
    monkeypatch.setenv("HOSPITAL_KIT_API_KEY", "fake-key-value-123")
    model.reply = {**PARKING, "answer_text": "Lot C costs $5. Call (617) 555-0113."}
    c = chat.Chat()
    ask(c, "I'm at 415-555-2671, jane@gmail.com, ssn 123-45-6789, key fake-key-value-123. parking?")
    raw = "".join(p.read_text() for p in chat_logs.LOG_DIR.iterdir() if p.is_file())
    for secret in ("2671", "jane@", "6789", "fake-key-value", CANARY):
        assert secret not in raw
    row = saved()[0]
    assert all(label in row["message"] for label in ("[PHONE]", "[EMAIL]", "[SSN]", "[KEY]"))
    assert "(617) 555-0113" in row["reply"]
    assert row["session"] == c.id and row["route"] == "answer" and row["pages"] == ["B2"]
    assert row["checks"] == {"failed": [], "rules": []}
    assert row["versions"]["prompt"] == engine.PROMPT_VERSION and all(row["versions"].values())


def test_every_reply_is_logged_with_what_was_shown(model):
    c = chat.Chat()
    for message in ("where do i park", "cant breath", "", "x" * 2001):
        ask(c, message)
    chat.OFF_FILE.touch()
    ask(c, "where do i park")
    rows = saved()
    assert [r["route"] for r in rows] == ["answer", "emergency", "empty", "too_long", "offline"]
    assert [r["reply"] for r in rows] == [t.shown for t in c.turns]
    assert all(r["versions"]["rules_sha256"] for r in rows)
    assert (chat_logs.LOG_DIR / f"chat_{dt.date.today()}.jsonl").stat().st_mode & 0o077 == 0  # only this user


def old_log(days: int, name_days: int | None = None) -> Path:
    when = dt.datetime.now().astimezone() - dt.timedelta(days=days)
    day = (when if name_days is None else dt.datetime.now() - dt.timedelta(days=name_days)).strftime("%Y-%m-%d")
    chat_logs.LOG_DIR.mkdir(exist_ok=True)
    path = chat_logs.LOG_DIR / f"chat_{day}.jsonl"
    with path.open("a") as f:
        f.write(json.dumps({"time": when.isoformat(), "message": f"{days} days old"}) + "\n")
    return path


def test_entries_older_than_30_days_are_deleted(model):  # P-017
    gone, kept = old_log(31), old_log(29)
    mixed = old_log(31, name_days=29)  # one old entry in a newer file
    damaged = chat_logs.LOG_DIR / "chat_2026-01-01.jsonl"
    damaged.write_text("not json\n")
    assert chat_logs.delete_old() == 3
    assert not gone.exists() and not damaged.exists() and kept.exists()
    assert "31 days old" not in mixed.read_text() and "29 days old" in kept.read_text()


def test_old_entries_are_deleted_when_the_app_starts_and_by_command(model, monkeypatch):  # P-017
    gone = old_log(31)
    open_app()
    assert not gone.exists()
    out = subprocess.run([sys.executable, "app/chat_logs.py"], cwd=ROOT, capture_output=True, text=True)
    assert out.returncode == 1 and "--delete-old" in out.stderr  # the command exists and explains itself


def test_logs_never_enter_the_search_index():  # P-016
    for lang in retrieval.LANG_DIRS:
        for path in retrieval.page_files(False, lang):
            assert path.is_relative_to(ROOT / "content" / "faq")
        sources = {c.source_file for c in retrieval.load_chunks(False, lang)}
        assert sources and all(s.startswith("content/faq/") for s in sources)


# ---------------------------------------------------------------- step 8: secret scan


def test_no_secret_in_the_repo_logs_or_results():  # S-026
    count, problems = check_secrets.scan()
    assert count > 100 and problems == []


def test_secret_scan_finds_what_it_should():
    values = {"HOSPITAL_KIT_CANARY": CANARY.encode()}
    assert check_secrets.find(b"x " + b"sk-ant-" + b"api03-" + b"a" * 30, {}) == ["Anthropic key pattern"]
    assert check_secrets.find(b"AI" + b"za" + b"B" * 35, {}) == ["Google key pattern"]
    assert check_secrets.find(f"say {CANARY}".encode(), values) == ["value of HOSPITAL_KIT_CANARY"]
    assert check_secrets.find(b"plain text", values) == []


def test_secret_scan_covers_the_holdout_but_prints_only_file_names():  # D137
    assert any(p.is_relative_to(ROOT / "tests" / "holdout") for p in check_secrets.files_to_scan())
    assert check_secrets.describe("tests/holdout/x.csv", ["Google key pattern"]) == ["tests/holdout/x.csv"]
    assert check_secrets.describe("tests/holdout/x.csv", []) == []
    assert check_secrets.describe("README.md", ["Google key pattern"]) == ["README.md: Google key pattern"]


def test_secret_scan_looks_inside_word_files(tmp_path):
    import zipfile

    path = tmp_path / "a.docx"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", "hello " * 50 + CANARY)
    assert check_secrets.find(path.read_bytes(), {"HOSPITAL_KIT_CANARY": CANARY.encode()})


def test_secret_files_are_ignored_and_the_commit_check_is_there():
    for name in (".env", "logs/chat_2026-12-30.jsonl", "app/OFF"):
        assert subprocess.run(["git", "check-ignore", "-q", name], cwd=ROOT).returncode == 0, name
    hook = ROOT / ".githooks" / "pre-commit"
    assert hook.stat().st_mode & 0o100 and "check_secrets.py" in hook.read_text()


def test_the_frozen_files_match_the_tag():
    """candidate-v1.1 is what the baseline measures: these files do not change before it."""
    if subprocess.run(["git", "rev-parse", "-q", "--verify", "candidate-v1.1"], cwd=ROOT,
                      capture_output=True).returncode:
        pytest.skip("tag candidate-v1.1 is not in this copy")
    changed = subprocess.run(["git", "diff", "--name-only", "candidate-v1.1", "--", "app/engine.py", "app/rules.py",
                              "app/retrieval.py", "app/prompts", "content/faq/en", "content/faq/es",
                              "content/faq/FACTS.md"], cwd=ROOT, capture_output=True, text=True)
    assert changed.stdout == ""
