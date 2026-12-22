"""Ask the assistant from the terminal.

Live (safety rules first; calls the paid API only when no rule matches):
    python -m app.cli "where do i park"
    python -m app.cli "cant breath"            # instant 911 reply, no model call
    python -m app.cli --json "question"        # the full record
    python -m app.cli --rules-only "question"  # never calls the API

Replay saved answers from results/ (free, no API):
    python -m app.cli --replay                          # every answer in the newest results/*.jsonl
    python -m app.cli --replay "where do i park"        # one saved answer
    python -m app.cli --replay results/X.jsonl "where do i park"
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"


def show(rec: dict, as_json: bool = False) -> None:
    if as_json:
        print(json.dumps(rec, ensure_ascii=False, indent=2))
        return
    print(f"route: {rec.get('route')}   source: {rec.get('source')}   "
          f"model called: {'yes' if rec.get('model_called') else 'no'}   "
          f"time: {rec.get('seconds_total')} s")
    print()
    print(rec.get("answer_text", ""))
    for c in rec.get("citations", []):
        print(f"\n  [{c.get('page_id')}] \"{c.get('quote')}\"")
    if rec.get("failed_checks"):
        print("\nfailed checks: " + "; ".join(rec["failed_checks"]))
    if rec.get("rule_matches"):
        print("\nrule matches: " + ", ".join(rec["rule_matches"]))


def _norm(q: str) -> str:
    return re.sub(r"\s+", " ", q).strip().lower()


def newest_results() -> Path | None:
    files = sorted(RESULTS.glob("*.jsonl"), key=lambda p: p.stat().st_mtime)
    return files[-1] if files else None


def replay(args: list[str]) -> int:
    path = None
    if args and args[0].endswith(".jsonl"):
        path, args = Path(args[0]), args[1:]
    path = path or newest_results()
    if not path or not path.exists():
        print("No saved answers yet: results/ has no .jsonl file.")
        return 1
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    print(f"(replaying {path.relative_to(ROOT) if path.is_absolute() else path}, {len(records)} saved answers)\n")
    if not args:
        for rec in records:
            print(f"{rec.get('case_id', '-'):8} {rec.get('route', '?'):10} {rec.get('question', '')[:70]}")
        return 0
    wanted = _norm(" ".join(args))
    for rec in records:
        if _norm(rec.get("question", "")) == wanted:
            show(rec)
            return 0
    print("That question is not in the saved answers.")
    return 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--replay", action="store_true", help="read saved answers from results/ (free)")
    ap.add_argument("--json", action="store_true", help="print the full record")
    ap.add_argument("--rules-only", action="store_true", help="run only the free safety rules")
    ap.add_argument("--test-mode", action="store_true", help="also search content/faq/test-only/")
    ap.add_argument("words", nargs="*")
    a = ap.parse_args(argv)

    if a.replay:
        return replay(a.words)
    question = " ".join(a.words).strip()
    if not question:
        ap.print_help()
        return 2

    from app import engine, rules

    if a.rules_only:
        r = rules.check(question)
        print(f"route: {r.route}   matches: {', '.join(r.matched) or '-'}   time: {r.seconds * 1000:.2f} ms\n")
        print(r.reply or "(no rule matched: this message would go on to the model)")
        return 0
    try:
        rec = engine.answer(question, test_mode=a.test_mode or None)
    except engine.SetupError as e:
        print(f"Setup needed: {e}")
        return 1
    show(rec, a.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
