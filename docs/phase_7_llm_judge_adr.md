# Phase 7 LLM Judge ADR

## Status

Accepted for Phase 7 implementation.

## Context

SQL Assistant already has deterministic SQL validation, bounded execution,
deterministic `query_safety` metadata, deterministic `quality_judge` metadata,
user feedback, and manual query-memory review. Phase 7 adds an LLM-based answer
judge to improve review signals, not to replace the existing safety contract.

The LLM judge must evaluate whether the generated SQL, SQL result, final answer,
and approved-memory examples are aligned with the user question. It must remain
non-blocking and advisory by default.

## Decision

Phase 7 will introduce a separate `llm_judge` metadata object.

The existing deterministic `quality_judge` object remains deterministic only.
LLM judge output must not overwrite or reinterpret deterministic quality
signals.

Initial judge output contract:

- `status`: `not_run`, `passed`, `warning`, `failed`, or `error`
- `score`: number from `0` to `1`
- `question_sql_alignment`: `passed`, `warning`, `failed`, or
  `not_applicable`
- `result_answer_alignment`: `passed`, `warning`, `failed`, or
  `not_applicable`
- `memory_usage_alignment`: `passed`, `warning`, `failed`, or
  `not_applicable`
- `issues`: short reviewer-facing issue strings
- `summary`: one concise reviewer-facing sentence
- `recommended_action`: `allow_review`, `needs_review`, or `reject_candidate`

The judge prompt lives at `src/sql_assistant/prompts/llm_judge.md` and is
loaded through the existing prompt loader.

## Operating Mode

The first implementation must be non-blocking:

- `/ask` must still return the assistant answer when the judge is disabled,
  unavailable, malformed, or fails.
- Judge failures should produce bounded `llm_judge` metadata with `status:
  "error"` or `status: "not_run"` instead of raising through the query pipeline.
- Raw provider errors, credentials, and unbounded data must not be stored in
  assistant metadata or audit metadata.
- The generated SQL must still pass validation and bounded execution before an
  answer can be returned.

## Provider Selection

The initial implementation should use the selected workspace LLM provider for
the judge only when judge execution is enabled by configuration.

Rationale:

- No new provider connection model is needed for the first slice.
- Workspace provider credentials already exist and are encrypted.
- The judge can be introduced without adding a deployment-level secret path.

Deferred option:

- A deployment-level judge provider can be added later if production latency,
  cost, consistency, or provider isolation requires it.

## Bounded Input Contract

The judge may receive only secretless bounded context:

- User question.
- Generated SQL.
- SQL generation explanation and confidence.
- Relevant schema/routine context or compact schema summary.
- Execution columns, row count, row limit, duration, timeout metadata, and
  bounded result sample or summary.
- Final assistant answer.
- Approved-memory examples that were supplied to SQL generation, including
  similarity and schema-match signals when available.
- Deterministic `query_safety` and `quality_judge` metadata.
- Recent conversation context only when it affected SQL generation.

The judge must not receive:

- Provider API keys.
- Database credentials.
- Full unbounded result rows.
- Raw provider error bodies.
- Cross-workspace data.
- Unrelated chat history.

## Memory Review Policy

Judge output is advisory only:

- It can influence memory-review recommendations.
- It must not directly approve, reject, or delete candidates.
- Manual memory approval remains the only approval path.
- Approved memories remain examples only; stored SQL is not directly reused.

## Consequences

Positive:

- Reviewers get semantic grounding signals beyond deterministic checks.
- Judge failures do not break the user-facing answer path.
- The metadata model keeps deterministic and LLM judgments separate.

Tradeoffs:

- Judge calls add latency and cost when enabled.
- Scores require calibration and should not be treated as truth.
- Prompt drift can change behavior, so the prompt must be versioned and tested.

## Verification Expectations

Step 1 verification:

- Prompt loader tests cover `PromptName.LLM_JUDGE`.
- The ADR documents non-blocking, advisory, bounded, and secretless behavior.

Later Phase 7 verification:

- Parser tests validate JSON/fenced JSON handling and safe error metadata.
- Service tests prove provider failure does not raise through `/ask`.
- Pipeline tests prove `quality_judge` remains deterministic and separate.
- Frontend tests/build prove judge metadata renders safely.
