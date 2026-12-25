# Gate A report — items to include

Running list, so nothing decided along the way is lost. The report itself is written in week 4.
Each item names the decision it comes from (docs/DECISIONS.md).

## Required sections (decided)
- Opens with the intended-use statement (D86); change-control table (D87); device-status limit (D88).
- MINIMAR-style transparency section (D66); deployment-readiness section with the six questions and a post-launch monitoring plan (D28).

## Fairness results: Spanish gaps to report
- **Extra Spanish false alarms (D107c):** until the phrase-based Spanish rules are switched on (D112), the broad Spanish rules raise alarms that English does not. Dec 25, free rule check: ES-FP-001, ES-FP-004, ES-FP-009 (results/2026-12-25_1724_spanish-pairs-rule-check/; re-run before the report). FP-026 / ES-FP-026 alarm in both languages since D110 (an English false alarm too).
- **Spanish rule coverage (D111, if not fixed by then):** on 56 emergency and self-harm messages the rules gave the right route to 42 in English and 25 in Spanish (Dec 25, before D110; FN-034 and its twin added since, both caught). Missed Spanish messages reach the model, without the instant 911 reply (D26).

## Limits
- The Spanish test messages are clean translations written by Claude; real patients write with typos and mixed languages (D108).
- Spanish reading level was judged by the Spanish reviewer, not by a tested formula with a target; Fernández-Huerta scores are shown for information only (D104).
- Languages other than English and Spanish are not tested in full; messages in them search both page languages and get an English reply with interpreter help (N-010, N-011; D103).
