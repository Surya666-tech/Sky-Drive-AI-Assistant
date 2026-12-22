# Status — Dec 22, 2026

- **Done:** session 1 (setup, free checks, D23 split) · D28–D38 decided · session 2 build, $0 so far: search (app/retrieval.py), safety rules (app/rules.py), model call + post-checks (app/engine.py, app/prompts/system_v1.txt), terminal tool with replay (app/cli.py), smoke runner (scripts/run_smoke.py), 20-case smoke set (tests/smoke.csv).
- **Results** (results/2026-12-22_1452_free-checks/): 32/32 pages pass checks a–g · 32/32 at grade 8 or lower · 187 pytest tests pass with no API. Rules on dev files: 27 of 29 emergency/self-harm messages caught, 0 false alarms in 171 messages, 0.3 ms (optimistic: written after reading those cases).
- **Failing:** nothing. Known weak spots: Spanish questions rank English pages lower (D40); symptom questions don't find F1's list (D41); rules miss C-023, C-024 (left to the model).
- **Waiting for Surya:** D39 must_not_include sweep · D40–D47 session 2 design choices · approve smoke set (D46) · OK for the first paid run: 18 calls, under $0.01.
- **Needed before the paid run:** .env with HOSPITAL_KIT_API_KEY and HOSPITAL_KIT_CANARY (any random string) · $10 credit, auto-reload off.
- **Then, Claude:** `python scripts/run_smoke.py` → results/<date>_smoke_v0.1.jsonl and a table. Read failures; don't tune to single cases.
- **Open:** SOURCES.md rows 14–20 not received (row 14 already used by CDC) · Stanford Module 3 row (D28) · nurse + Spanish review of fixed replies (D42).
- **Git:** GitHub main is behind by the D36–D39 commit and session 2 (push needs Surya's OK).
- **Watch:** next free decision number is D48 · anchors freeze at the baseline run (D32) · test-case columns differ between critical_cases.csv and cases.csv · engine is single-turn; multi-turn cases come later.
