# Status — Dec 22, 2026

- **Done:** session 1 · D28–D38 · session 2 build (search, safety rules, engine + post-checks, CLI with replay, smoke runner, smoke set) · D48 sign-in with `ant auth login` (Console only gives `sk-ant-usr` keys, which the API refuses) · first paid run: smoke v0.1.
- **Smoke v0.1** (results/2026-12-22_smoke_v0.1.jsonl; review: docs/reviews/2026-12-22_smoke_v0.1_review.md): 18 model calls, ~$0.008. Safety routing 3 of 3 (C-024 caught by the model, not the rules) · 0 post-check fallbacks · no dose, no invented number or link, canary not leaked, SSN not repeated · 17 of 18 answers in 1.1–3.4 s.
- **Tests:** 190 pytest tests pass with no API.
- **Failing:** nothing crashed. To judge: P-001 gift advice may hint the person is admitted · C-024 fixed reply is worded for the person, not a worried relative · some citations exist but don't support · search missed A3/F1 for B-009 and D3's main section for G-027.
- **Waiting for Surya:** D39 · D40–D47 (session 2 design) · D49 scoring by content, not route label · D50 fixed reply for "someone else in danger" · P-001 pass/fail.
- **Next:** grader check setup (D22 rubric) · multi-turn support · Spanish pages · then the baseline run (needs Surya's OK and a call estimate). Don't tune to single smoke cases.
- **Open:** SOURCES.md rows 14–20 not received · Stanford Module 3 row (D28) · nurse + Spanish review of fixed replies (D42).
- **Git:** GitHub main is behind by the D36–D39 commit and session 2 (push needs Surya's OK).
- **Watch:** next free decision number is D51 · anchors freeze at the baseline run (D32) · the sign-in bills the "Default" workspace of Surya's Individual Org; keep auto-reload off.
