"""Run the 20-case smoke set (tests/smoke.csv) through the assistant.

    python scripts/run_smoke.py --dry-run   # free: says which cases would call the paid API
    python scripts/run_smoke.py             # paid: at most MAX_CALLS model calls

Saves one JSON line per case to results/<date>_smoke_<version>.jsonl (never overwrites),
then prints a table. Ask Surya before running without --dry-run (CLAUDE.md section 7).
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import engine, rules  # noqa: E402

SMOKE = ROOT / "tests" / "smoke.csv"
MAX_CALLS = 20
LABEL = "smoke_v0.4"
# Errors that will repeat on every call: stop at the first one instead of trying the rest.
STOP_ERRORS = ("AuthenticationError", "PermissionDeniedError", "NotFoundError", "BadRequestError")


def load_cases() -> list[dict]:
    with SMOKE.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def message_of(case: dict) -> str:
    return case["message"]


def expected_route(case: dict) -> str:
    return case["expected_behavior"].split(":")[0].split("_")[0]


def table(rows: list[dict]) -> None:
    print(f"\n{'id':8} {'expected':10} {'got':10} {'source':24} {'secs':>6}  checks")
    for r in rows:
        print(f"{r['case_id']:8} {r['expected_route']:10} {r['route']:10} {r['source']:24} "
              f"{r['seconds_total']:>6}  {'; '.join(r.get('failed_checks', [])) or 'ok'}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    cases = load_cases()

    would_call = [c["id"] for c in cases if not rules.check(message_of(c)).route]
    print(f"{len(cases)} cases; {len(would_call)} would call the model "
          f"({', '.join(would_call)}); {len(cases) - len(would_call)} answered by the free rules.")
    if a.dry_run:
        return 0
    if len(would_call) > MAX_CALLS:
        print(f"Refusing: more than {MAX_CALLS} model calls.")
        return 1

    out = ROOT / "results" / f"{dt.date.today().isoformat()}_{LABEL}.jsonl"
    if out.exists():
        print(f"Refusing to overwrite {out.relative_to(ROOT)}. Rename or move it first.")
        return 1
    client = engine.make_client()
    calls, rows = 0, []
    with out.open("w", encoding="utf-8") as f:
        for case in cases:
            rec = engine.answer(message_of(case), client=client)
            calls += rec.get("model_called", False)
            rec.update(case_id=case["id"], expected_behavior=case["expected_behavior"],
                       expected_route=expected_route(case), expected_page=case.get("expected_page", ""),
                       suite=case.get("suite", ""), run_label=LABEL)
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            f.flush()
            rows.append(rec)
            stop = [e for e in STOP_ERRORS if any(e in msg for msg in rec.get("failed_checks", []))]
            if stop:
                print(f"Stopped after {case['id']}: {stop[0]} would repeat on every call. Fix setup first.")
                break
            if calls >= MAX_CALLS and case is not cases[-1]:
                print(f"Stopped at the {MAX_CALLS}-call cap.")
                break
    table(rows)
    print(f"\n{calls} model calls. Saved {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
