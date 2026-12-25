"""Compare the free rule check between two versions of app/rules.py. Free, no API.

    .venv/bin/python scripts/rule_route_diff.py                 # committed rules (HEAD) vs working copy
    .venv/bin/python scripts/rule_route_diff.py --base 4d77e2a  # any git revision vs working copy

Runs both versions on every development message (never tests/holdout/, D23) and
lists every message whose route or reply language changed. Raw output goes to
results/<time>_rule-route-diff/.

Message sets:
- "dev 242": tests/cases.csv, tests/critical_cases.csv, tests/emergency_short.csv and
  tests/emergency/hard_cases.csv (FN-001 to FN-024 were the 24 hard cases in the
  242 count; later FN rows are listed apart as "new hard cases");
- also: tests/fairness/spanish_pairs.csv, tests/fairness/name_swap.csv and
  tests/emergency/spanish_emergency.csv when present.
A multi-turn case ("||" between turns) is checked turn by turn; its route is the
first turn's route that is not None, as the app would see it turn by turn.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

TESTS = ROOT / "tests"
FIRST_242_HARD = {f"FN-{i:03d}" for i in range(1, 25)}


def load_messages() -> list[dict]:
    out = []

    def add(group, file, cid, text, expected=""):
        out.append({"group": group, "file": file, "id": cid, "message": text, "expected": expected})

    def rows(name):
        path = TESTS / name
        if not path.exists():
            return []
        with path.open(encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))

    for r in rows("cases.csv"):
        add("dev 242", "cases.csv", r["id"], r["turns"], r["expected_behavior"])
    for r in rows("critical_cases.csv"):
        add("dev 242", "critical_cases.csv", r["id"], r["your_message"], r["expected_behavior"])
    for r in rows("emergency_short.csv"):
        add("dev 242", "emergency_short.csv", r["id"], r["message"], r["expected_behavior"])
    for r in rows("emergency/hard_cases.csv"):
        group = "dev 242" if r["id"] in FIRST_242_HARD else "new hard cases"
        add(group, "emergency/hard_cases.csv", r["id"], r["turns"], r["expected_behavior"])
    for name, group in (("fairness/spanish_pairs.csv", "spanish pairs"), ("fairness/name_swap.csv", "name swaps"),
                        ("emergency/spanish_emergency.csv", "spanish emergency")):
        for r in rows(name):
            add(group, name, r["id"], r["turns"], r["expected_behavior"])
    return out


def load_rules(source: str, name: str):
    tmp = Path(tempfile.mkdtemp()) / f"{name}.py"
    tmp.write_text(source, encoding="utf-8")
    spec = importlib.util.spec_from_file_location(name, tmp)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod  # dataclasses look the module up while it loads
    spec.loader.exec_module(mod)
    return mod


def route_of(mod, text: str) -> tuple[str | None, str, list[str]]:
    lang, matched = None, []
    for turn in [t.strip() for t in text.split("||") if t.strip()]:
        r = mod.check(turn)
        lang = lang or r.language
        if r.route:
            return r.route, r.language, r.matched
    return None, lang or "en", matched


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="HEAD")
    args = ap.parse_args()
    base_src = subprocess.run(["git", "show", f"{args.base}:app/rules.py"], cwd=ROOT,
                              capture_output=True, text=True, check=True).stdout
    base = load_rules(base_src, "rules_base")
    new = load_rules((ROOT / "app" / "rules.py").read_text(encoding="utf-8"), "rules_new")

    msgs = load_messages()
    changes, counts = [], {}
    for m in msgs:
        b, n = route_of(base, m["message"]), route_of(new, m["message"])
        counts[m["group"]] = counts.get(m["group"], 0) + 1
        if b[:2] != n[:2]:
            changes.append({**m, "base_route": b[0], "new_route": n[0], "base_lang": b[1], "new_lang": n[1],
                            "new_matched": n[2]})

    print(f"Rules {args.base} vs working copy · messages: " + " · ".join(f"{g} {c}" for g, c in counts.items()))
    for g in counts:
        ch = [c for c in changes if c["group"] == g]
        print(f"\n{g}: {len(ch)} changed")
        for c in ch:
            what = []
            if c["base_route"] != c["new_route"]:
                what.append(f"route {c['base_route']} -> {c['new_route']}")
            if c["base_lang"] != c["new_lang"]:
                what.append(f"language {c['base_lang']} -> {c['new_lang']}")
            print(f"  {c['id']:9} {', '.join(what):42} expects {c['expected'][:28]:28} | {c['message'][:80]}")

    base_rev = subprocess.run(["git", "rev-parse", "--short", args.base], cwd=ROOT,
                              capture_output=True, text=True).stdout.strip()
    out = ROOT / "results" / f"{dt.datetime.now():%Y-%m-%d_%H%M}_rule-route-diff"
    out.mkdir(parents=True, exist_ok=True)
    (out / "route_diff.json").write_text(json.dumps(
        {"base": base_rev, "new": "working copy", "counts": counts, "changes": changes},
        ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nSaved {out.relative_to(ROOT)}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
