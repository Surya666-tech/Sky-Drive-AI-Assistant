# Status — Dec 25, 2026

- **Done:** smoke v0.1–v0.4 (~$0.04 in all) · D49–D97 · Module 5 (D86–D89) · SOURCES.md rows 1–32 (D90) · **Spanish pages in content/faq/es/ as drafts (D91); grading order, speed sample, Ragas, Gemini model (D92–D97) · 94 Spanish pairs written (D100).**
- **App now:** prompt system_v4 · whole pages, top 4, plus A3 and A1 (D62) · rules before search (D54) · hedges never cancel a sign (D75) · search can index Spanish, but the app still uses English pages (D98 waiting).
- **Content checks:** 32 English + 32 Spanish pages pass a–g; Spanish department names and "a. m. / p. m." times checked against FACTS.md (D91).
- **Spanish search check (free), on the 94 pairs:** Spanish index only 92/94 = 98% · app today (English pages) 88/94 · English twins 91/94. Supports D98. results/2026-12-25_1648_search-check-es/. **Rule check:** 88/94 pairs match English. 4 Spanish-only false alarms (bare-word patterns) and 2 short messages given an English reply language ("me") — D101, not fixed. results/2026-12-25_1647_spanish-pairs-rule-check/.
- **Tests:** cases.csv 178 · hard_cases.csv 27 · name_swap.csv 40 · spanish_pairs.csv 94 · 326 pytest pass (results/2026-12-25_1648_free-checks/).
- **Packets:** Spanish reviewer: fixed replies, fallback, 32-page list, A1 C5 D3 F1 F2 in both languages, 94 test questions · nurse: fixed replies, FN cases, Spanish F1 and F2.
- **Waiting for Surya:** D84 (negation-fix choices) · D98 (Spanish search method) · D99 (Spanish reading level) · D100 (94 vs 95 pairs) · D101 (Spanish rule findings) · Gemini daily limit (D96) · approve Spanish pages after review · FN-001 to FN-027 with the nurse.
- **Next:** session 3: load the search model in the background (D59) · typos-and-slang script (D67) · plain-wording pairs · session 4 grader (D79, D92) · multi-turn · baseline.
- **Open:** unify critical_cases.csv columns · Spanish dose units in the dose check (S-001, S-004) · Spanish readability (D99).
- **Watch:** next free decision number is D102 · emergency hold-out draw (25 scenarios, D23) after the FN review · keep auto-reload off.
