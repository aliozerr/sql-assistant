# Phase 7 Plan

This document defines the Phase 7 scope after the Phase 6 judge/feedback
foundation branch.

Phase 6 added deterministic quality metadata, chat feedback, feedback-aware
memory review recommendations, warning visibility, and SQL trace polish. It
explicitly deferred LLM-based answer judging because the judge prompt and
evaluation policy should be designed deliberately instead of added as an
automatic afterthought.

Phase 7 should add an LLM judge contract and calibration workflow while keeping
the current safety contract intact: generated SQL still goes through validation,
bounded execution, answer synthesis, and manual memory approval. The judge
should produce metadata and review signals first; it must not become an
automatic approval or blocking gate by default.

## Source Documents Reviewed

- `README.md`
- `docs/phase_4_plan.md`
- `docs/phase_4_rag_adr.md`
- `docs/phase_5_plan.md`
- `docs/phase_6_plan.md`
- `docs/backend_smoke_test.md`
- `docs/frontend_smoke_test.md`
- `docs/vanna_style_platform_plan.tex`
- Current backend/frontend state after Phase 6 quality and feedback work

The older Vanna-style plan names Phase 7 as visualization. In the current
project sequence, LLM judge was deliberately deferred from Phase 6 and should be
handled before visualization-driven answer presentation. Visualization can move
to the next phase after judge metadata and calibration are stable.

## Current Post-Phase-6 State

Implemented:

- Working `/ask` SQL loop with schema/routine context, approved-memory
  retrieval, bounded recent conversation context, SQL validation, bounded
  execution, answer synthesis, and assistant metadata.
- Deterministic `query_safety` metadata for schema/table/column reference
  checks.
- Deterministic `quality_judge` metadata with signal-based scoring.
- Chat message feedback model/API/UI for Useful, Neutral, and Not useful ratings.
- Feedback summaries in memory review.
- Feedback-aware, non-authoritative memory review recommendations.
- Manual candidate/approved/rejected memory review remains the only approval
  path.
- SQL trace shows generated SQL, memory/history/safety/quality context, and
  warning details without duplicating result tables.
- Platform-managed embedding provider support and pgvector-backed approved
  memory retrieval.

Still intentionally not implemented:

- LLM-based answer judge.
- Blocking judge gate for chat answers.
- Automatic memory approval.
- Direct SQL reuse from approved memory.
- Visualization/chart spec generation.
- MCP wrappers.

## Phase 7 Goal

Add an LLM-based answer judge as a non-blocking, calibrated quality signal.

Phase 7 should answer these questions:

1. Does the generated SQL match the user question?
2. Does the SQL result support the final assistant answer?
3. Did the assistant overstate, omit, or hallucinate details not present in the
   result?
4. Did retrieved approved memory help or risk misleading the generation?
5. Should this answer/query memory be highlighted for review before it becomes
   reusable?

The goal is not automatic approval. The goal is reliable, inspectable judge
metadata that can improve review decisions and future quality evaluation.

## Phase 7 Non-Goals

- Blocking every chat answer on judge completion.
- Automatic candidate approval or rejection based only on judge score.
- Direct SQL reuse from memory.
- Chart generation.
- Full analytics dashboard for judge metrics.
- Replacing deterministic validation, query safety, or manual review.

## Judge Operating Mode

Start with a non-blocking judge:

- `/ask` should still return an answer if judge execution fails.
- Judge failure should be recorded on a separate `llm_judge` metadata object,
  without exposing raw provider errors.
- The existing deterministic `quality_judge` object must remain deterministic
  only. Do not overwrite it or reinterpret it as a combined LLM score.
- The generated SQL must still pass read-only validation and bounded execution
  independent of the judge.
- Judge metadata should be secretless and bounded.
- Judge can be disabled by configuration if latency/cost is not acceptable.

The initial LLM judge prompt is project-authored in
`src/sql_assistant/prompts/llm_judge.md`. Treat prompt changes as contract
changes: review them deliberately, keep output schema stable, and update parser
tests when the contract changes.

## Judge Input Contract

The judge should receive only bounded, secretless context:

- User question.
- Generated SQL.
- SQL generation explanation/confidence.
- Schema summary or relevant table/column subset.
- Execution columns.
- Bounded result sample or summarized rows.
- Row count, row limit, duration, timeout metadata.
- Final assistant answer.
- Approved-memory examples retrieved and provided to SQL generation, including
  similarity scores and schema-match status.
- Deterministic `query_safety` and `quality_judge` signals.
- Recent conversation context only if it affected SQL generation.

Do not include:

- Provider API keys.
- Database credentials.
- Full unbounded result rows.
- Raw provider error bodies.
- Cross-workspace data.
- Unrelated chat history.

## Judge Output Contract

Proposed structured output for the new `llm_judge` metadata field:

```json
{
  "status": "passed",
  "score": 0.88,
  "question_sql_alignment": "passed",
  "result_answer_alignment": "passed",
  "memory_usage_alignment": "passed",
  "issues": [],
  "summary": "The SQL and answer are grounded in the result.",
  "recommended_action": "allow_review"
}
```

Allowed statuses:

- `not_run`
- `passed`
- `warning`
- `failed`
- `error`

Allowed alignment values:

- `passed`
- `warning`
- `failed`
- `not_applicable`

Recommended actions:

- `allow_review`
- `needs_review`
- `reject_candidate`

The judge action is advisory only. It must not directly update candidate status.
The `issues` array belongs to `llm_judge`; existing deterministic
`quality_judge.warnings` remains unchanged.

## Phase 7 Implementation Steps

### Step 1: Judge Prompt And ADR

Purpose:

- Lock the judge prompt and output contract before coding provider calls.

Work:

- Add a short ADR for judge operating mode, provider selection, and output
  schema.
- Add the judge prompt under `src/sql_assistant/prompts/`.
- Decide whether the judge uses the selected chat LLM provider or a
  deployment-level judge provider.
- Document cost/latency expectations and disable behavior.

Verification:

- Prompt loader tests cover the new prompt.
- ADR states that judge is non-blocking and advisory.

### Step 2: Judge Result Parser

Purpose:

- Parse judge responses safely before wiring provider calls into the pipeline.

Backend:

- Add parser and typed result model.
- Accept fenced JSON and plain JSON.
- Validate status, score range, alignment values, and recommended action.
- Convert malformed responses to non-blocking error metadata.

Tests:

- Valid judge JSON parses.
- Markdown-fenced JSON parses.
- Unknown status/action fails safely.
- Missing score or malformed JSON becomes controlled error metadata.

### Step 3: Judge Service

Purpose:

- Run the LLM judge through a narrow service boundary.

Backend:

- Render the judge prompt with bounded context.
- Call the selected provider through the existing LLM client abstraction.
- Normalize provider errors.
- Return secretless judge metadata.
- Support config-based disable/enable.

Tests:

- Provider success returns metadata.
- Provider failure does not raise through `/ask`.
- Prompt input excludes full result rows and secrets.
- Disabled judge records `not_run` metadata.

### Step 4: Pipeline Integration

Purpose:

- Add judge metadata to assistant messages and audit metadata without changing
  the answer path.

Backend:

- Run judge after answer synthesis.
- Store LLM judge metadata separately from deterministic quality details, using
  an `llm_judge` field.
- Preserve deterministic quality signals for fallback.
- Add audit fields for judge status, score, and recommended action.

Tests:

- Successful `/ask` includes judge metadata when enabled.
- Judge failure still returns the assistant answer.
- Existing deterministic-only behavior remains available.
- Deterministic `quality_judge` metadata is not overwritten by LLM judge output.

### Step 5: Memory Recommendation Integration

Purpose:

- Let judge output influence recommendations without changing candidate status.

Backend:

- Include judge score/status in memory recommendation computation.
- Negative judge output should produce `needs_review` or `reject_candidate`.
- Positive judge output can support `approve_candidate` only with successful
  validation, execution, quality signals, and positive/no-negative feedback.

Tests:

- Judge failure does not approve.
- Judge warning requires review.
- Strong judge score plus positive feedback can recommend approval.
- Recommendation remains advisory.

### Step 6: SQL Trace And Memory Review UI

Purpose:

- Make judge results understandable without cluttering chat.

Frontend:

- Show judge status/score/issues in SQL trace.
- Show judge recommendation in Memory review.
- Keep result table in assistant body and generated SQL in trace.
- Add compact warning/issue details.

Tests:

- Frontend build and tests pass.
- UI handles `not_run`, `passed`, `warning`, `failed`, and `error` metadata.

### Step 7: Evaluation And Calibration

Purpose:

- Avoid tuning judge thresholds by feel.

Work:

- Add a small local judge evaluation fixture with known good/bad examples.
- Track false positives, false negatives, and warning cases.
- Document initial score thresholds.
- Keep thresholds conservative until enough examples exist.

Verification:

```bash
uv run sql-assistant-evaluate-judge
uv run pytest
uv run ruff check src tests migrations
uv run mypy src tests
npm --prefix frontend test
npm --prefix frontend run build
```

## Recommended Commit Slices

1. `Document Phase 7 judge contract`
   - ADR and project-authored prompt contract.

2. `Add judge response parser`
   - Parser, typed model, and parser tests.

3. `Add non-blocking judge service`
   - Prompt rendering, provider call, error normalization, and tests.

4. `Integrate judge metadata into query pipeline`
   - `/ask` metadata, audit fields, and pipeline tests.

5. `Use judge signals in memory recommendations`
   - Recommendation service updates and tests.

6. `Show judge signals in frontend review surfaces`
   - SQL trace and Memory review UI.

7. `Add judge evaluation fixture and docs`
   - Calibration fixture, README/smoke docs, and Phase 7 completion notes.

## Acceptance Criteria

Phase 7 can be considered complete when:

- Judge prompt and output contract are documented.
- Judge output is parsed into validated structured metadata.
- Judge runs are optional, bounded, secretless, and non-blocking.
- `/ask` still succeeds when judge is disabled or fails.
- Assistant metadata includes judge status/score/issues when judge runs.
- Memory recommendation can use judge signals without auto-changing status.
- Frontend surfaces judge issues clearly in trace/review areas.
- Evaluation fixtures exist for judge calibration.
- Full backend and frontend verification passes.

## Risks And Decisions

- **Prompt drift:** The judge prompt should be versioned and tested because
  small wording changes can change scores.
- **False confidence:** A judge score is not truth. Keep manual review as final
  authority.
- **Latency:** Judge calls add a second LLM round trip. Keep the first
  implementation non-blocking/configurable.
- **Cost:** Judge provider choice should be explicit before enabling it in
  production.
- **Privacy:** Keep result samples bounded and secretless.
- **Automation pressure:** Do not let a high judge score bypass validation,
  bounded execution, feedback review, or manual approval.

## Deferred Beyond Phase 7

- Automatic memory approval.
- Direct SQL reuse/adaptation.
- Chart and visualization rendering.
- Production judge analytics dashboard.
- MCP wrappers.

## Closure Notes

Phase 7 implementation is now expected to close with the LLM judge still
advisory and default-disabled. The completed scope includes:

- Project-authored judge prompt and ADR.
- Strict judge response parser and non-blocking judge service.
- Pipeline metadata integration under a separate `llm_judge` object.
- Memory recommendation signals that consider LLM judge output without changing
  candidate status automatically.
- Frontend visibility for judge, safety, quality, memory, and history signals.
- Local judge evaluation fixture and README/smoke-test documentation.
- Chat result polish for wide tables and long decimal values.
- Reduced false-positive deterministic safety warnings for SELECT output aliases
  such as computed scores referenced by `ORDER BY`.

Before merging, run the full verification set listed above and manually smoke
test a long chat answer with a wide result table, SQL trace expansion, and
feedback buttons.
