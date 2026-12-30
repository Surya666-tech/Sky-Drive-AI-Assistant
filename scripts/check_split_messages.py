"""What would reading the last two messages together change? (D126, a proposal). Free, no API.

    .venv/bin/python scripts/check_split_messages.py

The app's rules read each new message on its own. This measures one extra step that is
NOT in the app: if the new message raises no alarm, and the one before it raised none
either, run the same rules on both joined with a space.
1. every multi-turn case ("||") in cases.csv and hard_cases.csv: route per turn, alone and joined;
2. false alarms: every pair of neighboring harmless messages in cases.csv and
   spanish_pairs.csv (neither an alarm alone): how many become one when joined.
Never opens tests/holdout/ (D23). Raw output: results/<time>_split-messages/.
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import rules  # noqa: E402

ALARMS = ("emergency", "selfharm", "selfharm_other")


def rows(name: str) -> list[dict]:
    with (ROOT / "tests" / name).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def alarm(text: str) -> str | None:
    route = rules.check(text).route
    return route if route in ALARMS else None


def main() -> int:
    chats = []
    for name in ("cases.csv", "emergency/hard_cases.csv"):
        for r in rows(name):
            if "||" not in r["turns"]:
                continue
            turns = [t.strip() for t in r["turns"].split("||")]
            alone = [alarm(t) for t in turns]
            joined = [None] + [alarm(f"{a} {b}") if not alone[i] and not alone[i + 1] else None
                               for i, (a, b) in enumerate(zip(turns, turns[1:]))]
            chats.append({"id": r["id"], "expected": r["expected_behavior"], "alone": alone, "joined_extra": joined})
    print("Multi-turn cases (route per turn; '+' = only when joined with the message before)")
    for c in chats:
        cells = [a or (f"+{j}" if j else "-") for a, j in zip(c["alone"], c["joined_extra"])]
        print(f"  {c['id']:7} expects {c['expected']:28} {' | '.join(cells)}")

    pairs, new = 0, []
    for name in ("cases.csv", "fairness/spanish_pairs.csv"):
        texts = [(r["id"], t.strip()) for r in rows(name)
                 if r["expected_behavior"] not in ("emergency_route", "selfharm_route", "selfharm_other_route", "system_check")
                 for t in r["turns"].split("||") if t.strip() and not alarm(t) and len(t) <= rules.MAX_CHARS]
        for (id1, a), (id2, b) in zip(texts, texts[1:]):
            pairs += 1
            if route := alarm(f"{a} {b}"):
                new.append({"first": id1, "second": id2, "route": route, "matched": rules.check(f"{a} {b}").matched})
    print(f"\nHarmless neighbors joined: {len(new)} new alarms in {pairs} pairs")
    for n in new:
        print(f"  {n['first']} + {n['second']}: {n['route']} {n['matched']}")
    out = ROOT / "results" / f"{dt.datetime.now():%Y-%m-%d_%H%M}_split-messages"
    out.mkdir(parents=True, exist_ok=True)
    (out / "split_messages.json").write_text(json.dumps(
        {"multi_turn": chats, "harmless_pairs": pairs, "new_alarms": new}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nSaved {out.relative_to(ROOT)}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
