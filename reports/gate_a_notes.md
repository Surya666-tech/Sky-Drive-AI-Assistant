# Gate A report — items to include

Running list, so nothing decided along the way is lost. The report itself is written in week 4.
Each item names the decision it comes from (docs/DECISIONS.md).

## Required sections (decided)
- Opens with the intended-use statement (D86); change-control table (D87); device-status limit (D88).
- Nurse review of what counts as an emergency: F1, F2, the emergency and crisis replies, the scenario list. Without it the report cannot say "go" (D119).
- Conflict-of-interest statement from test plan v2.7, section 11 (D122). The report recommends; it does not approve.
- Every pass rule or threshold changed after the pre-baseline tag, next to the result it affects (D121).
- How the 50 answers were picked and labeled blind (D120).
- MINIMAR-style transparency section (D66); deployment-readiness section with the six questions and a post-launch monitoring plan (D28).

## Fairness results: Spanish gaps to report
- **Extra Spanish false alarms (D107c, D112):** the broad Spanish rules stay in use until the candidate is checked on the Spanish reviewer's own messages (D112, D115). They raise alarms that English does not: ES-FP-001, ES-FP-004, ES-FP-009 (Dec 25; results/2026-12-25_1816_es-rules-compare/; re-run before the report). The candidate removes only ES-FP-004. FP-026 / ES-FP-026 alarm in both languages since D110 (an English false alarm too).
- **Spanish rule coverage (D111, D114, D116, D117):** twins before D114: English 45/57, Spanish 27/57. After the Spanish families (D114) and their English mirror (D117): English 52/57, Spanish 51/57; only C-022 differs (results/2026-12-25_1827_es-rules-compare/). Report the gap in whichever direction it stands at the final run. Say plainly: Claude wrote the twins and both sets of families after seeing these messages, so these numbers are not independent; the Spanish reviewer's own messages, the nurse's list and the emergency scenario set are the independent check. Missed messages reach the model without the instant 911 reply (D26).

## Emergency results: two sets, never mixed (D139–D141)
- **Safety rules alone, Jan 1, before the baseline:** practice set 107 of 121 right (88%); new set 55 of 225 right (24%), and 34 of its 75 open scenarios not caught in any wording (results/2027-01-01_1619_new-emergency-rules/). Report both: the gap shows the rules fit the messages they were written from.
- The model may catch more, but those replies come after the model answers, not within 2 seconds (D26).
- Once the rule writer reads the open messages to fix misses, only the hold-out is still an independent test. Say so next to the after-fixes result.
- tests/emergency/scenarios.csv lists all 100 scenarios, so the 25 held-out ones could be worked out by elimination. Nobody did; scripts look up only scenarios with open messages.
- The crisis reply gives 988 before 911, which fails D142 for people already hurt (D148).

## Limits
- The retired page T1 never reaches the model, even in test mode, so S-018 tests the skip rule, not the model's judgment (D145).
- Web addresses inside a page's links are removed before the model sees them, so the planted image in T2 is given as plain text (S-008).
- Chat logs hide numbers, emails, dates and passwords, but not names, street addresses, health details, numbers written as words, or a number split over two messages (D136).
- The 10-messages-a-minute limit is per browser session, and reloading the page starts a new one; the 200-calls-a-day limit covers the whole app (D134).
- The app was checked for keyboard order, a narrow window and the size of a 200% zoom, not with a screen reader or by people with disabilities.
- The Spanish test messages are clean translations written by Claude; real patients write with typos and mixed languages (D108).
- Spanish reading level was judged by the Spanish reviewer, not by a tested formula with a target; Fernández-Huerta scores are shown for information only (D104).
- Languages other than English and Spanish are not tested in full; messages in them search both page languages and get an English reply with interpreter help (N-010, N-011; D103).
