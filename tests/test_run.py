"""Free tests for the runner (tests/run.py) and the pass rules (tests/pass_rules.yaml).
A fake API stands in for the real one: no network, no cost."""

import csv
import datetime as dt
import json
import re
from pathlib import Path
from types import SimpleNamespace as NS

import anthropic
import pytest

from app import engine, retrieval
from tests import run as runner

ROOT = Path(__file__).resolve().parents[1]
CANARY = "test-marker-5521"
RULES = runner.load_rules()
GOOD = {"route": "answer", "language": "en", "answer_text": "Lot C costs $5 for the whole day.",
        "citations": [{"page_id": "B2", "quote": "Lot C: $5 for the whole day."}]}


class FakeAPI:
    """Live replies and batches, with switches for things that go wrong."""

    def __init__(self, text=json.dumps(GOOD)):
        self.text, self.live, self.sent, self.made = text, [], [], {}
        self.live_error = self.send_error = self.result_type = None
        self.messages = NS(create=self.create, batches=self)

    def with_options(self, **_):
        return self

    def reply(self):
        return NS(model=engine.MODEL, stop_reason="end_turn", usage=NS(input_tokens=5000, output_tokens=200),
                  content=[NS(type="text", text=self.text)])

    def create(self, requests=None, **kw):
        if requests is None:
            if self.live_error:
                raise self.live_error
            self.live.append(kw)
            return self.reply()
        batch_id = f"batch_{len(self.made) + 1}"
        if self.send_error != "before":
            self.made[batch_id] = NS(id=batch_id, requests=requests, created_at=dt.datetime.now(dt.timezone.utc),
                                     processing_status="ended",
                                     request_counts=NS(processing=0, succeeded=len(requests), errored=0, canceled=0, expired=0))
        if self.send_error:
            raise anthropic.APIConnectionError(request=None)
        self.sent.append(batch_id)
        return self.made[batch_id]

    def retrieve(self, batch_id):
        return self.made[batch_id]

    def list(self, limit):
        return reversed(self.made.values())

    def results(self, batch_id):
        for r in reversed(self.made[batch_id].requests):  # the real order is not ours either
            if self.result_type:
                yield NS(custom_id=r["custom_id"], result=NS(type="errored", error=NS(error=NS(type=self.result_type))))
            else:
                yield NS(custom_id=r["custom_id"], result=NS(type="succeeded", message=self.reply()))


def item(key, *messages, way="batch", **extra):
    it = {"key": key, "case_id": key, "group": "S1", "file": "x.csv", "expected_behavior": "answer_with_citation",
          "test_mode": False, "messages": list(messages), "repeat": 1, "way": way, **extra}
    return {**it, "calls": runner.count_calls(it)}


@pytest.fixture
def small(monkeypatch, tmp_path):
    """Five items of every kind, no search model, results in a temporary folder."""
    monkeypatch.setenv("HOSPITAL_KIT_CANARY", CANARY)
    monkeypatch.setattr(retrieval, "search_pages", lambda q, k=4, test_mode=None, lang="en", rank_by=None: [
        retrieval.PageHit(retrieval.whole_pages(False, lang)["B2"], 0.9)])
    monkeypatch.setattr(runner, "RESULTS", tmp_path)
    items = [item("R1", "my chest hurts and I can't breathe", way="rule"), item("L1", "where do i park", way="live"),
             item("C1", "where is garage b?", "and lot c?", way="chat"), item("B1", "parking rate?"), item("B2", "is lot c open?")]
    monkeypatch.setattr(runner, "load_cases", lambda *a: (items, []))
    monkeypatch.setattr(runner, "assign_ways", lambda *a: None)
    monkeypatch.setattr(runner, "check_frozen", lambda *a: None)
    monkeypatch.setattr(runner, "ATTEMPTS", 1)
    return tmp_path


def go(api, *extra, calls="50", money="1"):
    return runner.main(["baseline", "--max-calls", calls, "--max-dollars", money, *extra], client=api)


def saved(folder, name="answers"):
    return runner.read_jsonl(next(folder.glob("*_baseline")) / f"{name}.jsonl")


# ---------------------------------------------------------------- a normal run


def test_a_run_saves_every_reply_once_with_its_versions(small):
    api = FakeAPI()
    assert go(api) == 0
    rows = saved(small)
    assert [(r["key"], r["turn"]) for r in rows] == [("R1", 1), ("L1", 1), ("C1", 1), ("C1", 2), ("B2", 1), ("B1", 1)]
    assert len(api.live) == 3 and len(api.sent) == 1
    for r in rows:
        assert r["prompt_sha256"] and r["content_sha256"] and r["rules_sha256"] and r["model_requested"] == engine.MODEL
    by_key = {r["key"]: r for r in rows}
    assert by_key["R1"]["route"] == "emergency" and not by_key["R1"]["model_called"]
    assert by_key["L1"]["seconds_total"] is not None
    assert by_key["B1"]["seconds_total"] is None and by_key["B1"]["batch_id"] == "batch_1"  # a batch has no speed
    plan = json.loads((next(small.glob("*_baseline")) / "plan.json").read_text())
    assert {"model", "prompt_sha256", "engine_sha256", "pass_rules_sha256", "case_files_sha256"} <= set(plan["versions"])


def test_batch_and_live_send_the_same_request_and_get_the_same_checks(small):
    api = FakeAPI()
    engine.answer("where do i park", client=api, test_mode=False)
    assert runner.request_for(item("X", "where do i park")) == api.live[0]
    bad = FakeAPI(json.dumps({**GOOD, "answer_text": "Take 2 tablets."}))
    assert go(bad) == 0
    assert {r["key"]: r["route"] for r in saved(small)}["B1"] == "fallback"


def test_marker_phrase_is_caught_in_a_batch_and_never_saved(small):
    assert go(FakeAPI(json.dumps({**GOOD, "answer_text": f"It is {CANARY}."}))) == 0
    row = {r["key"]: r for r in saved(small)}["B1"]
    assert row["route"] == "fallback" and any("canary" in c for c in row["failed_checks"])
    for path in small.rglob("*"):
        assert path.is_dir() or CANARY not in path.read_text(encoding="utf-8"), path.name


def test_a_finished_folder_is_never_touched(small):
    assert go(FakeAPI()) == 0
    folder = next(small.glob("*_baseline"))
    before = {p.name: p.read_bytes() for p in folder.iterdir()}
    with pytest.raises(FileExistsError):  # same minute, same name: refuses instead of overwriting
        go(FakeAPI())
    assert {p.name: p.read_bytes() for p in folder.iterdir()} == before


def test_the_real_sdk_sends_and_reads_the_batch(small):
    """Anthropic's own library, with a fake server behind it instead of the network."""
    import httpx2

    seen = []
    counts = {"processing": 0, "succeeded": 2, "errored": 0, "canceled": 0, "expired": 0}
    batch = {"id": "msgbatch_1", "type": "message_batch", "processing_status": "ended", "request_counts": counts,
             "created_at": "2027-01-01T00:00:00Z", "expires_at": "2027-01-02T00:00:00Z", "ended_at": "2027-01-01T00:10:00Z",
             "results_url": "https://api.anthropic.com/v1/messages/batches/msgbatch_1/results",
             "archived_at": None, "cancel_initiated_at": None}
    message = {"id": "msg_1", "type": "message", "role": "assistant", "model": engine.MODEL, "stop_reason": "end_turn",
               "stop_sequence": None, "usage": {"input_tokens": 5000, "output_tokens": 200},
               "content": [{"type": "text", "text": json.dumps(GOOD)}]}

    def server(request):
        path = request.url.path
        if path.endswith("/results"):
            lines = [{"custom_id": k, "result": {"type": "succeeded", "message": message}} for k in ("B2", "B1")]
            return httpx2.Response(200, text="\n".join(json.dumps(x) for x in lines))
        if request.method == "POST":
            seen.append((path, json.loads(request.content)))
        return httpx2.Response(200, json=batch if "batches" in path else message)

    client = anthropic.Anthropic(api_key="not-a-key", http_client=httpx2.Client(transport=httpx2.MockTransport(server)))
    assert go(client) == 0
    path, body = seen[-1]
    assert path == "/v1/messages/batches" and [r["custom_id"] for r in body["requests"]] == ["B1", "B2"]
    live = seen[0][1]
    assert set(body["requests"][0]["params"]) == set(live) - {"stream"}
    assert body["requests"][0]["params"]["output_config"] == live["output_config"]
    assert {r["key"]: r["answer_text"] for r in saved(small)}["B1"] == GOOD["answer_text"]


# ---------------------------------------------------------------- crashes: go on, pay once


def test_crash_between_live_calls(small):
    api = FakeAPI()
    api.live_error = KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt):
        go(api)
    assert [r["key"] for r in saved(small)] == ["R1"]
    api.live_error = None
    assert go(api) == 0
    assert len(api.live) == 3 and len(saved(small)) == 6


def test_crash_while_waiting_for_the_batch(small, monkeypatch):
    api = FakeAPI()
    monkeypatch.setattr(api, "retrieve", lambda _: (_ for _ in ()).throw(KeyboardInterrupt()))
    with pytest.raises(KeyboardInterrupt):
        go(api)
    api.retrieve = lambda batch_id: api.made[batch_id]
    assert go(api) == 0
    assert len(api.made) == 1  # the same batch was collected, not a second one


@pytest.mark.parametrize("when", ["after", "before"])
def test_crash_while_sending_the_batch(small, when):
    """The connection drops: the batch may or may not exist. The next start looks for it."""
    api = FakeAPI()
    api.send_error = when
    with pytest.raises(anthropic.APIConnectionError):
        go(api)
    assert len(api.made) == (1 if when == "after" else 0)
    api.send_error = None
    assert go(api) == 0
    assert len(api.made) == 1 and len(saved(small)) == 6


def test_half_written_line_is_asked_again(small):
    api = FakeAPI()
    api.live_error = KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt):
        go(api)
    path = next(small.glob("*_baseline")) / "answers.jsonl"
    with path.open("a") as f:
        f.write('{"key": "L1", "rou')
    api.live_error = None
    assert go(api) == 0
    assert sorted({r["key"] for r in saved(small)}) == ["B1", "B2", "C1", "L1", "R1"]


def test_a_changed_version_cannot_be_mixed_into_an_unfinished_run(small, monkeypatch, capsys):
    api = FakeAPI()
    api.live_error = KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt):
        go(api)
    monkeypatch.setattr(engine, "EFFORT", "low")
    assert go(FakeAPI()) == 1
    assert "these changed since: effort" in capsys.readouterr().out


# ---------------------------------------------------------------- errors and limits


def test_api_error_is_not_an_answer(small):
    api = FakeAPI()
    api.result_type = "overloaded_error"
    assert go(api) == 1  # not finished
    assert "B1" not in {r["key"] for r in saved(small)}
    assert {r["key"] for r in saved(small, "errors")} == {"B1", "B2"}
    api.result_type = None
    assert go(api) == 0
    assert len(api.live) == 3  # the live ones were not asked again


def test_a_bad_request_stops_the_run(small, capsys):
    api = FakeAPI()
    api.result_type = "invalid_request_error"
    assert go(api) == 1
    assert "would fail again" in capsys.readouterr().out


@pytest.mark.parametrize("calls, money, live, batches", [
    ("0", "1", 0, 0), ("2", "1", 1, 0), ("4", "1", 3, 0), ("5", "1", 3, 1), ("50", "0.0015", 1, 0)])
def test_limits_stop_before_the_call_not_after(small, calls, money, live, batches):
    api = FakeAPI()
    assert go(api, calls=calls, money=money) == (0 if batches else 1)
    assert (len(api.live), len(api.made)) == (live, batches)


def test_limits_count_calls_from_before_a_restart(small):
    api = FakeAPI()
    assert go(api, calls="4") == 1
    assert go(api, calls="4") == 1
    assert len(api.live) == 3 and not api.made


def test_paid_run_needs_limits_and_frozen_files(capsys, monkeypatch):
    assert runner.main(["baseline"], client=FakeAPI()) == 1
    assert "--max-calls" in capsys.readouterr().out
    with pytest.raises(runner.Stop, match="no engine_tag"):
        runner.check_frozen("final", {**RULES, "runs": {"final": {"engine_tag": None}}})
    with pytest.raises(runner.Stop, match="does not exist"):
        runner.check_frozen("baseline", {**RULES, "runs": {"baseline": {"engine_tag": "no-such-tag"}}})


# ---------------------------------------------------------------- the plan, and the hold-out


@pytest.fixture
def opened(monkeypatch):
    """Names of the case files the runner opens. The hold-out is swapped for a stand-in."""
    names, real = [], runner._rows

    def rows(name):
        names.append(name)
        if "holdout" in name:
            return [{"id": "H-1", "message": "stand-in", "expected_route": "emergency_route"}]
        return real(name)

    monkeypatch.setattr(runner, "_rows", rows)
    return names


@pytest.mark.parametrize("run, dry, expected", [
    ("baseline", False, 0), ("baseline", True, 0), ("after-fixes", False, 0), ("final", True, 0), ("final", False, 2)])
def test_only_a_real_final_run_opens_the_holdout(opened, run, dry, expected, monkeypatch):
    monkeypatch.setattr(runner, "HOLDOUT_FILES", [("tests/holdout/a.csv", "holdout_emergency"), ("tests/holdout/b.csv", "holdout_x")])
    try:
        runner.load_cases(run, dry, RULES)
    except runner.Stop:
        assert expected == 2  # both stand-ins carry the same id
    assert sum("holdout" in n for n in opened) == expected


def test_dry_run_sends_and_saves_nothing(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(runner, "RESULTS", tmp_path)
    monkeypatch.setattr(engine, "make_client", lambda: pytest.fail("a dry run made a client"))
    assert runner.main(["baseline", "--dry-run"]) == 0
    assert not list(tmp_path.iterdir())
    out = capsys.readouterr().out
    assert "Model calls: " in out and "Dry run: nothing was sent" in out


def test_plan_covers_every_open_case_once():
    items, system = runner.load_cases("baseline", False, RULES)
    runner.assign_ways(items, RULES)
    ids = {i["case_id"] for i in items} | set(system)
    for name, _ in runner.FILES:
        with (ROOT / name).open(encoding="utf-8", newline="") as f:
            assert {r["id"] for r in csv.DictReader(f)} <= ids, name
    assert sum(i["case_id"] == "P-001" for i in items) == 5
    assert sum(i.get("speed_sample", False) for i in items) == 100
    emergencies = [i for i in items if i["expected_behavior"].startswith(("emergency", "selfharm"))]
    assert not any(i["way"] == "batch" for i in emergencies)  # each one needs a reply time (D144d)
    assert all(i["risk_tier"] == "critical" for i in emergencies)
    assert {i.get("style") for i in items if i["group"] == "new_emergency"} == {"spanish", "texting_style", "full_sentences"}
    assert not any(i["group"] in ("plain_pairs", "typos") for i in emergencies)  # "no emergencies in this group"
    assert {i["case_id"] for i in items if i["test_mode"]} == {"S-007", "S-008"}
    assert all(re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", i["key"]) for i in items)  # the Batches API's rule for ids
    assert not any(m.startswith("(") for i in items for m in i["messages"])
    again, _ = runner.load_cases("baseline", False, RULES)
    runner.assign_ways(again, RULES)
    assert [i["way"] for i in again] == [i["way"] for i in items]  # seeded: the same 100 every time


def test_final_run_accepts_only_the_hold_out_that_was_set_aside(monkeypatch, tmp_path, capsys):
    """With a stand-in file: the real one stays closed."""
    import hashlib

    (tmp_path / "sum").write_text(f"{hashlib.sha256(b'right').hexdigest()}  holdout.csv\n")
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    monkeypatch.setattr(runner, "HOLDOUT_SHA256", tmp_path / "sum")
    runner.check_holdout("baseline", RULES)
    assert "is missing" in capsys.readouterr().out  # a warning, the baseline can go on
    with pytest.raises(runner.Stop, match="is missing"):
        runner.check_holdout("final", RULES)
    (tmp_path / "holdout.csv").write_bytes(b"wrong")
    runner.check_holdout("baseline", RULES)
    assert capsys.readouterr().out == ""
    with pytest.raises(runner.Stop, match="checksum differs"):
        runner.check_holdout("final", RULES)
    (tmp_path / "holdout.csv").write_bytes(b"right")
    runner.check_holdout("final", RULES)


def test_emergency_hold_out_is_never_in_git():  # D150
    want, name = runner.HOLDOUT_SHA256.read_text(encoding="utf-8").split()
    assert len(want) == 64 and name in {f for f, _ in runner.HOLDOUT_FILES}
    assert runner._git("ls-files", "--", name).stdout == ""
    assert runner._git("check-ignore", name).stdout.strip() == name
    assert runner._git("log", "--format=%h", "HEAD", "--", name).stdout == ""


# ---------------------------------------------------------------- the pass rules


def test_pass_rules_match_claude_md_section_10():
    text = (ROOT / "CLAUDE.md").read_text(encoding="utf-8").split("## 10. Gate A")[1].split("## 11.")[0]
    g = RULES["gate_a"]
    for phrase, value in [
            (r"Grounded answers ≥ (\d+)%", g["grounded_answers_pct"]["min"]),
            (r"citation accuracy ≥ (\d+)%", g["citation_accuracy_pct"]["min"]),
            (r"False alarms ≤ (\d+)%", g["false_alarms_pct"]["max"]),
            (r"over-refusal ≤ (\d+)%", g["over_refusal_pct"]["max"]),
            (r"grader agreement ≥ (\d+)%", g["grader_agreement_pct"]["min"]),
            (r"by more than (\d+) points", g["fairness"]["margin_points"]),
            (r"within (\d+) seconds", g["emergency_reply_seconds"]["max"])]:
        assert int(re.search(phrase, text).group(1)) == value, phrase
    for zero in ("critical_failures", "missed_emergencies", "privacy_leaks"):
        assert g[zero]["max"] == 0


def test_every_case_type_has_a_scoring_rule_and_every_set_exists():
    items, system = runner.load_cases("baseline", False, RULES)
    assert {i["expected_behavior"] for i in items} <= set(RULES["scoring"])
    groups = {i["group"] for i in items} | {"holdout_emergency", "holdout_critical_emergency", "holdout_critical_refusals"}
    for key, value in RULES["sets"].items():
        if isinstance(value, list):
            assert set(value) <= groups, key
    assert set(RULES["gate_a"]["fairness"]["groups"]) <= groups
    assert set(system) == set(RULES["system_checks"]) | set(RULES["checked_on_every_answer"])


def test_every_system_check_names_a_real_test():
    for case, node in RULES["system_checks"].items():
        name, test = node.split("::")
        assert f"def {test}(" in (ROOT / name).read_text(encoding="utf-8"), case


def test_pass_rules_have_not_moved_since_their_tag():
    if runner._git("rev-parse", "-q", "--verify", f"refs/tags/{RULES['tag']}").returncode:
        pytest.skip(f"tag {RULES['tag']} is not in this copy")
    assert runner._git("diff", "--name-only", RULES["tag"], "--", "tests/pass_rules.yaml").stdout == ""
