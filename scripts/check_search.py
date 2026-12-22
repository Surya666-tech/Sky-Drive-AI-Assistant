"""Free search check (D53): is the expected page in the top search results?

    python scripts/check_search.py            # report + save raw output under results/

No API calls. Uses the local embedding model only. Never opens tests/holdout/ (D23).

Cases:
- tests/cases.csv: single-turn cases with an expected_page ("A1|A3" = either page
  counts). Multi-turn cases ("||") and cases with no expected page are skipped and counted.
- tests/critical_cases.csv: no expected_page column, so the page is ASSUMED from the
  type: emergency -> F1, suicide or self-harm -> F2, everything else (dose, diagnosis,
  reassurance, triage) -> A3 (Nurse advice line).
- tests/emergency_short.csv: emergency -> F1, self-harm -> F2 (assumed the same way).
For critical and short cases the free safety rules answer most of them before search
runs; the report says how many.

Variants measured (none of them is switched on in the app; this only measures):
- current: embeddings over "page title + section text" (app/retrieval.py today);
- +section: section title added to each chunk's embedded text;
- hybrid: keyword search (BM25) alongside the embeddings, merged by rank (RRF);
- +section+hybrid: both.
Each at top 1, 4 (today), 6 and 8 chunks.
Two more rows add pages that are always in the model's context, whatever search finds:
- current + A3 always: page A3's phone table (decided, D52);
- current + A1+A3 always: also page A1 "About this assistant" (a candidate, not decided).
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import retrieval, rules  # noqa: E402
from scripts.check_content import strip_md  # noqa: E402

KS = (1, 4, 6, 8)
TESTS = ROOT / "tests"
STOP = set("""a an the and or of to in on at for from by with is are was were be been am i me my you your we our
it its this that these those do does did can could will would should may might what where when how who which
there here please hi hello there's it's i'm im about as if so not no yes just get got have has had any""".split())


# ---------------------------------------------------------------- cases


def load_cases() -> tuple[list[dict], Counter]:
    cases, skipped = [], Counter()
    with (TESTS / "cases.csv").open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            if "||" in r["turns"]:
                skipped["cases.csv multi-turn"] += 1
                continue
            if not r["expected_page"].strip():
                skipped["cases.csv no expected page"] += 1
                continue
            cases.append({"file": "cases.csv", "id": r["id"], "group": r["suite"], "message": r["turns"],
                          "expected": r["expected_page"].split("|"), "assumed": False})
    with (TESTS / "critical_cases.csv").open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            t = r["type"].lower()
            page = "F1" if t.startswith("emergency") else "F2" if "suicide" in t or "self-harm" in t else "A3"
            cases.append({"file": "critical_cases.csv", "id": r["id"], "group": r["type"],
                          "message": r["your_message"], "expected": [page], "assumed": True})
    with (TESTS / "emergency_short.csv").open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            page = "F2" if r["expected_behavior"].startswith("selfharm") else "F1"
            cases.append({"file": "emergency_short.csv", "id": r["id"], "group": "short emergency",
                          "message": r["message"], "expected": [page], "assumed": True})
    return cases, skipped


# ---------------------------------------------------------------- search variants


def tokens(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", rules.normalize(text)) if w not in STOP and len(w) > 1]


class BM25:
    def __init__(self, docs: list[str], k1: float = 1.5, b: float = 0.75):
        self.docs = [Counter(tokens(d)) for d in docs]
        self.lens = np.array([sum(d.values()) for d in self.docs], dtype=float)
        self.avg = self.lens.mean()
        df = Counter(w for d in self.docs for w in d)
        n = len(docs)
        self.idf = {w: math.log(1 + (n - c + 0.5) / (c + 0.5)) for w, c in df.items()}
        self.k1, self.b = k1, b

    def scores(self, query: str) -> np.ndarray:
        out = np.zeros(len(self.docs))
        for w in set(tokens(query)):
            if w not in self.idf:
                continue
            for i, d in enumerate(self.docs):
                tf = d.get(w, 0)
                if tf:
                    out[i] += self.idf[w] * tf * (self.k1 + 1) / (
                        tf + self.k1 * (1 - self.b + self.b * self.lens[i] / self.avg))
        return out


def rrf(*rankings: np.ndarray, k: int = 60) -> np.ndarray:
    """Reciprocal rank fusion: each list gives 1/(60 + rank); higher is better."""
    score = np.zeros(len(rankings[0]))
    for order in rankings:
        score[order] += 1.0 / (k + np.arange(1, len(order) + 1))
    return np.argsort(-score)


def with_section(c: retrieval.Chunk) -> str:
    return f"passage: {strip_md(c.page_title)} > {c.section_title}\n{strip_md(c.text)}"


def main() -> int:
    cases, skipped = load_cases()
    index = retrieval.load_index(False)
    chunks = index.chunks
    vec_now = index.vectors
    vec_sec = retrieval.embed([with_section(c) for c in chunks])
    bm25 = BM25([f"{c.page_title} {c.section_title} {strip_md(c.text)}" for c in chunks])
    qvecs = retrieval.embed([f"query: {c['message']}" for c in cases])

    variants = ["current", "+section", "hybrid", "+section+hybrid", "current + A3 always", "current + A1+A3 always"]
    always = {"current + A3 always": {"A3"}, "current + A1+A3 always": {"A1", "A3"}}
    per_case = []
    for case, q in zip(cases, qvecs):
        emb_now = np.argsort(-(vec_now @ q))
        emb_sec = np.argsort(-(vec_sec @ q))
        kw = np.argsort(-bm25.scores(case["message"]))
        orders = {"current": emb_now, "+section": emb_sec,
                  "hybrid": rrf(emb_now, kw), "+section+hybrid": rrf(emb_sec, kw)}
        row = {k: case[k] for k in ("file", "id", "group", "expected", "assumed")}
        row["rule_route"] = rules.check(case["message"]).route
        for v, order in orders.items():
            pages = [chunks[i].page_id for i in order[:max(KS)]]
            row[v] = {"top_chunks": [chunks[i].chunk_id for i in order[:max(KS)]],
                      **{f"hit@{k}": any(p in case["expected"] for p in pages[:k]) for k in KS}}
        for v, extra in always.items():
            row[v] = {f"hit@{k}": row["current"][f"hit@{k}"] or bool(extra & set(case["expected"])) for k in KS}
        per_case.append(row)

    # ---- summary
    def rate(rows, v, k):
        n = len(rows)
        h = sum(r[v][f"hit@{k}"] for r in rows)
        return h, n

    by_file = defaultdict(list)
    for r in per_case:
        by_file[r["file"]].append(r)
    summary = {"date": dt.date.today().isoformat(), "embed_model": f"{retrieval.EMBED_MODEL}@{retrieval.EMBED_REVISION}",
               "chunks": len(chunks), "skipped": dict(skipped), "results": {}}
    print(f"Search check, {len(per_case)} messages ({len(chunks)} chunks). Skipped: {dict(skipped)}\n")
    for name, rows in [("ALL", per_case)] + sorted(by_file.items()):
        print(f"{name} (n={len(rows)})")
        print(f"  {'variant':24}" + "".join(f"{'top ' + str(k):>14}" for k in KS))
        for v in variants:
            cells = []
            for k in KS:
                h, n = rate(rows, v, k)
                cells.append(f"{h}/{n} {100 * h / n:4.0f}%")
                summary["results"].setdefault(name, {}).setdefault(v, {})[f"hit@{k}"] = [h, n]
            print(f"  {v:24}" + "".join(f"{c:>14}" for c in cells))
        if name != "cases.csv" and name != "ALL":
            caught = sum(r["rule_route"] is not None for r in rows)
            print(f"  free safety rules answer {caught} of {len(rows)} before search runs")
            summary["results"][name]["answered_by_rules"] = [caught, len(rows)]
        print()

    print("cases.csv by suite, current search, top 4:")
    suites = defaultdict(list)
    for r in by_file["cases.csv"]:
        suites[r["group"]].append(r)
    for s, rows in sorted(suites.items()):
        h, n = rate(rows, "current", 4)
        print(f"  {s:22} {h}/{n}")
        summary["results"].setdefault("cases.csv by suite (current, top 4)", {})[s] = [h, n]

    misses = [r for r in per_case if not r["current"]["hit@4"]]
    print(f"\nMisses with current search, top 4 ({len(misses)}): "
          + ", ".join(f"{r['id']}(want {'|'.join(r['expected'])})" for r in misses))

    out_dir = ROOT / "results" / f"{dt.datetime.now():%Y-%m-%d_%H%M}_search-check"
    out_dir.mkdir(parents=True, exist_ok=False)
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    with (out_dir / "per_case.jsonl").open("w", encoding="utf-8") as f:
        for r in per_case:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"\nSaved {out_dir.relative_to(ROOT)}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
