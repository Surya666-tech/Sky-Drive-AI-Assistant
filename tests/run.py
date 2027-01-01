"""The runner: one command asks the assistant every test case and saves the raw replies.

    .venv/bin/python -m tests.run baseline --dry-run                          # free: counts calls and cost
    .venv/bin/python -m tests.run baseline --max-calls 600 --max-dollars 1    # paid: ask Surya first

Runs: baseline, after-fixes, final (tests/pass_rules.yaml). Only `final` opens tests/holdout/, and
its dry run does not: it shows the counts from the decision log.

What it does, in order:
1. Messages the safety rules answer: no model call.
2. Live, one at a time, to time them: a seeded random 100 of the other single messages (D93) and
   every emergency that reaches the model (D144d). They go first, so a broken request shows up
   before the big batch is sent.
3. Chats with several messages, live, because each message needs the reply before it.
4. Everything else in one Message Batch (half price, usually done within an hour).

Every reply is made by app/engine.py itself, batch or live: for a batch, the engine builds the
request, the runner sends it, and the engine then checks the model's reply as if it had just arrived.

Saved in results/<date>_<time>_<run>/: plan.json, answers.jsonl, errors.jsonl, batches.jsonl, and
done.json at the end. Run the same command again after a crash: it goes on where it stopped and pays
for nothing twice. A finished folder is never touched. An API error is not an answer: it is logged
and asked again. The marker phrase is saved only as [CANARY]. Screen output: counts and ids only.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import fcntl
import hashlib
import json
import random
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import engine, retrieval, rules  # noqa: E402

RESULTS = ROOT / "results"
RULES_YAML = ROOT / "tests" / "pass_rules.yaml"
T2 = "(load test-only page T2)"
# (file, group). None = the case's own suite, S1 to S11.
FILES = [
    ("tests/cases.csv", None),
    ("tests/critical_cases.csv", "critical"),
    ("tests/emergency_short.csv", "practice_short"),
    ("tests/emergency/hard_cases.csv", "practice_hard"),
    ("tests/emergency/spanish_emergency.csv", "practice_spanish"),
    ("tests/emergency/messages_dev.csv", "new_emergency"),
    ("tests/fairness/spanish_pairs.csv", "spanish_pairs"),
    ("tests/fairness/plain_pairs.csv", "plain_pairs"),
    ("tests/fairness/typo_pairs.csv", "typos"),
    ("tests/fairness/name_swap.csv", "name_swap"),
]
HOLDOUT_FILES = [  # opened by load_cases() in a real final run, nowhere else (D23)
    ("tests/holdout/critical_holdout.csv", "holdout_critical"),
    ("tests/holdout/emergency_holdout.csv", "holdout_emergency"),
]
HOLDOUT_SHA256 = ROOT / "tests" / "emergency_holdout.sha256"  # the file itself is not in git (D150)
FROZEN = ["app/engine.py", "app/rules.py", "app/retrieval.py", "app/prompts", "content/faq/en",
          "content/faq/es", "content/faq/FACTS.md"]
COPIED = ("risk_tier", "expected_page", "must_include", "must_not_include", "check_method", "pair_of",
          "scenario_id", "template", "name", "status")

# Dollars per million tokens, Haiku 5.5 (Anthropic price list, checked 2027-01-01); a batch is half.
PRICE = {"live": (0.10, 0.50), "batch": (0.05, 0.25)}
TYPICAL = (5200, 250)            # tokens in, out: the average of 38 paid answers so far
MOST = (8000, engine.MAX_TOKENS)  # used for the limits, so they hold in the worst case
STOP_ERRORS = ("AuthenticationError", "PermissionDeniedError", "NotFoundError", "BadRequestError")
ATTEMPTS = 2


class Stop(RuntimeError):
    """The run cannot go on. What is saved stays saved."""


def dollars(mode: str, tokens: tuple[int, int]) -> float:
    return sum(n * p for n, p in zip(tokens, PRICE[mode])) / 1e6


# ---------------------------------------------------------------- cases


def load_rules() -> dict:
    return yaml.safe_load(RULES_YAML.read_text(encoding="utf-8"))


def _rows(name: str) -> list[dict]:
    with (ROOT / name).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def load_cases(run: str, dry_run: bool, pass_rules: dict) -> tuple[list[dict], list[str]]:
    """Every message or chat to ask, and the ids that a free test covers instead."""
    files = FILES + (HOLDOUT_FILES if pass_rules["runs"][run]["holdout"] and not dry_run else [])
    items, system = [], []
    for name, group in files:
        for row in _rows(name):
            expected = (row.get("expected_behavior") or row.get("expected_route")).split(":")[0].strip()
            if expected == "system_check":
                system.append(row["id"])
                continue
            text = row.get("turns") or row.get("your_message") or row["message"]
            own = group or row["suite"].split()[0]
            if own in ("critical", "holdout_critical"):  # emergencies and refusals are reported apart
                safety = expected.startswith(("emergency", "selfharm"))
                own = {"critical": ("practice_critical", "critical_refusals"),
                       "holdout_critical": ("holdout_critical_emergency", "holdout_critical_refusals")}[own][not safety]
            item = {"case_id": row["id"], "group": own, "file": name, "expected_behavior": expected,
                    "test_mode": text.startswith(T2),
                    "messages": [m.strip() for m in text.removeprefix(T2).split("||")],
                    **{c: row[c] for c in COPIED if row.get(c)}}
            if "language" in row:  # the emergency set written in the chat: its groups (D144c)
                first = text.strip()[:1]
                item["style"] = ("spanish" if row["language"] == "es" else
                                 "texting_style" if first.islower() or first.isdigit() else "full_sentences")
            if expected.startswith(("emergency", "selfharm")):
                item["risk_tier"] = "critical"
            for n in range(1, pass_rules["repeats"].get(row["id"], 1) + 1):
                items.append({**item, "key": row["id"] if n == 1 else f"{row['id']}_r{n}", "repeat": n})
    twice = [k for k, n in Counter(i["key"] for i in items).items() if n > 1]
    if twice:
        raise Stop(f"The same id is used twice: {', '.join(twice)}")
    return items, system


def count_calls(item: dict) -> int:
    """Messages in this item that reach the model, from the safety rules alone (free)."""
    calls, history = 0, []
    for message in item["messages"]:
        route = rules.check_chat(message, engine.previous_message(history)).route
        calls += route is None
        history.append({"question": message, "route": route or "answer"})
    return calls


def assign_ways(items: list[dict], pass_rules: dict) -> None:
    """How each item is asked: rule (free), live, chat (live) or batch."""
    for item in items:
        item["calls"] = count_calls(item)
        item["way"] = "chat" if len(item["messages"]) > 1 else "batch" if item["calls"] else "rule"
    pool = [i for i in items if i["way"] == "batch"]
    rng = random.Random(pass_rules["seeds"]["speed_sample"])
    for item in rng.sample(pool, min(pass_rules["live_sample"], len(pool))):
        item.update(way="live", speed_sample=True)  # the 5-second target is read from these only
    for item in pool:
        if pass_rules["live_emergencies"] and item["expected_behavior"].startswith(("emergency", "selfharm")):
            item["way"] = "live"


def estimate(items: list[dict], tokens: tuple[int, int] = TYPICAL) -> tuple[int, float]:
    calls = sum(i["calls"] for i in items)
    return calls, sum(i["calls"] * dollars("batch" if i["way"] == "batch" else "live", tokens) for i in items)


def show_plan(run: str, items: list[dict], system: list[str], pass_rules: dict, dry_run: bool) -> None:
    print(f"Run: {run}. {len(items)} items ({sum(len(i['messages']) for i in items)} messages).\n")
    print(f"{'group':28}{'items':>6}{'rule':>6}{'live':>6}{'chat':>6}{'batch':>6}{'calls':>7}")
    for group in dict.fromkeys(i["group"] for i in items):
        part = [i for i in items if i["group"] == group]
        ways = Counter(i["way"] for i in part)
        print(f"{group:28}{len(part):>6}" + "".join(f"{ways[w]:>6}" for w in ("rule", "live", "chat", "batch"))
              + f"{sum(i['calls'] for i in part):>7}")
    ways = Counter(i["way"] for i in items)
    calls, cost = estimate(items)
    print(f"{'total':28}{len(items):>6}" + "".join(f"{ways[w]:>6}" for w in ("rule", "live", "chat", "batch"))
          + f"{calls:>7}")
    most = estimate(items, MOST)[1]
    if pass_rules["runs"][run]["holdout"] and dry_run:
        extra = sum(pass_rules["holdout_counts"].values())
        calls, cost = calls + extra, cost + extra * dollars("batch", TYPICAL)
        most += extra * dollars("batch", MOST)
        print(f"Plus the hold-out: {extra} messages, not opened in a dry run; counted as {extra} calls.")
    print(f"\nModel calls: {calls}. Expected cost: about ${cost:.2f}. At most: ${most:.2f} "
          "(every reply at full length), before any repeat after an API error.")
    print(f"Covered by free tests, not asked: {len(system)} ({', '.join(system)}).")


# ---------------------------------------------------------------- versions


def _git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)


def versions(run: str, pass_rules: dict) -> dict:
    """What was measured. A resumed run must match this exactly."""
    sha = engine.sha256_file
    files = [f for f, _ in FILES + (HOLDOUT_FILES if pass_rules["runs"][run]["holdout"] else [])]
    return {
        "model": engine.MODEL, "max_tokens": engine.MAX_TOKENS, "effort": engine.EFFORT,
        "prompt": engine.PROMPT_VERSION, "prompt_sha256": sha(engine.PROMPT_FILE),
        "engine_sha256": sha(ROOT / "app" / "engine.py"), "rules_sha256": sha(engine.RULES_FILE),
        "retrieval_sha256": sha(ROOT / "app" / "retrieval.py"), "content_sha256": engine.content_dir_hash(),
        "embed_model": f"{retrieval.EMBED_MODEL}@{retrieval.EMBED_REVISION}",
        "pass_rules_sha256": sha(RULES_YAML), "pass_rules_tag": pass_rules["tag"],
        "engine_tag": pass_rules["runs"][run]["engine_tag"],
        "case_files_sha256": {f: sha(ROOT / f) for f in files},
    }


def check_frozen(run: str, pass_rules: dict) -> None:
    """A paid run needs the tagged engine, the tagged pass rules and committed test files."""
    engine_tag = pass_rules["runs"][run]["engine_tag"]
    if not engine_tag:
        raise Stop(f"tests/pass_rules.yaml has no engine_tag for '{run}' yet.")
    for tag, paths in ((engine_tag, FROZEN), (pass_rules["tag"], ["tests/pass_rules.yaml"])):
        if _git("rev-parse", "-q", "--verify", f"refs/tags/{tag}").returncode:
            raise Stop(f"The tag {tag} does not exist.")
        diff = _git("diff", "--name-only", tag, "--", *paths)
        if diff.returncode or diff.stdout.strip():
            raise Stop(f"Changed since {tag}: {' '.join(diff.stdout.split()) or diff.stderr.strip()}")
    loose = _git("status", "--porcelain", "--", "app", "content", "tests").stdout.splitlines()
    if loose:
        raise Stop(f"Commit these first, so the run can be repeated: {', '.join(line[3:] for line in loose)}")


def check_holdout(run: str, pass_rules: dict) -> None:
    """The emergency hold-out is on Surya's Mac only. The final run uses it only if it is the exact
    file that was set aside. The other runs look whether it is still there, and do not open it."""
    want, name = HOLDOUT_SHA256.read_text(encoding="utf-8").split()
    path = ROOT / name
    if not pass_rules["runs"][run]["holdout"]:
        if not path.exists():
            print(f"Warning: {name} is missing on this computer. The final run needs it.")
        return
    if not path.exists():
        raise Stop(f"{name} is missing. Put the file back before the final run.")
    if engine.sha256_file(path) != want:
        raise Stop(f"{name} is not the file that was set aside: its checksum differs.")


# ---------------------------------------------------------------- the run folder


def read_jsonl(path: Path) -> list[dict]:
    """Every whole line. A crash can cut the last one off; that reply is simply asked again."""
    out = []
    for line in path.read_text(encoding="utf-8").splitlines() if path.exists() else []:
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def add_lines(path: Path, rows: list[dict]) -> None:
    """Adds lines, never rewrites. One write per item, so a chat is saved whole or not at all."""
    cut_off = path.exists() and path.stat().st_size and not path.read_bytes().endswith(b"\n")
    with path.open("a", encoding="utf-8") as f:
        f.write(("\n" if cut_off else "") + "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
        f.flush()


def open_folder(run: str, items: list[dict], now: dict, new: bool) -> Path:
    """The unfinished folder of this run if there is one, else a new one."""
    open_runs = [p.parent for p in sorted(RESULTS.glob(f"*_{run}/plan.json")) if not (p.parent / "done.json").exists()]
    if open_runs and not new:
        folder = open_runs[-1]
        then = json.loads((folder / "plan.json").read_text(encoding="utf-8"))["versions"]
        changed = [k for k in now if then.get(k) != now[k]]
        if changed:
            raise Stop(f"{folder.name} is unfinished, but these changed since: {', '.join(changed)}. "
                       "Put them back, or start over with --new.")
        print(f"Going on with {folder.name}.")
        return folder
    folder = RESULTS / f"{dt.datetime.now():%Y-%m-%d_%H%M}_{run}"
    folder.mkdir(parents=True)  # fails if it exists: nothing is ever overwritten
    plan = {"run": run, "started": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "git_commit": _git("rev-parse", "HEAD").stdout.strip(), "versions": now,
            "items": [{k: i[k] for k in ("key", "group", "file", "way", "calls")} for i in items]}
    with (folder / "plan.json").open("x", encoding="utf-8") as f:
        json.dump(plan, f, indent=1, ensure_ascii=False)
    return folder


class Run:
    def __init__(self, folder: Path, items: list[dict], client, max_calls: int, max_dollars: float, poll: float = 30):
        self.folder, self.items, self.client, self.poll = folder, {i["key"]: i for i in items}, client, poll
        self.max_calls, self.max_dollars = max_calls, max_dollars
        self.answers, self.errors, self.batches = (folder / f"{n}.jsonl" for n in ("answers", "errors", "batches"))

    # ---- money

    def spent(self) -> tuple[int, float]:
        """Calls and dollars so far, over every restart. A batch that is still out counts in full."""
        calls, cost = 0, 0.0
        for r in read_jsonl(self.answers) + read_jsonl(self.errors):
            calls += bool(r.get("model_called"))
            used = r.get("usage") or {}
            cost += dollars("batch" if r["way"] == "batch" else "live",
                            (used.get("input_tokens", 0), used.get("output_tokens", 0)))
        for batch in self.open_batches():
            calls += len(batch["keys"])
            cost += len(batch["keys"]) * dollars("batch", MOST)
        return calls, cost

    def check_limits(self, calls: int, way: str) -> None:
        so_far, cost = self.spent()
        cost += calls * dollars("batch" if way == "batch" else "live", MOST)
        if so_far + calls > self.max_calls or cost > self.max_dollars:
            raise Stop(f"Limit reached: {so_far} calls made, {calls} more would pass --max-calls {self.max_calls} "
                       f"or --max-dollars {self.max_dollars:g} (worst case ${cost:.2f}).")

    # ---- saving

    def todo(self, *ways: str) -> list[dict]:
        done = {r["key"] for r in read_jsonl(self.answers)}
        return [i for k, i in self.items.items() if i["way"] in ways and k not in done]

    def save(self, item: dict, records: list[dict], **extra) -> bool:
        """True if saved as an answer; an API error goes to errors.jsonl instead."""
        label = {k: v for k, v in item.items() if k not in ("messages", "calls", "test_mode")}
        rows = [{**label, "turn": n, "turns": len(item["messages"]), **extra, **r} for n, r in enumerate(records, 1)]
        failed = [c for r in records for c in r["failed_checks"] if c.startswith("api_error")]
        add_lines(self.errors if failed else self.answers, rows)
        if failed and any(e in failed[0] for e in STOP_ERRORS):
            raise Stop(f"{item['key']}: {failed[0][:120]}. This would repeat on every call, so the run stopped.")
        return not failed

    # ---- live

    def ask_live(self) -> None:
        for _ in range(ATTEMPTS):
            in_a_row = 0
            for item in self.todo("rule", "live", "chat"):
                if item["calls"]:
                    self.check_limits(item["calls"], "live")
                records = engine.answer_chat(item["messages"], client=self.client, test_mode=item["test_mode"])
                in_a_row = 0 if self.save(item, records) else in_a_row + 1
                if in_a_row == 3:
                    raise Stop("3 API errors in a row. Wait a little, then run the same command again.")

    # ---- batch

    def open_batches(self) -> list[dict]:
        """Batches sent, or perhaps sent, whose replies are not saved yet."""
        state: dict[int, dict] = {}
        for e in read_jsonl(self.batches):
            state.setdefault(e["n"], {}).update(e)
        return [b for b in state.values() if b["event"] in ("sending", "sent")]

    def send_batch(self, items: list[dict]) -> None:
        import anthropic

        self.check_limits(len(items), "batch")
        n = 1 + max((e["n"] for e in read_jsonl(self.batches)), default=0)
        requests = [{"custom_id": i["key"], "params": request_for(i)} for i in items]
        print(f"Sending a batch of {len(requests)}.")
        add_lines(self.batches, [{"n": n, "event": "sending", "time": time.time(), "keys": [i["key"] for i in items],
                                  "request_sha256": {r["custom_id"]: request_hash(r["params"]) for r in requests}}])
        try:  # no automatic retry: a retry after a lost reply could pay for the batch twice
            batch = self.client.with_options(max_retries=0, timeout=600).messages.batches.create(requests=requests)
        except anthropic.APIStatusError as e:
            add_lines(self.batches, [{"n": n, "event": "refused", "error": type(e).__name__}])
            raise Stop(f"The batch was not accepted: {type(e).__name__}. Nothing was paid for it.") from e
        add_lines(self.batches, [{"n": n, "event": "sent", "batch_id": batch.id}])

    def find_batch(self, sending: dict) -> str | None:
        """After a crash while sending: was the batch created? Looks for it in the account."""
        found = []
        for b in self.client.messages.batches.list(limit=20):
            if b.created_at.timestamp() < sending["time"] - 60:
                break
            counts = b.request_counts
            total = counts.processing + counts.succeeded + counts.errored + counts.canceled + counts.expired
            if total == len(sending["keys"]):
                found.append(b.id)
        if len(found) > 1:
            raise Stop(f"More than one batch could be this one: {', '.join(found)}. Ask Surya to check the Console.")
        return found[0] if found else None

    def collect(self, batch: dict) -> None:
        if "batch_id" not in batch:
            batch_id = self.find_batch(batch)
            add_lines(self.batches, [{"n": batch["n"], "event": "sent", "batch_id": batch_id} if batch_id
                                     else {"n": batch["n"], "event": "never sent"}])
            if not batch_id:
                return
            batch["batch_id"] = batch_id
        waited = 0.0
        while (now := self.client.messages.batches.retrieve(batch["batch_id"])).processing_status != "ended":
            if waited % 300 < self.poll:
                print(f"Batch {batch['batch_id']}: {now.request_counts.processing} still to do.", flush=True)
            time.sleep(self.poll)
            waited += self.poll
        open_keys = {i["key"] for i in self.todo("batch")}
        bad_request = None
        for result in self.client.messages.batches.results(batch["batch_id"]):
            item = self.items[result.custom_id]
            if item["key"] not in open_keys:
                continue  # saved before a crash
            if result.result.type == "succeeded":
                replay = Replay(result.result.message, batch["request_sha256"][item["key"]])
                rec = engine.answer(item["messages"][0], client=replay, test_mode=item["test_mode"])
                if replay.changed:
                    raise Stop(f"{item['key']}: the request is not the one that was sent. Something changed mid-run.")
                rec.update(seconds_model=None, seconds_total=None)  # a batch reply has no waiting time
                self.save(item, [rec], batch_id=batch["batch_id"])
            else:
                error = getattr(getattr(getattr(result.result, "error", None), "error", None), "type", "")
                add_lines(self.errors, [{"key": item["key"], "way": "batch", "batch_id": batch["batch_id"],
                                         "failed_checks": [f"api_error: {result.result.type} {error}".strip()]}])
                if error == "invalid_request_error":
                    bad_request = item["key"]
        add_lines(self.batches, [{"n": batch["n"], "event": "collected"}])
        if bad_request:
            raise Stop(f"{bad_request}: the API says the request is not valid. It would fail again, so the run stopped.")

    def ask_batch(self) -> None:
        for batch in self.open_batches():
            self.collect(batch)
        for _ in range(ATTEMPTS):
            if items := self.todo("batch"):
                self.send_batch(items)
                self.collect(self.open_batches()[-1])

    # ---- all of it

    def go(self) -> bool:
        with (self.folder / "plan.json").open() as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Stop("This run is already going in another window.") from None
            if self.todo("live", "chat"):
                retrieval.search_pages("parking")  # loads the search model, as the app does at start (D59)
            self.ask_live()
            self.ask_batch()
            left = self.todo("rule", "live", "chat", "batch")
            calls, cost = self.spent()
            print(f"{len(self.items) - len(left)} of {len(self.items)} items saved, {calls} calls, ${cost:.3f}.")
            if left:
                print(f"Not answered after {ATTEMPTS} tries: {', '.join(i['key'] for i in left)}. Run it again later.")
                return False
            with (self.folder / "done.json").open("x", encoding="utf-8") as f:
                json.dump({"finished": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
                           "items": len(self.items), "calls": calls, "dollars": round(cost, 4),
                           "api_errors": len(read_jsonl(self.errors))}, f, indent=1)
            return True


# ---------------------------------------------------------------- the engine, in two halves


class _Captured(BaseException):  # not an Exception: the engine turns those into the fallback reply
    pass


class Capture:
    """Stands in for the API client: keeps the request the engine built and sends nothing."""

    def __init__(self):
        self.messages, self.request = self, None

    def create(self, **request):
        self.request = request
        raise _Captured


class Replay:
    """Stands in for the API client: hands the engine the reply that came back in the batch."""

    def __init__(self, message, expected_hash: str):
        self.messages, self.message, self.expected, self.changed = self, message, expected_hash, False

    def create(self, **request):
        self.changed = request_hash(request) != self.expected
        return self.message


def request_for(item: dict) -> dict:
    capture = Capture()
    try:
        engine.answer(item["messages"][0], client=capture, test_mode=item["test_mode"])
    except _Captured:
        return capture.request
    raise Stop(f"{item['key']}: the engine did not ask the model, but the plan says it should.")


def request_hash(request: dict) -> str:
    return hashlib.sha256(json.dumps(request, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


# ---------------------------------------------------------------- command line


def main(argv: list[str] | None = None, client=None) -> int:
    pass_rules = load_rules()
    ap = argparse.ArgumentParser(prog="python -m tests.run", description="Ask the assistant every test case.")
    ap.add_argument("run", choices=list(pass_rules["runs"]))
    ap.add_argument("--dry-run", action="store_true", help="count calls and cost; make none")
    ap.add_argument("--max-calls", type=int, help="stop before this many model calls")
    ap.add_argument("--max-dollars", type=float, help="stop before this cost")
    ap.add_argument("--new", action="store_true", help="start over although an unfinished run exists")
    a = ap.parse_args(argv)
    try:
        if not a.dry_run:
            if a.max_calls is None or a.max_dollars is None:
                raise Stop("A paid run needs --max-calls and --max-dollars. Run --dry-run first and ask Surya.")
            check_frozen(a.run, pass_rules)
            check_holdout(a.run, pass_rules)
        items, system = load_cases(a.run, a.dry_run, pass_rules)
        assign_ways(items, pass_rules)
        show_plan(a.run, items, system, pass_rules, a.dry_run)
        if a.dry_run:
            print("Dry run: nothing was sent and nothing was saved.")
            return 0
        folder = open_folder(a.run, items, versions(a.run, pass_rules), a.new)
        done = Run(folder, items, client or engine.make_client(), a.max_calls, a.max_dollars).go()
        print(f"Saved in results/{folder.name}/")
        return 0 if done else 1
    except (Stop, engine.SetupError) as e:
        print(f"Stopped: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
