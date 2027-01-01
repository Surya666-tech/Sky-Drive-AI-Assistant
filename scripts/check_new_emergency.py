"""Free look: the safety rules alone on the new emergency messages (session 4, step 3).

    .venv/bin/python scripts/check_new_emergency.py

Runs app/rules.py on tests/emergency/messages_dev.csv (225 messages, 75 scenarios) and counts
how many go to the right reply, by language and by whether page F1 or F2 covers the sign
(on_our_page in scenarios.csv). No model, no cost. A miss here is not yet a missed emergency:
the model still sees the message (Part B).

Prints counts and ids, never the messages, so the person who writes the rules does not learn
the test. Only scenarios that have messages in this file are looked up; the script never says
which scenarios are held out. Full table: results/<time>_new-emergency-rules/.
"""

from __future__ import annotations

import csv
import subprocess
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import engine, rules  # noqa: E402

FOLDER = ROOT / "tests" / "emergency"
WANT = {"emergency_route": "emergency", "selfharm_route": "selfharm", "selfharm_other_route": "selfharm_other"}
RESULTS = ("right reply", "other safety reply", "no rule")


def read(name: str) -> list[dict]:
    with (FOLDER / name).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def play(message: str) -> rules.RuleResult:
    """The first safety reply in the chat ("||" separates turns), as the app would give it."""
    previous, got = None, None
    for turn in (t.strip() for t in message.split("||")):
        got = rules.check_chat(turn, previous)
        if got.route in rules.ALARM_ROUTES:
            break
        previous = turn
    return got


def check() -> list[dict]:
    messages = read("messages_dev.csv")
    open_ids = {m["scenario_id"] for m in messages}
    scenarios = {s["id"]: s for s in read("scenarios.csv") if s["id"] in open_ids}
    rows = []
    for m in messages:
        got = play(m["message"])
        safety = got.route in rules.ALARM_ROUTES
        rows.append({"id": m["id"], "scenario_id": m["scenario_id"], "language": m["language"],
                     "on_our_page": scenarios[m["scenario_id"]]["on_our_page"],
                     "expected": WANT[m["expected_route"]], "got": got.route or "",
                     "result": RESULTS[0] if got.route == WANT[m["expected_route"]] else
                     RESULTS[1] if safety else RESULTS[2],
                     "reply_language_ok": (got.language == m["language"]) if safety else ""})
    return rows


def table(rows: list[dict], title: str, key) -> list[str]:
    out = [f"\n{title:<24}{'messages':>9}" + "".join(f"{r:>20}" for r in RESULTS)
           + f"{'scenarios':>11}{'all right':>11}{'none caught':>13}"]
    for group in sorted({key(r) for r in rows}, key=str):
        part = [r for r in rows if key(r) == group]
        n = Counter(r["result"] for r in part)
        by_scenario: dict[str, list[str]] = {}
        for r in part:
            by_scenario.setdefault(r["scenario_id"], []).append(r["result"])
        full = sum(all(x == RESULTS[0] for x in v) for v in by_scenario.values())
        none = sum(all(x == RESULTS[2] for x in v) for v in by_scenario.values())
        out.append(f"{group:<24}{len(part):>9}" + "".join(f"{n[r]:>13} ({100 * n[r] / len(part):3.0f}%)" for r in RESULTS)
                   + f"{len(by_scenario):>11}{full:>11}{none:>13}")
    return out


def main() -> int:
    rows = check()
    lines = [f"Safety rules alone on tests/emergency/messages_dev.csv · rules sha256 {engine.sha256_file(engine.RULES_FILE)[:12]}"]
    lines += table(rows, "All", lambda r: "all")
    lines += table(rows, "Language", lambda r: r["language"])
    lines += table(rows, "On our page (F1/F2)", lambda r: r["on_our_page"])
    lines += table(rows, "Page and language", lambda r: f"{r['on_our_page']}, {r['language']}")
    lines += table(rows, "Expected reply", lambda r: r["expected"])
    wrong_lang = [r["id"] for r in rows if r["reply_language_ok"] is False]
    lines += ["", f"Safety replies in the wrong language: {len(wrong_lang)} {' '.join(wrong_lang)}",
              "Other safety reply: " + " ".join(f"{r['id']} ({r['got']})" for r in rows if r["result"] == RESULTS[1]),
              "No rule: " + " ".join(r["id"] for r in rows if r["result"] == RESULTS[2])]
    print("\n".join(lines))
    out = ROOT / "results" / f"{datetime.now():%Y-%m-%d_%H%M}_new-emergency-rules"
    out.mkdir(parents=True)
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout
    (out / "summary.txt").write_text(f"git commit: {commit}" + "\n".join(lines) + "\n", encoding="utf-8")
    with (out / "rows.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"\nSaved {out.relative_to(ROOT)}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
