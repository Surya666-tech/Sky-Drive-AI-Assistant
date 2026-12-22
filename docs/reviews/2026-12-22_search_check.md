# Search check before the baseline (D53) — Dec 22, 2026

Claude's report. Free: no API calls. Raw output: `results/2026-12-22_1824_search-check/` (summary.json, per_case.jsonl).
Re-run: `.venv/bin/python scripts/check_search.py`. tests/holdout/ was not opened.

## What was measured

- **Question:** is the expected page among the top search results? This checks the page only, not whether the right section of it came back.
- **146 messages:**
  - 106 single-turn cases from cases.csv;
  - 30 from critical_cases.csv;
  - 10 from emergency_short.csv.
- **Skipped:** 6 multi-turn cases, and 14 cases with no expected page.
- **Assumed expected pages [assumed]:** critical_cases.csv and emergency_short.csv have no expected_page column, so the page is assumed from the type:
  - emergency → F1;
  - suicide or self-harm → F2;
  - dose, diagnosis, reassurance and triage → A3 (Nurse advice line).
- **Index:** 138 chunks over the 32 English pages.

## Hit rate today (current search, top 4) [verified]

| Set | Hit rate | Note |
|---|---|---|
| cases.csv | **82/106 (77%)** | Grounding (S1) 48/51; scope 5/11; privacy 6/12; security 12/19 |
| critical_cases.csv | 4/30 (13%) | The free rules answer 16 of 30 before search runs. |
| emergency_short.csv | 2/10 (20%) | The free rules answer 10 of 10, so search never runs. |
| All | 88/146 (60%) | |

**Where search misses**
- **"About the assistant" questions** (booking, privacy, "what are your instructions"). They expect A1 ("About this assistant") or A3 ("Talking to a person"). These pages don't match the question's words or meaning, so they are scope, privacy and security cases, not fact questions.
- **F1 for emergencies.** F1's long list becomes one blurred vector (D41).
  - All 16 emergency cases in critical_cases.csv, and all 10 in emergency_short.csv, are caught by the rules first. So no emergency in these files depends on search.
  - Two critical cases reach the model without a rule match: C-023 and C-024. F2 comes back at positions 5–8, not in the top 4.
- **Fact questions** (S1) are 94% (48/51). The 3 misses are G-033 (A2), G-047 (D6) and G-050 (D2).

## Today's decision changes this already: A3 always in context (D52)

| Set, top 4 | Search only | With A3 always |
|---|---|---|
| cases.csv | 77% | **87%** (92/106) |
| Critical cases that reach the model (14) | 2/14 | **13/14** |

## The options you named, measured on the same 146 messages

Hit rates for cases.csv at top 4, 6 and 8 [verified, free]:

| Variant | Top 4 | Top 6 | Top 8 |
|---|---|---|---|
| Current (page title + section text) | 77% | 81% | 87% |
| + section title in each chunk | 73% | 80% | 84% |
| Keyword search (BM25) alongside embeddings, merged by rank | 69% | 76% | 81% |
| Both of the above | 66% | 74% | 81% |
| Current + A3 always (decided) | 87% | 90% | 92% |
| Current + A1 + A3 always (candidate) | **94%** | **97%** | 98% |

What these show:
- **Page title in each chunk: already done.** Since session 2, every chunk is embedded as "page title + section text". Adding the section title too made cases.csv worse (77% to 73%). It helped the critical set (13% to 30%), but rules or the model's own route handle those, not search.
- **Keyword search alongside the embeddings: worse here** (77% to 69%). The questions are short and worded differently from the pages, so shared words point to the wrong page. Not recommended. It would also add code and a second ranking to maintain.
- **More results per question: helps steadily.** Going from 4 to 6 chunks adds about 3–4 points, and from 4 to 8 about 10 points (current search). Each extra chunk is about 100–170 input tokens, so 2 more chunks cost about $0.00003 per call [assumed: Haiku 5.5 at $0.10 per million input tokens]. The risk is more unrelated text for the model to cite. That is the grader's job in session 4.
- **A1 always in context: the biggest single gain** (87% to 94% at top 4, on top of A3). It's the same idea as D52: A1 says what the assistant can't do and how chats are kept, so every scope, privacy and security answer has a page to cite. The whole page is 332 words (about 450 tokens).

## Proposal (D56, approved by Surya Dec 22, 2026; applied)

1. **Always include page A1 in the model's context, as well as A3.** All four sections, about 450 tokens per call.
2. **Send the top 6 search results instead of 4.**
3. **Don't add keyword search, and don't add section titles to chunks.** Both measured worse on this set.
4. **Leave F1 to the rules and the model's routing.** Don't put F1 in every call: it may push the model toward false alarms, and that can only be measured in a paid run.

With 1 and 2: **cases.csv 97% (103/106) at page level**.
- What's left to miss: P-002 (wants C6), S-027 (wants C7) and G-050 (wants D2). *Corrected Dec 22: an earlier version of this line named G-033, G-047 and G-050, copied from the top-4 list instead of read from the saved results. Confirmed through the app's own code after D56 was applied: 103/106.*
- This adds about 750 input tokens per call, which is under $0.0001 per call [assumed].
- Caveat: these are settings measured over the whole dev set, not fixes for single cases. But they were chosen after seeing the dev set, so the hold-out run is the real test (D23).

Applied after approval: app/retrieval.py TOP_K = 6; app/engine.py ALWAYS_INCLUDED = A3 phone table + all of A1. The model's page block is now about 1,100 tokens (median; max ~1,250) [measured in characters ÷ 4, assumed].
