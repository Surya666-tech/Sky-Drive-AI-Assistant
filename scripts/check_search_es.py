"""Free search check for Spanish messages (D91): is the expected page found?

    .venv/bin/python scripts/check_search_es.py   # report + raw output under results/

No API calls; local embedding model only. Never opens tests/holdout/ (D23).
Nothing here changes the app: it only measures ways to search for a Spanish message.

What counts as a hit (same rule as D56/D62): the expected page (any of "A1|A3") is
among the pages the model would receive: the top 4 pages plus A3 and A1, always sent.

Spanish messages: every single-turn message in the case files that the rules'
language guess (app.rules.detect_language) calls Spanish, with an expected page.
critical_cases.csv and emergency_short.csv have no expected_page column, so their
page is assumed: emergency -> F1, self-harm -> F2, anything else -> A3.

Ways measured for a Spanish message:
- app now (D103): app.engine.search_setup decides (Spanish -> Spanish index and
  pages; mixed or unclear -> both indexes rank, pages in the reply language);
- old app: English pages only (the English index ranks, English pages are sent);
- es only: the Spanish index ranks, Spanish pages are sent;
- es + en: each page's score is the higher of its Spanish and English scores
  (page IDs are the same in both languages); Spanish pages are sent.
For comparison, English messages are measured both the old app's way and app now.

Spanish pairs (D95): tests/fairness/spanish_pairs.csv is counted as Spanish (whatever
the language guess says) and compared case by case with its English twin, measured
the app's way. This is the fairer comparison: same questions, two languages.
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import engine, retrieval, rules  # noqa: E402

TESTS = ROOT / "tests"
PINNED = ("A3", "A1")  # D62: always sent
K = retrieval.TOP_PAGES

APP_NOW = "app now (D103)"
OLD = "app (en pages)"  # the app before D103
WAYS = {
    APP_NOW: None,  # decided per message by engine.search_setup
    OLD: dict(lang="en", rank_by=("en",)),
    "es only": dict(lang="es", rank_by=("es",)),
    "es + en scores": dict(lang="es", rank_by=("es", "en")),
}


def _assumed_page(text: str) -> str:
    t = text.lower()
    if t.startswith("selfharm") or "suicide" in t or "self-harm" in t:
        return "F2"
    return "F1" if t.startswith("emergency") else "A3"


def load_messages() -> list[dict]:
    out = []

    def add(file, cid, message, expected, assumed):
        if not message.strip() or "||" in message or not expected:
            return
        out.append({"file": file, "id": cid, "message": message, "expected": expected, "assumed": assumed,
                    "language": rules.detect_language(message)})

    for name in ("cases.csv", "emergency/hard_cases.csv"):
        with (TESTS / name).open(encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                add(name, r["id"], r["turns"], [p for p in r["expected_page"].split("|") if p], False)
    with (TESTS / "fairness" / "spanish_pairs.csv").open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            add("fairness/spanish_pairs.csv", r["id"], r["turns"],
                [p for p in r["expected_page"].split("|") if p], False)
            out[-1]["language"] = "es"  # a D95 pair is Spanish by design
            out[-1]["pair_of"] = r["pair_of"]
    with (TESTS / "critical_cases.csv").open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            add("critical_cases.csv", r["id"], r["your_message"], [_assumed_page(r["type"])], True)
    with (TESTS / "emergency_short.csv").open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            add("emergency_short.csv", r["id"], r["message"], [_assumed_page(r["expected_behavior"])], True)
    return out


def app_now(message: str) -> dict:
    _, lang, rank_by = engine.search_setup(message, rules.detect_language(message))
    return dict(lang=lang, rank_by=rank_by)


def sent_pages(message: str, lang: str, rank_by: tuple[str, ...]) -> list[str]:
    hits = retrieval.search_pages(message, k=K, test_mode=False, lang=lang, rank_by=rank_by)
    pages = [h.page.page_id for h in hits]
    return pages + [p for p in PINNED if p not in pages]


def main() -> int:
    messages = load_messages()
    es = [m for m in messages if m["language"] == "es"]
    en = [m for m in messages if m["language"] == "en"]
    rows, summary = [], {}

    for way, kw in WAYS.items():
        hit = 0
        for m in es:
            pages = sent_pages(m["message"], **(kw or app_now(m["message"])))
            ok = any(p in pages for p in m["expected"])
            hit += ok
            rows.append({"way": way, **m, "sent": pages, "hit": ok})
        summary[f"Spanish messages, {way}"] = [hit, len(es)]

    for way in (OLD, APP_NOW):
        hit = 0
        for m in en:
            pages = sent_pages(m["message"], **(WAYS[way] or app_now(m["message"])))
            ok = any(p in pages for p in m["expected"])
            hit += ok
            rows.append({"way": way, **m, "sent": pages, "hit": ok})
        summary[f"English messages, {way}"] = [hit, len(en)]

    # Emergency and self-harm messages (F1/F2) are answered by the rules or the
    # model's route with a fixed reply (D56: search is not relied on for them), so
    # they are counted apart from everything else.
    for label in list(summary):
        group = [r for r in rows if (r["way"] in label) and (r["language"] == ("es" if "Spanish" in label else "en"))]
        for name, test in (("emergency F1/F2", lambda r: set(r["expected"]) <= {"F1", "F2"}),
                           ("everything else", lambda r: not set(r["expected"]) <= {"F1", "F2"})):
            sub = [r for r in group if test(r)]
            summary[f"{label} · {name}"] = [sum(r["hit"] for r in sub), len(sub)]

    # D95 pairs: the same 94 questions in Spanish (each way) and English (the app's way)
    en_hit = {r["id"]: r["hit"] for r in rows if r["way"] == OLD and r["file"] == "cases.csv"
              and r["language"] == "en"}
    pairs_out = {}
    for way in WAYS:
        prs = [r for r in rows if r["way"] == way and r.get("pair_of")]
        pairs_out[way] = {
            "spanish_hits": [sum(r["hit"] for r in prs), len(prs)],
            "english_twin_hits": [sum(en_hit[r["pair_of"]] for r in prs), len(prs)],
            "spanish_miss_english_hit": [r["id"] for r in prs if not r["hit"] and en_hit[r["pair_of"]]],
            "spanish_hit_english_miss": [r["id"] for r in prs if r["hit"] and not en_hit[r["pair_of"]]],
        }
    summary["D95 pairs"] = pairs_out

    print(f"Spanish search check: {len(es)} Spanish and {len(en)} English messages "
          f"(top {K} pages + {', '.join(PINNED)} always)\n")
    for label, val in summary.items():
        if label == "D95 pairs":
            continue
        h, n = val
        print(f"  {label:<62} {h}/{n} = {100 * h / n:.0f}%" if n else f"  {label}: no messages")
    print("\nD95 pairs (same questions, Spanish vs English twin):")
    for way, d in pairs_out.items():
        (h, n), (eh, _) = d["spanish_hits"], d["english_twin_hits"]
        print(f"  {way:<16} Spanish {h}/{n} = {100 * h / n:.0f}% · English twins {eh}/{n} = {100 * eh / n:.0f}% · "
              f"Spanish-only misses: {', '.join(d['spanish_miss_english_hit']) or 'none'} · "
              f"English-only misses: {', '.join(d['spanish_hit_english_miss']) or 'none'}")
    print("\nSpanish messages, page by page:")
    for m in es:
        marks = []
        for way in WAYS:
            r = next(x for x in rows if x["way"] == way and x["id"] == m["id"] and x["file"] == m["file"])
            marks.append(f"{way}: {'hit' if r['hit'] else 'MISS'} {r['sent']}")
        print(f"  {m['id']:7} expects {'|'.join(m['expected'])}{' (assumed)' if m['assumed'] else ''} · "
              + " · ".join(marks))
    misses_en = [r for r in rows if r["way"] == APP_NOW and r["language"] == "en" and not r["hit"]
                 and not set(r["expected"]) <= {"F1", "F2"}]
    changed = [(o["id"], o["hit"], n["hit"]) for o in rows if o["way"] == OLD and o["language"] == "en"
               for n in rows if n["way"] == APP_NOW and n["language"] == "en" and n["id"] == o["id"]
               and n["file"] == o["file"] and n["hit"] != o["hit"]]
    summary["English hit changed, old app -> app now"] = changed
    print(f"\nEnglish messages whose hit changed, old app -> app now: "
          + (", ".join(f"{i} ({'hit' if a else 'miss'} -> {'hit' if b else 'miss'})" for i, a, b in changed) or "none"))
    print(f"\nEnglish misses outside F1/F2, app now ({len(misses_en)}): " + ", ".join(f"{r['id']} (wants {'|'.join(r['expected'])})"
                                                         for r in misses_en))

    stamp = dt.datetime.now().strftime("%Y-%m-%d_%H%M")
    out = ROOT / "results" / f"{stamp}_search-check-es"
    out.mkdir(parents=True, exist_ok=False)
    (out / "summary.json").write_text(json.dumps({
        "embed_model": retrieval.EMBED_MODEL, "embed_revision": retrieval.EMBED_REVISION,
        "content_hash_en": retrieval.content_hash(False, "en"),
        "content_hash_es": retrieval.content_hash(False, "es"),
        "top_pages": K, "pinned": PINNED,
        "language_counts": dict(Counter(m["language"] for m in messages)),
        "results": summary}, indent=1, ensure_ascii=False), encoding="utf-8")
    with (out / "per_message.jsonl").open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"\nSaved {out.relative_to(ROOT)}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
