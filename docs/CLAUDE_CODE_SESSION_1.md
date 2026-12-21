# Claude Code — session 1: set up the repo and the free checks

**Time:** 2–3 hours (use a long day). **Cost:** $0. This session never calls the paid API.
**Goal:** a working repo, plus scripts that check the FAQ pages and test files for free, before any model is involved.

## Before you start (about 15 minutes)
1. Install Python 3.11 or newer, Node.js 20 or newer (needed later for promptfoo), Git, and Claude Code. Sign in to Claude Code with your Claude account.
2. Create a public GitHub repo named `hospital-ai-testkit` and clone it.
3. Unzip the starter kit into the repo folder. It already has this layout:

```
hospital-ai-testkit/
  CLAUDE.md
  docs/       DECISIONS.md, SOURCES.md, test plan (Word), research brief (Word), safety_event_log_TEMPLATE.md, this file
  content/faq/  FACTS.md, PAGE_PLAN.md, en/ (32 pages)
  tests/      cases.csv, critical_cases.csv, emergency_short.csv
```

4. Safety checks before you open Claude Code:
   - Run `echo $ANTHROPIC_API_KEY` (Mac) or `echo %ANTHROPIC_API_KEY%` (Windows). It must print nothing.
   - Start Claude Code in the repo folder and type `/status`. It must show your Claude plan, not an API key.
5. Do not copy course PDFs or course notes into the repo. It is public.

## Paste this into Claude Code

```
Read CLAUDE.md and docs/DECISIONS.md first. This is session 1 of the Sky Drive Research Hospital pre-launch test kit.

Goal: set up the repo and free checks. Rules for this session:
- Do not call any paid API, and do not install promptfoo or Ragas yet.
- Ask me before deleting or moving any file I added.
- Work in small steps. After each step, tell me what changed and how to check it.

Tasks:
1. Make sure the folder layout in CLAUDE.md section 11 exists. Create any missing folders (app/, scripts/, results/, reports/, tests/emergency/, tests/holdout/). Create .gitignore (at least .env, .venv/, __pycache__/) and .env.example containing only: HOSPITAL_KIT_API_KEY=
2. Create a Python virtual environment and requirements.txt with exact pinned versions of pyyaml, textstat, pandas and pytest. Check current stable versions and do not pick any release from the last 14 days.
3. Write scripts/check_content.py. No API calls. For every page in content/faq/en/, check that:
   a. the front matter parses and has id, title, owner, review_by, version and status;
   b. every phone number is in the 555-0100 to 555-0199 range, except 911, 988 and 711;
   c. every phone number on a page appears in content/faq/FACTS.md with the same name and hours;
   d. every web address is on example.org, except 988lifeline.org;
   e. the page says the hospital is fictional;
   f. the page ID exists in content/faq/PAGE_PLAN.md;
   g. the review_by date is in the future.
   Print a clear pass/fail table, one row per page.
4. Write scripts/check_readability.py: Flesch-Kincaid grade per page, counting each list line and each table row as its own sentence. Flag pages above grade 8.
5. Write scripts/split_holdout.py for D23. With a fixed random seed:
   - move 10 of the 40 cases in tests/critical_cases.csv into tests/holdout/critical_holdout.csv;
   - copy 10 other cases from tests/cases.csv into tests/anchors.csv.
   Print only the counts and the seed, never the held-out messages. Add the seed to docs/DECISIONS.md. After this, do not open tests/holdout/ until the final Gate A run.
6. Write tests/test_content.py so that `pytest` runs both checks.
7. Create docs/STATUS.md (done / failing / next, 10 lines max).
8. Run everything, show me the results, then commit with a clear message and push.

Finish with 5 bullets: what now exists, what failed, and what I need to decide.
```

## What "done" looks like
- Folders, .gitignore, .env.example and a pinned requirements.txt are in place.
- `pytest` runs the content and readability checks and reports real problems, if any.
- tests/holdout/ and tests/anchors.csv exist, and the seed is logged in DECISIONS.md.
- docs/STATUS.md exists, and one commit is pushed.

## After the session
Paste the check results and the 5 summary bullets into the claude.ai Project chat, and I'll review them with you.
