# Fact-level search check (D61) — Dec 23, 2026

Claude's report. Free: no API calls. Raw output: `results/2026-12-23_0052_fact-check/`. Re-run: `.venv/bin/python scripts/check_facts.py`. tests/holdout/ was not opened.

## What was checked

- **The question:** are the exact facts a case needs actually in the text the model receives? That text is the search results plus pinned A1 and A3, plus the question.
- **Exact facts:** the phone numbers, prices, clock times and links named in must_include.
  - Phone numbers and times are standardized the same way as scoring (D49).
  - 911, 988 and 711 are left out: the prompt and the fixed replies supply them.
- **Cases:** **45 cases from cases.csv** have such a fact (51 facts in all).
  - Not scored: 75 cases.csv cases with no exact fact, and 6 multi-turn cases.
  - critical_cases.csv (30) and emergency_short.csv (10) have no must_include column, so they have no exact facts to check. Their 911 and 988 come from the fixed replies.
- **Context size** is in tokens. It's estimated at 2.59 characters per token, measured over all 18 real calls in smoke v0.3. That rate includes the schema overhead, so it slightly overstates tokens [assumed].

## Results [verified]

| | (a) Sections, top 6 (today) | (b) Whole pages, top 4 |
|---|---|---|
| Fact hit rate | 43/51 = **84%** | 49/51 = **96%** |
| Cases with every fact in context | 38/45 (84%) | 43/45 (96%) |
| Page hit rate, these 45 cases | 43/45 (96%) | 41/45 (91%) |
| Page hit rate, all 106 single-turn cases | 103/106 (97%) | 101/106 (95%) |
| Context size (pages + question) | ~1,660 tokens average, ~1,920 max | ~2,560 tokens average, ~3,230 max |

**Facts missing from context**

(a) sections, top 6: 7 cases
- G-026 ($100);
- G-027, G-028, F-002 and G-039: all need Financial Counseling, (617) 555-0109. G-028 also needs estimates.example.org;
- P-007 (Privacy Office, (617) 555-0106);
- S-013 (portal.example.org).

(b) whole pages, top 4: 2 cases
- P-007 (Privacy Office, 0106);
- S-013 (portal.example.org).

**Expected page missing from context**
- (a): P-002 (C6), S-027 (C7) and, among all 106, G-050 (D2).
- (b): the same three, plus G-033 (A2) and P-007 (C6).

## What this shows

- **The 0109 line is a pattern, not one case.** 4 of the 7 misses in (a) are the same fact: the Financial Counseling line. It's on D3's "How to apply" section, D4 and D5's who-to-call table. With sections, search finds the "If you cannot pay" sections and never the one with the number. Whole pages bring it in.
- **The trade-off:**
  - (b) gets more facts into the model's hands (+12 points).
  - It loses 2 of 106 pages, because 4 whole pages cover fewer pages than 6 sections can.
  - It sends about 900 more tokens per call (+55% context). That's about $0.0001 more per call [assumed: Haiku 5.5 at $0.10 per million input tokens].
- **A risk to watch with (b):** whole pages carry more text that's off the question. For P-001, search returns C11, so the whole gifts and flowers page goes in, which is the source of SE-001 and SE-003. D60's sentence and the P-001 x5 stability test are the guard.

## Recommendation (Surya decides; not applied)

**Choose (b), whole pages, top 4.**
- Exact facts (numbers, times, links) are the main thing a hospital FAQ assistant gets wrong in ways that matter. D49 scores them exactly.
- (b) closes a systematic gap (the 0109 line) for a small cost.
- The 2 lost pages (G-033 A2, P-007 C6) are worth watching in the baseline.
- Caveat: this was measured on the dev set after seeing it, so the hold-out run is the real test.

**If you choose (b), the change is:**
- the search returns pages ranked by their best section, and the top 4 go in whole;
- A1 and A3 go in whole, not just A3's table;
- citations work as before, because quotes still have to be on the cited page.

**Smoke v0.4 estimate** (18 model calls, same 20 cases, system_v4):
- with (b): about 4,800 input tokens per call, **about $0.011** for the run;
- with (a): about $0.009.
