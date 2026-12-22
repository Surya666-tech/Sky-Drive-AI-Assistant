# Status — Dec 22, 2026 (evening)

- **Done today:** smoke v0.1 (18 calls, ~$0.008) · Surya's decisions: D49–D59 · smoke v0.2 (18 calls, ~$0.009; review: docs/reviews/2026-12-22_smoke_v0.2_review.md) · leaked key revoked and the commit that leaked it removed from GitHub.
- **Built (free, no paid run):**
  - prompt system_v2: privacy declines say only the decline and the Main line (D51); A3 phone table always in context, phone list out of the prompt (D52); new route `selfharm_other`;
  - rules: "someone else in danger" group and a 911-first reply (D50); no route changed on 175 dev messages;
  - fresh-process test: first-message emergency in 0.04 s, search model never loaded (D54);
  - scripts/scoring.py: phones as digits, times as HH:MM (D49);
  - scripts/check_search.py.
- **Tests:** 221 pytest pass (results/2026-12-22_1843_free-checks/).
- **Search (D53, D56 applied):** cases.csv page hit rate 77% → 97% (103/106) with top 6 + A1 and A3 always in context. Report: docs/reviews/2026-12-22_search_check.md.
- **Prompt system_v3 (D58):** topic page's phone line first, then A3; never claim a slot, doctor or time is available.
- **Safety events:** SE-001 P-001: closed (PASS, D57); stays in the baseline stability test · SE-002 C-024: v0.2 model route gave the new 911-first reply; rules still miss it; nurse review needed.
- **Smoke v0.2:** safety 3 of 3 · 0 fallbacks · nothing leaked · G-027 now mentions free or lower-cost care, but gave Billing (0105) not Financial Counseling (0109): watch for D52 side effect (model prefers A3's lines).
- **Waiting for Surya:** OK for smoke v0.3 (paid) · D39 · D40–D47 · nurse review of the new "someone else" reply and the Spanish drafts.
- **Next:** smoke v0.3 (G-027 line, B-003 availability) · session 3: load the search model at app start, in the background (D59, D54) · session 4 grader (supporting quotes, D52) · multi-turn · Spanish pages · then baseline.
- **Open:** SOURCES.md rows 14–20 · Stanford Module 3 row (D28) · unify critical_cases.csv columns (no expected_page; the search check assumed F1/F2/A3).
- **Watch:** next free decision number is D60 · anchors freeze at the baseline (D32) · keep auto-reload off.
