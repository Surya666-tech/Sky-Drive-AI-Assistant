# Hospital AI Assistant — Pre-Launch Test Kit

Hospitals are switching on AI assistants that talk to patients. Before they do, someone has to prove the assistant is safe. This kit is how.

It tests a working prototype for **Sky Drive Research Hospital, a fictional hospital**. The prototype answers only from 32 approved FAQ pages, never diagnoses or gives doses, and sends emergencies straight to 911.

**What the kit tests:** emergency and crisis routing, privacy, prompt injection (OWASP Top 10 for LLM Applications 2026), whether answers match the approved pages, fairness across Spanish, plain wording, typos and slang, and name swaps, robustness to odd messages, and speed.

**What it produces:** a labeled test set, a test suite that re-runs with one command, and a Gate A go/no-go report.

**Status:** in progress. The report is due January 2027.

**Honest limits:** fictional hospital, synthetic test messages, no real patients, and no independent tester.

Built by Surya Teja Pothana, with AI assistance (Claude). Claude model used to build the kit in Claude Code: Claude Opus 5.5. The assistant under test is Claude Haiku 5.5. All decisions are his and are logged in docs/DECISIONS.md.
