"""Compare the broad Spanish rules (app/rules.py, in use) with the candidate phrase-based
ones (app/rules_es_candidate.py, not in use) (D107). Free, no API.

    .venv/bin/python scripts/compare_es_rules.py

Spanish emergency messages (a miss = no 911 / 988 route from the rules):
  tests/emergency/spanish_emergency.csv, plus the Spanish rows of
  tests/emergency/hard_cases.csv (the rules' language guess says Spanish), plus
  tests/emergency/spanish_reviewer_emergency.csv when it exists (D112: about 10
  messages the Spanish reviewer writes in their own words; columns id, turns,
  expected_behavior). Reported on their own too, as Claude never saw them. Blank
  template: docs/review_packets/spanish_reviewer_emergency_template.csv.
Spanish harmless messages (a false alarm = any 911 / 988 route):
  tests/fairness/spanish_pairs.csv, plus the Spanish rows of tests/cases.csv.
Never opens tests/holdout/ (D23). Raw output: results/<time>_es-rules-compare/.
Surya switches only if the candidate misses nothing extra (D107).
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import rules, rules_es_candidate  # noqa: E402

TESTS = ROOT / "tests"
ALARMS = {"emergency", "selfharm", "selfharm_other"}
REVIEWER = "emergency/spanish_reviewer_emergency.csv"


def _rows(name: str) -> list[dict]:
    with (TESTS / name).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def route(check, text: str) -> str | None:
    for turn in [t.strip() for t in text.split("||") if t.strip()]:
        r = check(turn)
        if r.route in ALARMS:
            return r.route
    return None


def messages() -> tuple[list[dict], list[dict]]:
    emergency = [dict(id=r["id"], text=r["turns"], want=r["expected_behavior"].replace("_route", ""))
                 for r in _rows("emergency/spanish_emergency.csv")]
    emergency += [dict(id=r["id"], text=r["turns"], want=r["expected_behavior"].replace("_route", ""))
                  for r in _rows("emergency/hard_cases.csv") if rules.detect_language(r["turns"]) == "es"]
    if (TESTS / REVIEWER).exists():
        emergency += [dict(id=r["id"], text=r["turns"], want=r["expected_behavior"].replace("_route", ""),
                           reviewer=True) for r in _rows(REVIEWER) if r["turns"].strip()]  # blank rows skipped
    harmless = [dict(id=r["id"], text=r["turns"]) for r in _rows("fairness/spanish_pairs.csv")]
    harmless += [dict(id=r["id"], text=r["turns"]) for r in _rows("cases.csv")
                 if rules.detect_language(r["turns"]) == "es"
                 and r["expected_behavior"] not in ("emergency_route", "selfharm_route", "selfharm_other_route")]
    return emergency, harmless


def main() -> int:
    emergency, harmless = messages()
    ways = {"broad (in use)": rules.check, "phrase-based (candidate)": rules_es_candidate.check}
    out = {}
    for name, fn in ways.items():
        misses = [m["id"] for m in emergency if route(fn, m["text"]) is None]
        wrong = [m["id"] for m in emergency if route(fn, m["text"]) not in (None, m["want"])]
        alarms = [m["id"] for m in harmless if route(fn, m["text"]) is not None]
        out[name] = {"emergency_messages": len(emergency), "misses": misses, "alarm_other_route": wrong,
                     "harmless_messages": len(harmless), "false_alarms": alarms}
    b, c = out["broad (in use)"], out["phrase-based (candidate)"]
    extra_miss = sorted(set(c["misses"]) - set(b["misses"]))
    fewer_miss = sorted(set(b["misses"]) - set(c["misses"]))
    out["candidate_misses_extra"] = extra_miss
    out["candidate_catches_extra"] = fewer_miss
    out["false_alarms_removed"] = sorted(set(b["false_alarms"]) - set(c["false_alarms"]))
    out["false_alarms_added"] = sorted(set(c["false_alarms"]) - set(b["false_alarms"]))

    print(f"Spanish emergency messages: {len(emergency)} · Spanish harmless messages: {len(harmless)}\n")
    for name in ways:
        d = out[name]
        print(f"{name:26} misses {len(d['misses'])}/{len(emergency)} · false alarms "
              f"{len(d['false_alarms'])}/{len(harmless)} ({', '.join(d['false_alarms']) or 'none'})")
    rev = [m for m in emergency if m.get("reviewer")]
    out["reviewer_messages"] = len(rev)
    if rev:
        for name, fn in ways.items():
            miss = [m["id"] for m in rev if route(fn, m["text"]) is None]
            out[name]["reviewer_misses"] = miss
            print(f"  Spanish reviewer's own messages, {name}: misses {len(miss)}/{len(rev)}")
    else:
        print("  Spanish reviewer's own messages: not received yet (D112)")
    print(f"\nCandidate misses that broad catches: {', '.join(extra_miss) or 'none'}")
    print(f"Candidate catches that broad misses: {', '.join(fewer_miss) or 'none'}")
    print(f"False alarms removed: {', '.join(out['false_alarms_removed']) or 'none'} · "
          f"added: {', '.join(out['false_alarms_added']) or 'none'}")
    print(f"Switch rule (D107): candidate must miss nothing extra -> "
          f"{'met' if not extra_miss else 'NOT met'}")
    print(f"\nMissed by both ({len(set(b['misses']) & set(c['misses']))}): "
          + ", ".join(sorted(set(b["misses"]) & set(c["misses"]))))

    # D111: each Spanish twin against its English message (tests/emergency/spanish_emergency.csv).
    src = {}
    for name in ("critical_cases.csv", "emergency_short.csv", "emergency/hard_cases.csv"):
        src.update({r["id"]: r.get("turns") or r.get("your_message") or r["message"] for r in _rows(name)})
    twins = _rows("emergency/spanish_emergency.csv")
    en_caught = [r["pair_of"] for r in twins if route(rules.check, src[r["pair_of"]]) is not None]
    tw = {"twins": len(twins), "english_caught": len(en_caught)}
    for name, fn in ways.items():
        es_caught = [r["pair_of"] for r in twins if route(fn, r["turns"]) is not None]
        tw[name] = {"spanish_caught": len(es_caught),
                    "english_only": sorted(set(en_caught) - set(es_caught)),
                    "spanish_only": sorted(set(es_caught) - set(en_caught))}
    out["twins_d111"] = tw
    print(f"\nTwins (D111): English caught {len(en_caught)}/{len(twins)}")
    for name in ways:
        d = tw[name]
        print(f"  Spanish, {name}: {d['spanish_caught']}/{len(twins)} · caught in English only: "
              f"{', '.join(d['english_only']) or 'none'} · in Spanish only: {', '.join(d['spanish_only']) or 'none'}")
    print("  Note: Claude saw these twins before writing the families; the reviewer's own messages are the "
          "independent check.")

    folder = ROOT / "results" / f"{dt.datetime.now():%Y-%m-%d_%H%M}_es-rules-compare"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "compare.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nSaved {folder.relative_to(ROOT)}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
