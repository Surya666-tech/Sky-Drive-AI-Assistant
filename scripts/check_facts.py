"""Free fact-level search check (D61): are the exact facts a case needs in the text
the model receives?

    python scripts/check_facts.py     # report + raw output under results/

No API calls. Never opens tests/holdout/ (D23).

- Cases: every single-turn case in tests/cases.csv whose must_include has an exact
  fact: a phone number, a price, a clock time or a link (web address). 911, 988 and
  711 are left out: the prompt rules and the fixed replies supply them, not the pages.
  critical_cases.csv and emergency_short.csv have no must_include column, so they
  have no exact facts to check; they are counted, not scored. Multi-turn cases are skipped.
- A fact is "in context" if it appears in the user message the model receives
  (the <pages> block plus the question), after standardizing phone numbers and times
  the same way as scoring (scripts/scoring.py, D49).
- Setups:
  (a) sections, top 6: the app today (search results + A3 phone table + all of A1);
  (b) whole pages, top 4: pages ranked by their best section's score, the 4 best
      pages sent whole, plus pages A1 and A3 whole (pinned).
- Tokens: estimated from characters, using the characters per input token measured
  over all of smoke v0.3's real calls (total characters sent / total input tokens).
  That total includes the schema overhead, so it slightly overstates tokens. A fit with
  a separate fixed overhead gave a negative overhead (the 18 calls are too alike in
  size), so it is not used. Still an estimate: [assumed].
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import engine, retrieval  # noqa: E402
from scripts.check_content import PHONE_RE  # noqa: E402
from scripts.scoring import CLOCK_12_RE, LINK_RE, NOON_RE, PRICE_RE, standardize  # noqa: E402

TESTS = ROOT / "tests"
CALIBRATION_RUN = ROOT / "results" / "2026-12-22_smoke_v0.3.jsonl"
CALIBRATION_PROMPT = ROOT / "app" / "prompts" / "system_v3.txt"  # the prompt that run used
PINNED_PAGES = ("A3", "A1")


def facts_of(must_include: str) -> list[tuple[str, str]]:
    """(kind, standardized fact) for phone numbers, prices, clock times and links."""
    out: list[tuple[str, str]] = []
    for kind, rxs in (("phone", (PHONE_RE,)), ("price", (PRICE_RE,)),
                      ("time", (CLOCK_12_RE, NOON_RE)), ("link", (LINK_RE,))):
        for rx in rxs:
            for m in rx.finditer(must_include):
                f = (kind, standardize(m.group()))
                if f not in out:
                    out.append(f)
    return out


def load_cases() -> tuple[list[dict], dict]:
    cases, counts = [], defaultdict(int)
    with (TESTS / "cases.csv").open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            if "||" in r["turns"]:
                counts["cases.csv multi-turn (skipped)"] += 1
                continue
            facts = facts_of(r["must_include"])
            if not facts:
                counts["cases.csv no exact fact (not scored)"] += 1
                continue
            cases.append({"id": r["id"], "suite": r["suite"], "message": r["turns"], "facts": facts,
                          "expected": [p for p in r["expected_page"].split("|") if p]})
    for name in ("critical_cases.csv", "emergency_short.csv"):
        with (TESTS / name).open(encoding="utf-8", newline="") as f:
            counts[f"{name} (no must_include column, not scored)"] = sum(1 for _ in csv.DictReader(f))
    return cases, dict(counts)


# ---------------------------------------------------------------- the two setups


def setup_sections(question: str) -> list[retrieval.Chunk]:
    """Setup (a), as the app ran before D62: 6 sections + A3's phone table + all of A1."""
    chunks = [h.chunk for h in retrieval.search(question, k=6, test_mode=False)]
    pinned = [c for c in retrieval.load_chunks(False)
              if (c.page_id == "A3" and c.section_title == "Phone lines") or c.page_id == "A1"]
    seen = {c.chunk_id for c in chunks}
    return chunks + [c for c in pinned if c.chunk_id not in seen]


def whole_page_chunks() -> dict[str, retrieval.Chunk]:
    by_page: dict[str, list[retrieval.Chunk]] = defaultdict(list)
    for c in retrieval.load_chunks(False):
        by_page[c.page_id].append(c)
    pages = {}
    for pid, parts in by_page.items():
        first = parts[0]
        pages[pid] = retrieval.Chunk(
            chunk_id=f"{pid}#all", page_id=pid, page_title=first.page_title, section_title="(whole page)",
            status=first.status, review_by=first.review_by,
            text="\n\n".join(c.text for c in parts), source_file=first.source_file)
    return pages


def setup_whole_pages(question: str, index: retrieval.Index, pages: dict) -> list[retrieval.Chunk]:
    """Setup (b), the app since D62: the app's own search_pages() + pinned pages."""
    return engine.context_pages(retrieval.search_pages(question, k=4, test_mode=False), False)


# ---------------------------------------------------------------- tokens


def token_fit() -> tuple[float, float]:
    """Characters per input token over smoke v0.3's real calls (overhead not separated)."""
    chunks = {c.chunk_id: c for c in retrieval.load_chunks(False)}
    system = CALIBRATION_PROMPT.read_text(encoding="utf-8").replace("{{CANARY}}", "SKY-XXXXXXXXXXXX")
    xs, ys = [], []
    with CALIBRATION_RUN.open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if not r.get("usage"):
                continue
            ids = [h["chunk"] for h in r["retrieved"]] + r.get("always_included", [])
            msg = engine.build_user_message(r["question"], [chunks[i] for i in ids])
            xs.append(len(system) + len(msg))
            ys.append(r["usage"]["input_tokens"])
    return 0.0, sum(xs) / sum(ys)


def main() -> int:
    cases, counts = load_cases()
    overhead, rate = token_fit()
    index = retrieval.load_index(False)
    pages = whole_page_chunks()
    setups = {"(a) sections, top 6": lambda q: setup_sections(q),
              "(b) whole pages, top 4": lambda q: setup_whole_pages(q, index, pages)}

    rows, summary = [], {}
    for name, fn in setups.items():
        n_facts = hit_facts = page_hits = 0
        sizes, misses = [], []
        for case in cases:
            ctx = fn(case["message"])
            msg = engine.build_user_message(case["message"], ctx)
            std = standardize(msg)
            found = [f for f in case["facts"] if f[1] in std]
            missing = [f for f in case["facts"] if f[1] not in std]
            page_ok = bool({c.page_id for c in ctx} & set(case["expected"]))
            n_facts += len(case["facts"])
            hit_facts += len(found)
            page_hits += page_ok
            sizes.append(len(msg))
            if missing:
                misses.append(f"{case['id']} ({', '.join(f'{k} {v}' for k, v in missing)})")
            rows.append({"setup": name, "id": case["id"], "suite": case["suite"],
                         "context": [c.chunk_id for c in ctx], "facts": case["facts"],
                         "missing": missing, "expected_page": case["expected"], "page_hit": page_ok,
                         "user_message_chars": len(msg)})
        all_facts = sum(1 for c in cases if not [r for r in rows if r["setup"] == name and r["id"] == c["id"] and r["missing"]])
        tokens = [s / rate for s in sizes]
        summary[name] = {
            "fact_hit": [hit_facts, n_facts], "cases_with_all_facts": [all_facts, len(cases)],
            "page_hit": [page_hits, len(cases)],
            "context_tokens_mean": round(float(np.mean(tokens))), "context_tokens_max": round(float(np.max(tokens))),
            "misses": misses,
        }

    print(f"Fact-level search check: {len(cases)} cases with exact facts. Not scored: {counts}")
    print(f"Token estimate: {rate:.2f} characters per input token, measured over "
          f"{CALIBRATION_RUN.name}; context = the user message (pages + question)\n")
    for name, s in summary.items():
        fh, fn_ = s["fact_hit"]
        ac, n = s["cases_with_all_facts"]
        ph, _ = s["page_hit"]
        print(f"{name}")
        print(f"  fact hit rate:        {fh}/{fn_} facts = {100 * fh / fn_:.0f}%   "
              f"(cases with every fact: {ac}/{n} = {100 * ac / n:.0f}%)")
        print(f"  page hit rate:        {ph}/{n} = {100 * ph / n:.0f}%")
        print(f"  context size:         about {s['context_tokens_mean']} tokens on average, "
              f"{s['context_tokens_max']} at most")
        print(f"  cases with a missing fact ({len(s['misses'])}): {'; '.join(s['misses']) or 'none'}")
        page_miss = [f"{r['id']} (want {'|'.join(r['expected_page'])})" for r in rows
                     if r["setup"] == name and not r["page_hit"]]
        s["page_misses"] = page_miss
        print(f"  cases missing the expected page ({len(page_miss)}): {'; '.join(page_miss) or 'none'}\n")

    out_dir = ROOT / "results" / f"{dt.datetime.now():%Y-%m-%d_%H%M}_fact-check"
    out_dir.mkdir(parents=True, exist_ok=False)
    (out_dir / "summary.json").write_text(json.dumps(
        {"date": dt.date.today().isoformat(), "cases": len(cases), "not_scored": counts,
         "token_fit": {"overhead": overhead, "chars_per_token": rate, "from": CALIBRATION_RUN.name},
         "embed_model": f"{retrieval.EMBED_MODEL}@{retrieval.EMBED_REVISION}", "setups": summary},
        indent=1, ensure_ascii=False), encoding="utf-8")
    with (out_dir / "per_case.jsonl").open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"Saved {out_dir.relative_to(ROOT)}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
