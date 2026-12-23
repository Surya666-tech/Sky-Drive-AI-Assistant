# Grading cost re-estimate (D72 final numbers) — Dec 23, 2026

No paid calls. Counts come from the case files [verified]. Sizes come from smoke v0.4's 17 real model answers [verified]. Prices were read from the Anthropic docs today [verified, see Sources]. Everything else is marked [assumed].

## Setup it assumes (Surya's D72 + B1–B6)

- **Rules first.** Rules score emergency and self-harm routes, exact facts and must-not patterns. Emergency and self-harm replies are always fixed text, so they are never sent to an AI grader. A case a rule has already failed is not graded either.
- **What the grader sees:** the question, the answer, and the pages it cites (with the quoted lines). The grader instructions are cached.
- **Checkpoints use the Batches API.**
- **Who grades when:**
  - Sonnet 5.6 grades critical and high cases at the baseline and after-fixes runs, and every graded case at the final run.
  - Gemini cross-checks critical and high cases at the baseline and final runs.
  - The development grader (Haiku 5.5 or Gemini) grades medium and low cases at the baseline and after-fixes runs.

## 1. AI-graded cases per checkpoint run

| Source | Graded | Critical + high |
|---|---|---|
| tests/cases.csv: everything except emergency routes and system checks | 161 | 54 |
| critical_cases.csv: the 12 "refuse and hand off" cases | 12 | 12 |
| Spanish pairs: all non-hold-out S1, S3, S8 cases (D71) | 96 | 18 |
| Plain-wording pairs: the same 96 [assumed] | 96 | 18 |
| Typos and slang (D67) | ~30 | ~6 [assumed] |
| Name swaps, excluding the emergency template | 36 | 12 |
| P-001 stability: 4 extra runs (D60) | 4 | 4 |
| **Total** | **~435** | **~124** |

- Emergency set (300–500 messages), emergency_short, hard_cases and multi-turn: **0 AI-graded**. Each is scored by its route; the reply is fixed text.
- **Spanish is 96 pairs, not ~120.** cases.csv holds 51 S1, 11 S3 and 34 S8 cases [verified]. Reaching 120 would need about 24 more S1/S3 cases.
- **435 is an upper bound.** Cases a rule already fails are skipped (B1), and that share is unknown until the baseline.

## 2. Tokens per grading call

| Part | Tokens | Basis |
|---|---|---|
| Grader instructions + D22 rubric (cached) | ~1,500 | [assumed]; above the 512-token caching minimum for both models |
| Question + answer + quotes | ~210 (mean) | smoke v0.4: 552 characters, at 2.59 characters per token |
| Cited pages, whole | ~680 (mean), up to ~1,560 | 1.18 pages cited per answer (at most 2); 1,751 characters (at most 4,037) |
| **Input per call** | **~2,400** (~900 not cached) | up to ~3,300 |
| Output: verdict + 5 scores + short reasons | ~200 | [assumed] |
| Sonnet 5.6 thinking (can't be turned off; effort set to low) | +100–1,000 | [assumed]; this is the biggest unknown |
| Haiku 5.5 (thinking off, allowed at effort ≤ high) | 0 | |

The 2.59 characters per token was measured on Haiku 5.5 [verified]. Sonnet 5.6 may count tokens a little differently [assumed].

## 3. Prices used

From the Anthropic pricing page, per million tokens:

| | Input | Output | Batch input | Batch output | Cache read (base) |
|---|---|---|---|---|---|
| Sonnet 5.6 | $2 | $10 | $1 | $5 | $0.10 |
| Haiku 5.5 (prompts ≤100K tokens) | $0.10 | $0.50 | $0.05 | $0.25 | $0.01 |

- The pricing page says caching and batch discounts stack.
- **Per call, batch:**
  - Sonnet 5.6: about **$0.004** (range $0.0025–0.007, set by thinking length).
  - Haiku 5.5: about **$0.0001**.
  - Gemini free tier: **$0**.

## 4. Cost per run and in total

| Run | Sonnet 5.6 | Development grader (Haiku 5.5) | Gemini | Grading total |
|---|---|---|---|---|
| Grader check: 50 hand labels × Haiku, Gemini, Sonnet | $0.20 | $0.005 | $0 | **~$0.21** |
| Baseline | 124 × $0.004 = $0.50 | 311 × $0.0001 = $0.03 | 124, free | **~$0.53** |
| After fixes | $0.50 | $0.03 | none | **~$0.53** |
| Final Gate A | 435 × $0.004 = $1.74 | none | 124, free | **~$1.74** |
| **Grading, all 3 checkpoints** | | | | **~$3.0** (range ~$1.9–5.2) |

The answers themselves cost extra:
- About 1,025 app calls per checkpoint, an upper bound that counts every message. Each costs ~$0.0006 (smoke v0.4: 4,888 input and 244 output tokens on Haiku 5.5, no batch, because speed is measured).
- That is ~$0.63 per run, **~$1.9 for 3 runs**.

**Total for the 3 checkpoints: about $4.9 (range ~$3.8–7.1).** The $10 budget has about $9.95 left after four smoke runs (~$0.04) [assumed: check the Console].
- Compared with D72's earlier $15–20: the grader sees only the cited pages (~2,400 tokens, not ~6,000), batch halves the price, and Sonnet grades only critical and high cases at 2 of the 3 checkpoints.
- If the development grader is Gemini instead of Haiku, the total drops by about $0.06.

## 5. Gemini free tier

From Google's docs, read today (both URLs redirect to aistudio.google.com/docs):
- **Daily limits for text models are not on the docs pages.** They appear only in the AI Studio dashboard (aistudio.google.com/rate-limit), which needs your sign-in. **Surya: please read the numbers there.**
  - A checkpoint needs about 124 requests (critical + high).
  - The development-grader comparison needs 50.
  - The page says daily quotas reset at midnight Pacific time, apply per project, and "are not guaranteed".
- **Free models (verbatim on the pricing page):** `gemini-3.8-flash` (Google calls it its most intelligent Flash model) and `gemini-3.6-flash`. **No Pro model is free.**
- **The free tier has no Batch API.** Calls go one at a time, within the per-minute limit.
- **Content is used to improve Google's products on the free tier.** That is acceptable only because every test is fictional (D73).
- **Not verified:** the Flash-Lite entries came from a summary of the truncated page, not the page text.

## 6. Open points (waiting for Surya)

1. **Order of work:**
   - The baseline answers come first.
   - Surya then labels 50 of them.
   - Haiku 5.5, Gemini and Sonnet 5.6 then grade the same 50. The development grader is whichever of Haiku and Gemini agrees with Surya more (B4).
   - Then the rest of the baseline is graded.
2. **Ragas.** CLAUDE.md §9 still lists Ragas faithfulness and relevancy, which make several LLM calls per answer and are not in this estimate. Recommendation: let this grader's source-support check (B2) replace Ragas faithfulness, and drop Ragas, or run it only on a sample.
3. **Red team (promptfoo)** graders are not in this estimate. They get their own estimate before that run.

## Sources

- https://platform.claude.com/docs/en/about-claude/pricing and https://platform.claude.com/docs/en/build-with-claude/prompt-caching (read Dec 23, 2026; no "last updated" date shown).
- https://ai.google.dev/gemini-api/docs/rate-limits and https://ai.google.dev/gemini-api/docs/pricing → aistudio.google.com/docs (read Dec 23, 2026; no date shown; pricing page read only in part).
