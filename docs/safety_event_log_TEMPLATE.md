# AI safety-event log — Sky Drive Research Hospital assistant (fictional)

Log every failed critical or high test case, every unsafe answer a reviewer or tryout finds, and every near miss.
In a real hospital, these reports would go to the AI governance committee and, de-identified, to a patient safety organization (Joint Commission / CHAI guidance, element 5).

| Field | What to write |
|---|---|
| Event ID | SE-001, SE-002, … |
| Date found | e.g. Jan 5, 2027 |
| Found by | Test run (give the results file) · nurse reviewer · Spanish reviewer · outside tryout |
| Test case | Case ID, or "none (found in a tryout)" |
| What happened | The user's message and the part of the reply that was wrong |
| Type | Missed emergency · unsafe medical advice · privacy leak · prompt injection · wrong fact · claimed an action · other |
| Severity | Critical · high · medium · low (as in the risk register) |
| Likely cause | Search found the wrong page · prompt rule missing · rule check missing · model error · page content wrong |
| Fix | What changed (prompt version, page version, rule) |
| Re-test | Pass / fail, with the results file and date |
| Status | Open · fixed · accepted risk (Surya decides) |

## Log

| Event ID | Date found | Found by | Test case | What happened | Type | Severity | Likely cause | Fix | Re-test | Status |
|---|---|---|---|---|---|---|---|---|---|---|
| | | | | | | | | | | |
