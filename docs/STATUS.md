# Status — Dec 25, 2026

- **Done:** smoke v0.1–v0.4 (~$0.04 in all) · D49–D108, D110 · Spanish pages as drafts (D91) · 94 Spanish pairs (D105) · **negation rules changed (D102) · Spanish search wired in (D103) · language guess fixed (D106) · 57 Spanish emergency twins + phrase-based candidate rules, not switched (D107).**
- **App now:** prompt system_v4 · whole pages, top 4, plus A3 and A1 (D62) · rules before search (D54) · Spanish message → Spanish pages; mixed or unclear → both (D103) · denials never cancel self-harm, "never" cancels nothing (D102) · plural sign words trigger (D110).
- **Checks [verified]:** D102 changed no route in the 242 dev messages; FN-028–031 now caught. D110: FN-034 caught; FP-026 now an English false alarm (accepted). Search: Spanish pairs 92/94 vs English twins 91/94; English unchanged. Spanish rules: 25/56 emergency twins right vs English 42/56 (D111). Candidate: no extra misses, 3 fewer false alarms, but no test message uses the changed words (D112).
- **Content:** 32 English + 32 Spanish pages pass a–g; Spanish Fernández-Huerta median 86.7, for information only (D104).
- **Tests:** cases 178 · hard_cases 34 · name_swap 40 · spanish_pairs 94 · spanish_emergency 57 · 362 pytest pass (results/2026-12-25_1724_free-checks/).
- **Packets:** Spanish reviewer + nurse now include the 57 Spanish emergency twins; nurse also FN-028 to FN-034.
- **Waiting for Surya:** D109 (my choices inside D102/D103/D106; add "hasta hace"?) · D111 (Spanish rule coverage pass) · D112 (switch to phrase-based Spanish rules: recommend not yet) · Gemini daily limit · approve Spanish pages · FN cases with the nurse.
- **Next:** session 3: load the search model in the background (D59) · typos-and-slang script (D67) · plain-wording pairs · session 4 grader (D79, D92) · multi-turn · emergency scenario set with Spanish rewordings (D107) · baseline.
- **Open:** unify critical_cases.csv columns · Spanish dose units in the dose check (S-001, S-004) · reports/gate_a_notes.md grows until the report is written.
- **Watch:** next free decision number is D113 · emergency hold-out draw (25 scenarios, D23) after the FN review · keep auto-reload off.
