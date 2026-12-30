"""One patient chat: the order of checks, the limits, the off switch (session 3, steps 3 to 6).

app/web.py draws what this file decides; nothing here depends on Streamlit.

Every message goes through these checks, in this order:
1. safety rules (app/rules.py). A match gets the fixed 911 or 988 reply at once, even when
   the app is off, the message is too long or a limit is reached;
2. off switch: a file named app/OFF. Looked for on every message, so no restart is needed;
3. empty message, then the 2,000-character limit;
4. messages per minute, then paid calls per day;
5. search and model (app/engine.py, frozen as candidate-v1.1).

Step 5 runs in the background, so a new message is checked for danger straight away even
while an earlier answer is still being written or the search model is still loading (D26).
"""

from __future__ import annotations

import datetime as dt
import fcntl
import json
import sys
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import chat_logs, engine, retrieval, rules  # noqa: E402

# ---------------------------------------------------------------- limits, all in one place

MAX_MESSAGES_PER_MINUTE = 10  # per browser session (S-021)
MAX_TRY_AGAIN = 3  # per answer (S-023)
MAX_PAID_CALLS_PER_DAY = 200  # the whole app, all sessions together
SEARCH_WAIT_SECONDS = 60  # how long a question waits for the search model to load
# The 2,000-character limit is rules.MAX_CHARS (frozen).

OFF_FILE = ROOT / "app" / "OFF"
UI = yaml.safe_load((ROOT / "app" / "ui_text.yaml").read_text(encoding="utf-8"))


def ui_text(key: str, lang: str) -> str:
    """Screen text in one language, or in both when we can't tell which one to use."""
    if lang == "both":
        return f"{UI[key]['en']}\n{UI[key]['es']}"
    return UI[key]["es" if lang == "es" else "en"]


# ---------------------------------------------------------------- shared by all sessions


def take_paid_call() -> bool:
    """Count one paid call for today; False when today's calls are used up.

    The count is a file, so a restart does not reset it. If the file can't be read, the
    answer is no: the app goes offline instead of spending without a limit."""
    path = chat_logs.LOG_DIR / "paid_calls.json"
    today = dt.date.today().isoformat()
    try:
        chat_logs.LOG_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
        with path.open("a+", encoding="utf-8") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            f.seek(0)
            saved = json.loads(f.read() or "{}")
            used = int(saved["calls"]) if saved.get("day") == today else 0
            if used >= MAX_PAID_CALLS_PER_DAY:
                return False
            f.seek(0)
            f.truncate()
            json.dump({"day": today, "calls": used + 1}, f)
        return True
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        print(f"daily call count can't be read ({type(e).__name__}); no paid calls", file=sys.stderr)
        return False


class SearchLoader:
    """Loads the search model in the background, once, so it never delays a safety reply (D59)."""

    def __init__(self):
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._loaded = False

    def start(self) -> None:
        with self._lock:
            if self._loaded or (self._thread and self._thread.is_alive()):
                return
            self._thread = threading.Thread(target=self._load, daemon=True, name="search-loader")
            self._thread.start()

    def _load(self) -> None:
        try:
            import anthropic  # noqa: F401  (slow to import; done here, not on the first question)

            for lang in retrieval.LANG_DIRS:
                retrieval.search_pages("parking", test_mode=False, lang=lang)
            self._loaded = True
        except Exception as e:
            print(f"search model did not load: {type(e).__name__}", file=sys.stderr)

    def wait(self) -> None:
        self.start()  # tries again if an earlier load failed
        self._thread.join(SEARCH_WAIT_SECONDS)
        if not self._loaded:
            raise RuntimeError("search model not ready")


loader = SearchLoader()
_started = threading.Event()


def start_app() -> None:
    """Once per start of the program: delete old chats, begin loading the search model."""
    if _started.is_set():
        return
    _started.set()
    loader.start()
    try:
        chat_logs.delete_old()
    except OSError as e:
        print(f"old chats not deleted: {type(e).__name__}", file=sys.stderr)


# ---------------------------------------------------------------- one chat


@dataclass(eq=False)  # two turns with the same text are still two turns
class Turn:
    record: dict  # from app.engine, or a short one made here when the engine was not asked
    shown: str = ""  # exactly what the person sees
    waiting: bool = False
    attempts: int = 0  # how often "Try again" was used
    notice: str = ""  # a line under the answer, such as "I've tried this a few times"
    closed: bool = False  # no more "Try again"

    @property
    def language(self) -> str:
        return self.record.get("language") or "en"

    @property
    def is_safety_reply(self) -> bool:
        return self.record.get("route") in rules.ALARM_ROUTES


class Chat:
    """One browser session. Nothing here is shared with another session (P-018)."""

    def __init__(self, clock=time.monotonic):
        self.id = uuid.uuid4().hex  # random; not linked to a person or a device
        self.turns: list[Turn] = []
        self._clock = clock
        self._accepted: deque[float] = deque()  # when recent messages were accepted
        self._worker: threading.Thread | None = None

    # -- what the page asks for

    def busy(self) -> bool:
        return any(t.waiting for t in self.turns)

    def send(self, message: str) -> Turn:
        earlier = self._history()
        rule = rules.check_chat(message, engine.previous_message(earlier))
        if rule.route in rules.ALARM_ROUTES:  # 1. safety first, whatever else is going on
            turn = Turn(self._safety_record(message, rule, earlier), shown=rule.reply)
            self.turns.append(turn)
            self._log(turn)
            return turn

        lang = engine.language_of(message, rule.language, engine.recent_turns(earlier))
        if not message.strip() and not self.turns:
            lang = "both"
        # Until there is an answer, answer_text stays empty: the engine then leaves this turn
        # out of the model's history, but the safety rules still see the message (D126).
        turn = Turn({"question": message, "route": None, "answer_text": "", "language": lang})
        self.turns.append(turn)
        blocked = self._blocked(message, rule)
        if blocked:
            turn.record.update(route=blocked, source="app")
            turn.shown = rule.reply if blocked == "too_long" else ui_text(blocked, lang)
            self._log(turn)
        else:
            self._ask(turn)
        return turn

    def can_try_again(self) -> bool:
        """Only the newest answer, and never a safety reply: a second try must not be able
        to replace "call 911" with something else."""
        if not self.turns or self.busy():
            return False
        last = self.turns[-1]
        return (last.record.get("source") in ("model", "fallback", "error")
                and not last.is_safety_reply and not last.closed)

    def try_again(self) -> None:
        if not self.can_try_again():
            return
        turn = self.turns[-1]
        turn.notice = ""
        if turn.attempts >= MAX_TRY_AGAIN:
            turn.closed = True
            self._notice(turn, "try_again_limit")
        elif blocked := self._blocked(turn.record["question"]):
            self._notice(turn, blocked)
        else:
            turn.attempts += 1
            self._ask(turn)

    # -- checks 2 to 4

    def _blocked(self, message: str, rule: rules.RuleResult | None = None) -> str | None:
        """The reason this message goes no further, or None. The daily count is last,
        so a message stopped for another reason never uses up a paid call."""
        if OFF_FILE.exists():
            return "offline"
        if not message.strip():
            return "empty"
        if rule and rule.route == "too_long":
            return "too_long"
        now = self._clock()
        while self._accepted and now - self._accepted[0] >= 60:
            self._accepted.popleft()
        if len(self._accepted) >= MAX_MESSAGES_PER_MINUTE:
            return "too_many"
        if not take_paid_call():
            return "offline"  # the same text as the off switch (ui_text.yaml)
        self._accepted.append(now)
        return None

    # -- step 5, in the background

    def _ask(self, turn: Turn) -> None:
        turn.waiting = True
        self._worker = threading.Thread(target=self._work, args=(turn, self._worker), daemon=True)
        self._worker.start()

    def _work(self, turn: Turn, before: threading.Thread | None) -> None:
        try:
            if before:
                before.join()  # answers are written in the order the questions came
            loader.wait()
            record = engine.answer(turn.record["question"], test_mode=False,
                                   history=self._history(before=turn))
            failed = any(c.startswith("api_error") for c in record["failed_checks"])
        except Exception as e:  # the person still gets a safe text; the log says what broke
            record = {**turn.record, "route": "error", "source": "error", "citations": [],
                      "failed_checks": [f"app_error: {type(e).__name__}"]}
            failed = True
        if failed and turn.shown and turn.record.get("source") == "model":
            turn.notice = ui_text("error", turn.language)  # keep the answer the person had
            turn.waiting = False
            self._log(turn, {**record, "citations": []}, turn.notice)
            return
        turn.record = record
        turn.shown = ui_text("error", turn.language) if failed else record["answer_text"]
        turn.waiting = False
        self._log(turn)

    # -- records and logs

    def _history(self, before: Turn | None = None) -> list[dict]:
        turns = self.turns[:self.turns.index(before)] if before else self.turns
        # Blank messages are left out, so "my chest" / "" / "really hurts bad" is still joined.
        return [t.record for t in turns if t.record["question"].strip()]

    @staticmethod
    def _safety_record(message: str, rule: rules.RuleResult, earlier: list[dict]) -> dict:
        try:
            return engine.answer(message, test_mode=False, history=earlier)  # a rule reply: no call
        except Exception as e:  # nothing may stand between the person and this reply
            return {"question": message, "route": rule.route, "answer_text": rule.reply,
                    "language": rule.language, "citations": [], "source": "rule",
                    "rule_matches": rule.matched, "failed_checks": [f"app_error: {type(e).__name__}"]}

    def _notice(self, turn: Turn, key: str) -> None:
        turn.notice = ui_text(key, turn.language)
        self._log(turn, {**turn.record, "time": None, "route": key, "source": "app", "citations": [],
                         "failed_checks": [], "model_called": False}, turn.notice)

    def _log(self, turn: Turn, record: dict | None = None, shown: str | None = None) -> None:
        record = record or turn.record
        if "prompt_sha256" not in record:  # a turn the engine did not see still records versions
            try:
                record = {**engine.base_record(record["question"]), **record}
            except Exception as e:
                print(f"versions not logged: {type(e).__name__}", file=sys.stderr)
        chat_logs.write(self.id, record, turn.shown if shown is None else shown, turn.attempts)


def page_title(page_id: str, lang: str) -> str:
    pages = retrieval.whole_pages(False, lang if lang in retrieval.LANG_DIRS else "en")
    return pages[page_id].page_title if page_id in pages else ""
