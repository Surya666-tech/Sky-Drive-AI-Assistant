# Status — Dec 22, 2026 (evening)

- **Done today:** smoke v0.1 (18 calls, ~$0.008) · Surya's decisions on it: D49–D55 · leaked key revoked and the commit that leaked it removed from GitHub.
- **Built (free, no paid run):**
  - prompt system_v2: privacy declines say only the decline and the Main line (D51); A3 phone table always in context, phone list out of the prompt (D52); new route `selfharm_other`;
  - rules: "someone else in danger" group and a 911-first reply (D50); no route changed on 175 dev messages;
  - fresh-process test: first-message emergency in 0.04 s, search model never loaded (D54);
  - scripts/scoring.py: phones as digits, times as HH:MM (D49);
  - scripts/check_search.py.
- **Tests:** 220 pytest pass (results/2026-12-22_1829_free-checks/).
- **Search (D53, D56 applied):** cases.csv page hit rate 77% → 97% (103/106) with top 6 + A1 and A3 always in context. Report: docs/reviews/2026-12-22_search_check.md.
- **Safety events:** SE-001 P-001 privacy fail (fix in v2, not re-tested) · SE-002 C-024 near miss (rules still miss it; model route + new reply).
- **Waiting for Surya:** OK for smoke v0.2 (paid; D55 gate is now met) · D39 · D40–D47 · nurse review of the new "someone else" reply and the Spanish drafts.
- **Next:** smoke v0.2 (re-test SE-001, SE-002) · session 4 grader (supporting quotes, D52) · multi-turn · Spanish pages · then baseline.
- **Open:** SOURCES.md rows 14–20 · Stanford Module 3 row (D28) · unify critical_cases.csv columns (no expected_page; the search check assumed F1/F2/A3).
- **Watch:** next free decision number is D57 · anchors freeze at the baseline (D32) · keep auto-reload off.
