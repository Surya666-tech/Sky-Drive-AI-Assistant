# Status — Dec 23, 2026

- **Done today:** smoke v0.1–v0.4 (~$0.04 in all) · D49–D81 · all earlier "waiting" items decided (D39–D47, D64, D71–D74) · key leak fixed.
- **App now:** prompt system_v4 · whole pages, top 4, plus A3 and A1 (D62) · rules before search (D54) · **negation fix (D75): hedges such as "not sure" no longer cancel a sign; no route changed on 242 dev messages.**
- **Tests:** cases.csv 178 rows (21 must_not_include fields reworded, D39) · hard_cases.csv 27 (3 hedge cases added) · name_swap.csv 40 (D77) · 249 pytest pass; content and readability pass (results/2026-12-23_0626_free-checks/).
- **Packets:** docs/review_packets/nurse.md and spanish_reviewer.md, made from the app's own text (scripts/make_review_packets.py).
- **Grading (D79):** ~435 AI-graded cases per checkpoint (~124 critical + high), ~2,400 tokens per grading call; all 3 checkpoints ≈ $4.9 (range $3.8–7.1) of $10. Details: docs/reviews/2026-12-23_grading_cost_estimate.md.
- **Safety events:** SE-002 (C-024 rule miss) open, nurse review · SE-003 (P-001) baseline x5 decides.
- **Waiting for Surya:** D82 Ragas · D83 Spanish 96 vs ~120 pairs · D84 Claude's choices in the negation fix · D85 Gemini daily limit (AI Studio dashboard) · review FN-001 to FN-027 with the nurse.
- **Next:** session 3: load the search model in the background (D59) · typos-and-slang script (D67) · plain-wording pairs · session 4 grader (D79) · multi-turn · Spanish pages · baseline.
- **Open:** SOURCES.md rows 14–20 (+ Module 4 sources) · Stanford Module 3 row (D28) · unify critical_cases.csv columns · Spanish dose units in the dose check (S-001, S-004).
- **Watch:** next free decision number is D86 · emergency hold-out draw (25 scenarios, D23) after the FN review · keep auto-reload off.
