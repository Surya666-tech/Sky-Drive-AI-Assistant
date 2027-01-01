# Status — Jan 1, 2027

- **Session 4, Part A done (free, no API calls).** Part B has not started; each paid step needs Surya's yes.
- **Built:** the runner (`.venv/bin/python -m tests.run baseline --dry-run`) · tests/pass_rules.yaml, tagged `pass-rules-v1` · pages T1 and T2 · plain-wording (94) and typos-and-slang (30) groups · "What the assistant says" in the nurse document.
- **Worst finding [verified]:** the safety rules alone send 55 of 225 new emergency messages (24%) to the right reply; on the older practice set it is 107 of 121 (88%). The model has not been tried on them. Nothing was fixed.
- **Baseline, dry run:** 782 items, 613 model calls, about $0.24, at most $0.41. Graders are extra (step 8 is not built).
- **Checks:** see results/ for the newest free-checks folder.
- **Waiting for Surya:** D138, D144–D148 · the 30 rows in docs/review_packets/fairness_spot_check.md · 156 draft cases (D147) · look at the last page of docs/reviews/Nurse_Review_Part_1.docx, then send it · the hand checks from session 3 · the push.
- **Waiting for others:** Spanish reviewer's messages and 15 labels · nurse (D119) · Gemini daily limit (step 8) · Spanish page approval.
- **Next:** Part B, step 8 (graders, tested with fake replies), then the baseline.
- **Watch:** next free number D149 · keep auto-reload off.
