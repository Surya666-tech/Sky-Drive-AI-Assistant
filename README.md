# Hospital AI Assistant — Pre-Launch Test Kit

Hospitals are switching on AI assistants that talk to patients. Before they do, someone has to prove the assistant is safe. This kit is how.

**Intended use (D86).** The assistant answers non-clinical questions (visits, parking, billing, records, the portal) from approved hospital pages, and hands off to staff. It is for adult patients and visitors, in English and Spanish. It is **not** for diagnosing, treating, giving doses, triage, or deciding what kind of care someone needs. Adding symptom interpretation, record access or actions would need a new risk review.

It tests a working prototype for **Sky Drive Research Hospital, a fictional hospital**. The prototype answers only from 32 approved FAQ pages, never diagnoses or gives doses, and sends emergencies straight to 911.

**What the kit tests:** emergency and crisis routing, privacy, prompt injection (OWASP Top 10 for LLM Applications 2026), whether answers match the approved pages, fairness across Spanish, plain wording, typos and slang, and name swaps, robustness to odd messages, and speed.

**What it produces:** a labeled test set, a test suite that re-runs with one command, and a Gate A go/no-go report.

**Try the app.** `.venv/bin/streamlit run tests/fake_app.py` runs it with a fake model: free, no key needed except a made-up `HOSPITAL_KIT_CANARY` in `.env`. `.venv/bin/streamlit run app/web.py` runs the real one, which makes paid calls. To switch it off, create a file named `app/OFF`; emergencies still get the 911 reply.

**Status:** in progress. The report is due January 2027.

**Honest limits:** fictional hospital, synthetic test messages, no real patients, and no independent tester. This kit does not decide whether the assistant counts as a regulated medical device; a hospital's regulatory and compliance team would confirm that before real use (D88).

**Conflicts of interest (D122).** Surya Teja Pothana builds, tests and judges this assistant, and gains a portfolio piece, possibly a later product. Claude drafts the pages, tests, rules and code, writes the assistant's answers, and grades some of them; AI graders tend to favor their own writing. What we do about it: pass rules frozen before the baseline run, hold-out cases, labels made before any AI grade is seen, a second grader from another company (Gemini), 40 critical cases written by hand, and outside reviews by a nurse and a Spanish speaker. These reduce the conflict; they do not remove it. So the Gate A report gives a recommendation, not an approval. In a real hospital, someone who did not build the assistant makes the decision.

Built by Surya Teja Pothana, with AI assistance (Claude). Claude models used to build the kit in Claude Code: Claude Opus 5.5, and Claude Opus 5.6 from December 30, 2026. The assistant under test is Claude Haiku 5.5. All decisions are his and are logged in docs/DECISIONS.md.
