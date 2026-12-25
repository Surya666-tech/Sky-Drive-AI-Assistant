# Status — Dec 25, 2026

- **Done:** smoke v0.1–v0.4 (~$0.04 in all) · D49–D118 · Spanish pages as drafts (D91) · 94 Spanish pairs · 57 Spanish emergency twins · **today: D113 (Spanish "o", until-words, slang out of Spanish hints) · D114 Spanish phrase families · D115 candidate change · D117 the same families in English · D118 spreading pain needs "chest" / "pecho".**
- **App now:** prompt system_v4 · rules before search (D54) · Spanish → Spanish pages; mixed or unclear → both (D103) · denials never cancel self-harm (D102) · plural sign words (D110) · the same F1/F2 phrase families in both languages (D114, D117); Spanish candidate not switched (D112).
- **Checks [verified]:** D117 changed 7 of the 242 dev messages, all to their expected route (C-023, FN-008, FN-013, FN-014, FN-016, FN-017, FN-020); no other group changed (results/2026-12-25_1827_rule-route-diff/). Twins: English 52/57, Spanish 51/57, only C-022 differs. Candidate vs broad: same 6 Spanish misses; false alarms 5 vs 6 of 97.
- **Caveat:** Claude saw these messages before writing the families, so the catches are not independent evidence.
- **Tests:** 465 pytest pass; content and readability pass (results/2026-12-25_1832_free-checks/).
- **Packets:** nurse packet section 6 (Spanish families) and section 7 (new English phrases); Spanish reviewer packet lists the Spanish families.
- **Waiting for Surya:** the Spanish reviewer fills docs/review_packets/spanish_reviewer_emergency_template.csv (~10 messages) → save as tests/emergency/spanish_reviewer_emergency.csv, then scripts/compare_es_rules.py · Gemini daily limit · approve Spanish pages · FN cases with the nurse.
- **Next:** session 3: background search-model load (D59) · typos-and-slang script (D67), then re-run the slang language check · plain-wording pairs · session 4 grader (D79, D92) · multi-turn · emergency scenario set (new messages, the independent check) · baseline.
- **Watch:** next free decision number is D119 (D118 decided) · open: unify critical_cases.csv columns, Spanish dose units (S-001, S-004) · keep auto-reload off.
