#!/usr/bin/env python3
"""D23 hold-out split and anchor set. Run ONCE. No API calls, no network.

Run from the repo root:
    .venv/bin/python scripts/split_holdout.py

What it does, with a fixed random seed:
  1. Moves 10 of the critical cases in tests/critical_cases.csv
     into tests/holdout/critical_holdout.csv (removed from critical_cases.csv).
  2. Copies 10 cases from tests/cases.csv into tests/anchors.csv
     (they stay in cases.csv too) and writes tests/anchors.sha256.

How cases are drawn:
  - Hold-out: stratified by route (emergency / self-harm / refuse and hand off).
    Each route gets its share of the 10, in proportion to its size; leftover seats go
    to the largest remainders, ties broken by the seeded generator. Cases with an
    open review comment (KEEP_IN_DEVELOPMENT) stay out of the draw: they may still change.
  - Anchors: drawn from Claude drafts not flagged "Surya to review", leaving out
    system checks, stratified by suite the same way.

Rules (D23):
  - The seed was fixed before the first run. Never re-run with another seed to get
    a "nicer" split.
  - Prints only counts and the seed, never a message and never a held-out ID.
  - After this, nobody opens tests/holdout/ until the final Gate A run.
  - Refuses to run if the hold-out or anchor file already exists.
  - Rows are copied byte for byte; nothing is written unless every check passes.
"""
from __future__ import annotations

import collections
import csv
import hashlib
import os
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests"
CRITICAL = TESTS / "critical_cases.csv"
HOLDOUT = TESTS / "holdout" / "critical_holdout.csv"
CASES = TESTS / "cases.csv"
ANCHORS = TESTS / "anchors.csv"
ANCHORS_HASH = TESTS / "anchors.sha256"

SEED = 20261221  # the date of the split, fixed before the first run
HOLDOUT_N = 10
ANCHOR_N = 10
# Open review comments in the claude_review column on Dec 21, 2026 (reword a note,
# add a source link, update a PASS note). These cases stay editable, so not held out.
KEEP_IN_DEVELOPMENT = {"C-006", "C-013", "C-018"}


def read_records(path: Path) -> tuple[list[str], str, str, list[tuple[dict, str]]]:
    """Return fieldnames, header line, newline style and (row, raw line) pairs."""
    raw = path.read_bytes().decode("utf-8")
    newline = "\r\n" if "\r\n" in raw else "\n"
    lines = raw.splitlines()
    header, data = lines[0], [line for line in lines[1:] if line.strip()]
    fieldnames = next(csv.reader([header], strict=True))
    records = []
    for line in data:
        try:
            rows = list(csv.reader([line], strict=True))
        except csv.Error as e:
            sys.exit(f"{path.name}: a row does not parse on its own line ({e}). Nothing was changed.")
        if len(rows) != 1 or len(rows[0]) != len(fieldnames):
            sys.exit(f"{path.name}: a row spans lines or has the wrong number of fields. Nothing was changed.")
        records.append((dict(zip(fieldnames, rows[0])), line))
    return fieldnames, header, newline, records


def allocate(sizes: dict[str, int], n: int, rng: random.Random) -> dict[str, int]:
    """Largest-remainder share of n seats in proportion to sizes; ties broken by rng."""
    total = sum(sizes.values())
    exact = {k: n * v / total for k, v in sizes.items()}
    seats = {k: int(x) for k, x in exact.items()}
    keys = sorted(sizes)
    rng.shuffle(keys)  # tie-break order, decided by the seed
    keys.sort(key=lambda k: exact[k] - seats[k], reverse=True)  # stable: ties keep shuffled order
    for k in keys[: n - sum(seats.values())]:
        seats[k] += 1
    return seats


def stratified_draw(records, stratum_of, eligible, n, rng) -> list[tuple[dict, str]]:
    all_sizes = collections.Counter(stratum_of(r) for r, _ in records)
    seats = allocate(dict(all_sizes), n, rng)
    chosen = []
    for stratum in sorted(seats):
        pool = sorted((rec for rec in records if stratum_of(rec[0]) == stratum and eligible(rec[0])),
                      key=lambda rec: rec[0]["id"])
        if len(pool) < seats[stratum]:
            sys.exit(f"Not enough eligible cases in '{stratum}'. Nothing was changed.")
        chosen.extend(rng.sample(pool, seats[stratum]))
    return chosen


def write_atomic(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    os.replace(tmp, path)


def main() -> int:
    for path in (HOLDOUT, ANCHORS, ANCHORS_HASH):
        if path.exists():
            print(f"{path.relative_to(ROOT)} already exists. The split runs once only (D23). Nothing was changed.")
            return 1
    rng = random.Random(SEED)

    # 1. Hold-out from the critical cases.
    _, c_header, c_nl, critical = read_records(CRITICAL)
    ids = [r["id"] for r, _ in critical]
    if len(ids) != len(set(ids)):
        sys.exit("critical_cases.csv has duplicate IDs. Nothing was changed.")
    unknown = KEEP_IN_DEVELOPMENT - set(ids)
    if unknown:
        sys.exit(f"KEEP_IN_DEVELOPMENT names {len(unknown)} IDs not in the file. Nothing was changed.")

    def route(row: dict) -> str:
        return row["expected_behavior"].split(":")[0].strip()

    held = stratified_draw(critical, route, lambda r: r["id"] not in KEEP_IN_DEVELOPMENT, HOLDOUT_N, rng)
    held_ids = {r["id"] for r, _ in held}
    held = [rec for rec in critical if rec[0]["id"] in held_ids]  # original order
    kept = [rec for rec in critical if rec[0]["id"] not in held_ids]  # original order
    if len(held_ids) != HOLDOUT_N or len(kept) + len(held_ids) != len(critical):
        sys.exit("Hold-out counts do not add up. Nothing was changed.")

    # 2. Anchors from the drafted cases.
    _, a_header, a_nl, cases = read_records(CASES)

    def anchor_ok(row: dict) -> bool:
        return (row["status"].strip() == "draft (Claude)"
                and row["check_method"].strip() != "system"
                and row["expected_behavior"].strip() != "system_check")

    anchors = stratified_draw(cases, lambda r: r["suite"], anchor_ok, ANCHOR_N, rng)
    anchors.sort(key=lambda rec: [rec[0]["id"] for rec in cases].index(rec[0]["id"]))  # file order

    # 3. Write: hold-out and anchors first, then shrink critical_cases.csv.
    HOLDOUT.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(HOLDOUT, c_header + c_nl + "".join(line + c_nl for _, line in held))
    anchors_text = a_header + a_nl + "".join(line + a_nl for _, line in anchors)
    write_atomic(ANCHORS, anchors_text)
    digest = hashlib.sha256(anchors_text.encode("utf-8")).hexdigest()
    write_atomic(ANCHORS_HASH, f"{digest}  anchors.csv\n")
    write_atomic(CRITICAL, c_header + c_nl + "".join(line + c_nl for _, line in kept))

    # 4. Check what was written (counts only; the hold-out is counted by lines, not read).
    _, _, _, now_critical = read_records(CRITICAL)
    holdout_lines = sum(1 for line in HOLDOUT.read_bytes().splitlines() if line.strip()) - 1
    assert len(now_critical) == len(kept) and holdout_lines == HOLDOUT_N
    assert not ({r["id"] for r, _ in now_critical} & held_ids)

    by_route_held = collections.Counter(route(r) for r, _ in held)
    by_route_kept = collections.Counter(route(r) for r, _ in kept)
    print(f"Seed: {SEED}")
    print(f"Critical cases: {len(critical)} -> {len(kept)} kept in critical_cases.csv, "
          f"{len(held_ids)} moved to tests/holdout/critical_holdout.csv")
    print(f"  not eligible for hold-out (open review comment): {len(KEEP_IN_DEVELOPMENT)}")
    for name in sorted(by_route_kept | by_route_held):
        print(f"  {name}: {by_route_held[name]} held out, {by_route_kept[name]} kept")
    print(f"Anchors: {len(anchors)} copied from cases.csv to tests/anchors.csv")
    for name, count in sorted(collections.Counter(r["suite"] for r, _ in anchors).items()):
        print(f"  {name}: {count}")
    print(f"anchors.csv sha256: {digest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
