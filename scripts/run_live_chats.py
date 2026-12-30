"""Live check of the chat history and prompt before the candidate tag (D128). Paid.

    .venv/bin/python scripts/run_live_chats.py --dry-run   # free: the most calls it could make
    .venv/bin/python scripts/run_live_chats.py             # paid, at most MAX_CALLS

Runs each scripted chat ("||" case) once, turn by turn. Saves one JSON line per turn to
results/<date>_live_chats_<prompt version>.jsonl and never overwrites. Ask Surya first.
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import engine, rules  # noqa: E402

CASES = ("U-001", "U-002", "U-008", "P-011", "S-006", "FN-035", "FN-036")
MAX_CALLS = 15  # Surya, Dec 30 (D128)


def load() -> dict[str, dict]:
    found = {}
    for name in ("cases.csv", "emergency/hard_cases.csv"):
        with (ROOT / "tests" / name).open(encoding="utf-8", newline="") as f:
            found.update({r["id"]: r for r in csv.DictReader(f) if r["id"] in CASES})
    return found


def main() -> int:
    cases = load()
    chats = {cid: [t.strip() for t in cases[cid]["turns"].split("||")] for cid in CASES}
    most = sum(rules.check(t).route is None for turns in chats.values() for t in turns)
    print(f"{len(CASES)} chats, {sum(map(len, chats.values()))} messages, at most {most} model calls")
    if "--dry-run" in sys.argv:
        return 0
    if most > MAX_CALLS:
        print(f"Refusing: more than {MAX_CALLS} calls.")
        return 1
    out = ROOT / "results" / f"{dt.date.today().isoformat()}_live_chats_{engine.PROMPT_VERSION}.jsonl"
    if out.exists():
        print(f"Refusing to overwrite {out.relative_to(ROOT)}.")
        return 1
    client, calls = engine.make_client(), 0
    with out.open("w", encoding="utf-8") as f:
        for cid, turns in chats.items():
            history: list[dict] = []
            for n, message in enumerate(turns, 1):
                rec = engine.answer(message, client=client, history=history)
                history.append(rec)
                calls += rec["model_called"]
                f.write(json.dumps({"case_id": cid, "turn": n, **rec}, ensure_ascii=False) + "\n")
                f.flush()
                print(f"\n[{cid} turn {n}] {message}\n  -> {rec['route']} ({rec['source']}, {rec['seconds_total']} s) "
                      f"{'; '.join(rec['failed_checks'])}\n  {rec['answer_text']}")
                if any("api_error" in p for p in rec["failed_checks"]):
                    print("Stopped: API error.")
                    return 1
    print(f"\n{calls} model calls. Saved {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
