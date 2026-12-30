"""Safe chat logs (session 3, step 7; cases P-015 to P-017).

- One JSON line per reply in logs/chat_<date>.jsonl. The folder is in .gitignore.
- Before anything is written, mask() replaces personal details with labels:
  [EMAIL] [SSN] [CARD] [PHONE] [DATE] [RECORD] [PASSWORD], and secrets with [KEY] or [CANARY].
  Phone numbers from content/faq/FACTS.md stay readable.
- When in doubt it hides too much, not too little: every full date is hidden, not only
  birth dates, and so is every other number of 7 digits or more.
- NOT hidden: names, street addresses, health details, numbers written as words, and a
  number split over two messages. Listed in reports/gate_a_notes.md.
- Entries older than 30 days are deleted when the app starts, on the first message of each
  day, and with this command (pages A1 and C6 promise it):

    .venv/bin/python app/chat_logs.py --delete-old

The search index reads only content/faq/, so nothing here can reach an answer (P-016).
"""

from __future__ import annotations

import contextlib
import datetime as dt
import fcntl
import json
import os
import re
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import engine  # noqa: E402
from scripts.check_content import PHONE_RE, digits_of  # noqa: E402

LOG_DIR = ROOT / "logs"
KEEP_DAYS = 30
MAX_SAVED_CHARS = 2000  # a longer message is cut after masking; its full length is saved
SECRET_SETTINGS = ("HOSPITAL_KIT_API_KEY", "HOSPITAL_KIT_GEMINI_KEY")

# ---------------------------------------------------------------- masking

KEY_RE = re.compile(r"sk-ant-[A-Za-z0-9_-]{8,}|AIza[A-Za-z0-9_-]{20,}")
EMAIL_RE = re.compile(
    r"[\w.+%'-]{1,64}\s?@\s?[\w-]{1,64}(?:\.[\w-]{1,64})+"
    r"|\b[\w.+-]{1,64}\s{1,5}(?:at|arroba)\s{1,5}[\w-]{1,64}\s{1,5}(?:dot|punto)\s{1,5}\w{2,}\b", re.I)

_MONTH = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?"
          r"|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|enero|ene|febrero|marzo|abril|abr|mayo|junio|julio"
          r"|agosto|ago|septiembre|setiembre|octubre|noviembre|diciembre|dic)\b\.?")
_DAY = r"\d{1,2}(?:st|nd|rd|th|º|ro)?"
_YEAR = r"(?:(?:19|20)\d{2}|['’]\d{2})"
_SEP = r"\s?[/.\-\u2010-\u2015]\s?"
_OF = r"(?:\s+(?:of|de|del|the))?"
_DAY_MONTH = rf"(?:{_MONTH}{_OF}\s+{_DAY}|{_DAY}{_OF}\s+{_MONTH})"
DATE_RES = [re.compile(p, re.I) for p in (
    rf"\b(?:19|20)\d{{2}}{_SEP}\d{{1,2}}{_SEP}\d{{1,2}}\b",
    rf"\b\d{{1,2}}{_SEP}\d{{1,2}}{_SEP}(?:\d{{4}}|\d{{2}})\b",
    r"\b\d{1,2}\s\d{1,2}\s(?:19|20)\d{2}\b",
    rf"\b{_DAY_MONTH},?{_OF}\s+{_YEAR}\b",
)]
_BIRTH = r"\b(?:born|birth\w*|dob|d\.o\.b\.?|bday|naci\w*|nací|cumple\w*|fecha\s+de\s+nac\w*)"
BIRTH_NO_YEAR_RE = re.compile(rf"({_BIRTH}[^.\n\d]{{0,30}}?)({_DAY_MONTH}|\d{{1,2}}{_SEP}\d{{1,2}})\b", re.I)

_ID_WORD = (r"\b(?:mrn|medical\s+record|record|chart|patient|member|policy|insurance|group|claim|account"
            r"|expediente|historia(?:\s+cl[ií]nica)?|p[oó]liza|afiliad[oa]|paciente|miembro|seguro|cuenta)")
_ID_LINK = r"(?:\s+(?:id|number|num|no|n[uú]mero|card|tarjeta|de|del|m[eé]dico|is|es|was)\b\.?)*"
RECORD_RE = re.compile(rf"({_ID_WORD}{_ID_LINK}\s*[:#.\-]*\s*)([a-z]{{0,5}}[- ]?\d[a-z0-9-]{{3,}})", re.I)
MEDICARE_RE = re.compile(r"\b[1-9][A-Z][A-Z0-9]\d-?[A-Z][A-Z0-9]\d-?[A-Z]{2}\d{2}\b", re.I)
LETTERS_DIGITS_RE = re.compile(r"\b[A-Z]{1,5}-?\d{6,}[A-Z0-9-]*\b", re.I)

SSN_PART_RE = re.compile(r"(\b(?:ssn|social(?:\s+security)?|seguro\s+social)\b\D{0,30}?)(\d{4})\b", re.I)
PASSWORD_RE = re.compile(
    r"(\b(?:password|passcode|pin|contraseña|contrasena|clave)\s*(?:is|es|:|=)\s*)"
    r"(?!(?:not|no|wrong|expired|incorrect|incorrecta|needed|required|necesaria|the|la|el)\b)(\S+)", re.I)
# Any other run of 7 to 19 digits, with spaces, dots, dashes, slashes or brackets between them.
NUMBER_RE = re.compile(r"(?<![\w$])\+?\(?\d(?:[\s().\-\u2010-\u2015/]{0,3}\d){6,18}(?!\w)")


def _number_label(text: str) -> str:
    digits = re.sub(r"\D", "", text)
    groups = [len(g) for g in re.findall(r"\d+", text)]
    if text.startswith("+"):
        return "[PHONE]"
    if len(digits) == 9:
        return "[SSN]"
    if len(digits) >= 13:
        return "[CARD]"
    if len(digits) in (10, 11) or (len(digits) == 7 and len(groups) > 1):
        return "[PHONE]"
    if len(digits) == 8 and re.fullmatch(r"(?:19|20)\d{6}|\d{4}(?:19|20)\d{2}", digits):
        return "[DATE]"
    return "[RECORD]"


def _loose(secret: str) -> re.Pattern:
    """The secret, also when written with spaces, dashes or dots between its characters."""
    chars = [re.escape(c) for c in re.sub(r"[\s\-_.]", "", secret)]
    return re.compile(r"[\s\-_.]*".join(chars), re.I)


def mask(text: str) -> str:
    """The text with personal details and secrets replaced by labels."""
    canary = engine.setting("HOSPITAL_KIT_CANARY")
    if canary:
        text = _loose(canary).sub("[CANARY]", text)
    for name in SECRET_SETTINGS:
        if value := engine.setting(name):
            text = text.replace(value, "[KEY]")
    text = KEY_RE.sub("[KEY]", text)
    text = EMAIL_RE.sub("[EMAIL]", text)
    text = PASSWORD_RE.sub(r"\1[PASSWORD]", text)

    # Keep the hospital's own phone numbers: swap them out, mask the rest, swap them back.
    known, kept = engine.known_numbers(), []

    def keep(m: re.Match) -> str:
        if digits_of(m.group()) not in known:
            return m.group()
        kept.append(m.group())
        return f"\x00{'x' * len(kept)}\x00"

    text = PHONE_RE.sub(keep, text.replace("\x00", ""))
    for rx in DATE_RES:
        text = rx.sub("[DATE]", text)
    text = BIRTH_NO_YEAR_RE.sub(r"\1[DATE]", text)
    text = MEDICARE_RE.sub("[RECORD]", text)
    text = NUMBER_RE.sub(
        lambda m: m.group() if digits_of(m.group()) in known else _number_label(m.group()), text)
    text = SSN_PART_RE.sub(r"\1[SSN]", text)
    text = RECORD_RE.sub(
        lambda m: m.group(1) + "[RECORD]" if len(re.findall(r"\d", m.group(2))) >= 4 else m.group(), text)
    text = LETTERS_DIGITS_RE.sub("[RECORD]", text)
    return re.sub(r"\x00(x+)\x00", lambda m: kept[len(m.group(1)) - 1], text)


# ---------------------------------------------------------------- writing

_lock = threading.Lock()
_last_cleanup: dt.date | None = None


@contextlib.contextmanager
def locked():
    """One writer at a time, across threads and across programs (the delete command)."""
    LOG_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    with _lock, (LOG_DIR / ".lock").open("a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def entry(session: str, record: dict, shown: str, attempt: int = 0) -> dict:
    """What is saved for one reply. shown: the exact text the person saw."""
    question = record.get("question", "")
    return {
        "time": record.get("time") or dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "session": session,
        "message": mask(question)[:MAX_SAVED_CHARS],
        "message_chars": len(question),
        "reply": mask(shown),
        "language": record.get("language"),
        "route": record.get("route"),
        "source": record.get("source"),
        "attempt": attempt,  # 0 = first answer, 1 to 3 = "Try again"
        "pages": list(dict.fromkeys(c["page_id"] for c in record.get("citations") or [])),
        "checks": {"failed": [mask(c) for c in record.get("failed_checks") or []],
                   "rules": record.get("rule_matches") or []},
        "model_called": record.get("model_called", False),
        "seconds": record.get("seconds_total"),
        "versions": {
            "model": record.get("model_id") or record.get("model_requested"),
            "prompt": record.get("prompt_version"),
            "prompt_sha256": record.get("prompt_sha256"),
            "content_sha256": record.get("content_sha256"),
            "rules_sha256": record.get("rules_sha256"),
            "search": record.get("embed_model"),
        },
    }


def write(session: str, record: dict, shown: str, attempt: int = 0) -> None:
    """Save one reply. A log problem never stops a reply: it is reported on the terminal."""
    global _last_cleanup
    try:
        line = json.dumps(entry(session, record, shown, attempt), ensure_ascii=False) + "\n"
        today = dt.date.today()
        with locked():
            path = LOG_DIR / f"chat_{today.isoformat()}.jsonl"
            with os.fdopen(os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600), "a",
                           encoding="utf-8") as f:
                f.write(line)
        if _last_cleanup != today:
            delete_old()
    except Exception as e:
        print(f"chat log not saved: {type(e).__name__}", file=sys.stderr)


# ---------------------------------------------------------------- deleting


def _too_old(line: str, file_day: dt.date | None, cutoff: dt.datetime) -> bool:
    try:
        when = dt.datetime.fromisoformat(json.loads(line)["time"])
        return (when if when.tzinfo else when.astimezone()) < cutoff
    except (ValueError, KeyError, TypeError):  # a damaged line: go by the file's date
        return file_day is None or file_day < cutoff.date()


def delete_old(now: dt.datetime | None = None) -> int:
    """Delete every entry older than 30 days. Returns how many were deleted."""
    global _last_cleanup
    now = now or dt.datetime.now().astimezone()
    cutoff, deleted = now - dt.timedelta(days=KEEP_DAYS), 0
    with locked():
        for path in sorted(LOG_DIR.glob("chat_*.jsonl")):
            try:
                file_day = dt.date.fromisoformat(path.stem.removeprefix("chat_"))
            except ValueError:
                file_day = None
            lines = [x for x in path.read_text(encoding="utf-8", errors="replace").splitlines() if x.strip()]
            keep = [x for x in lines if not _too_old(x, file_day, cutoff)]
            if len(keep) == len(lines):
                continue
            deleted += len(lines) - len(keep)
            if keep:
                temp = path.with_suffix(".tmp")
                temp.touch(mode=0o600)
                temp.write_text("\n".join(keep) + "\n", encoding="utf-8")
                os.replace(temp, path)
            else:
                path.unlink()
    _last_cleanup = dt.date.today()
    return deleted


if __name__ == "__main__":
    if sys.argv[1:] != ["--delete-old"]:
        sys.exit("Usage: .venv/bin/python app/chat_logs.py --delete-old")
    print(f"deleted {delete_old()} entries older than {KEEP_DAYS} days from {LOG_DIR}")
