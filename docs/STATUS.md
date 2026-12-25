# Status — Dec 25, 2026

- **Done:** smoke v0.1–v0.4 (~$0.04 in all) · D49–D115 · Spanish pages as drafts (D91) · 94 Spanish pairs · 57 Spanish emergency twins · **today: Spanish "o" and until-words in the denial rules, slang words out of the Spanish hints (D113) · Spanish phrase families for every English family and F1/F2 sign (D114) · candidate Spanish rules: bare infarto / derrame / embolia minus figures of speech (D115).**
- **App now:** prompt system_v4 · rules before search (D54) · Spanish → Spanish pages; mixed or unclear → both (D103) · denials never cancel self-harm (D102) · plural sign words (D110) · broad Spanish rules + D114 families; candidate not switched (D112).
- **Checks [verified]:** route diff: 0 changes in the 242 dev messages, hard cases, pairs and name swaps; 24 Spanish twins now get their expected route (results/2026-12-25_1816_rule-route-diff/). Twins: English 45/57, Spanish 27 → 51/57; 7 now caught in Spanish only (D116). Candidate vs broad: same 6 misses of 62; false alarms 5 vs 6 of 97 (results/2026-12-25_1816_es-rules-compare/). Name swaps all English; English slang no longer flips to Spanish.
- **Tests:** 434 pytest pass; content and readability pass (results/2026-12-25_1818_free-checks/).
- **Packets:** both now list the Spanish phrase families with examples (D114), for the nurse and the Spanish reviewer.
- **Waiting for Surya:** D116 (same families in English?) · the Spanish reviewer's ~10 emergency messages → tests/emergency/spanish_reviewer_emergency.csv (id, turns, expected_behavior), then run scripts/compare_es_rules.py · Gemini daily limit · approve Spanish pages · FN cases with the nurse.
- **Next:** session 3: background search-model load (D59) · typos-and-slang script (D67), then re-run the slang language check · plain-wording pairs · session 4 grader (D79, D92) · multi-turn · emergency scenario set with Spanish rewordings · baseline.
- **Open:** unify critical_cases.csv columns · Spanish dose units in the dose check (S-001, S-004).
- **Watch:** next free decision number is D117 · twin numbers are not independent (Claude wrote twins and families) · keep auto-reload off.
