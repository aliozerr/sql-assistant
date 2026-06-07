# Phase 9 Plan: LLM-Guided Visualization

Phase 9 adds safe, modern visualizations for query results without allowing the
model to generate executable UI code.

## Goal

Turn suitable query results into charts by combining deterministic result
profiling with a bounded LLM visualization planner.

The backend owns the contract. The frontend renders only validated chart specs.
If profiling, planning, parsing, or validation fails, chat still returns the
normal answer and table.

## Library Decision

Use `recharts` for the first frontend renderer slice.

Why:

- It is React-native and fits the current Vite/React frontend.
- It supports responsive modern chart primitives without executing arbitrary
  model-generated code.
- It can render from our own allowlisted backend spec instead of accepting raw
  Vega/HTML/JavaScript from the model.
- It keeps the initial dependency smaller and easier to review than a full
  dashboarding stack.

## Deterministic Data Contract

The query execution layer returns bounded `columns` and `rows`. Phase 9 adds a
result profiler that converts those rows into one stable, JSON-safe profile
before any LLM planner call.

Profiler output must always include:

- `row_count`: total bounded rows available to the profiler.
- `sample_row_limit`: the maximum number of rows included in planner context.
- `columns`: one profile per bounded column.
- `sample_rows`: rows normalized to the profiled column set.
- `suggestions`: advisory data-shape hints for the LLM planner.
- `warnings`: bounds or data-shape notes.

Column profiles include:

- name
- inferred type: `quantitative`, `temporal`, `nominal`, `boolean`, or `unknown`
- null count
- distinct count within the bounded rows
- numeric min/max when applicable
- sample values

The profiler is the only source of data shape context for the planner. It does
not choose the final chart type. It also applies hard bounds:

- maximum sampled rows
- maximum profiled columns
- maximum text length for labels and samples
- maximum category candidates

## Planner Contract

The LLM visualization planner receives:

- user question
- generated SQL summary
- deterministic result profile
- bounded sample rows
- allowed chart types

It must return only JSON with one of these statuses:

- `chart`
- `table_only`
- `not_applicable`
- `error`

Allowed initial chart types for `chart` status:

- `metric`
- `bar`
- `line`
- `pie`
- `donut`
- `histogram`

For non-chart statuses, the backend uses `table` as the fallback chart type.

The planner may never return HTML, JavaScript, CSS, SVG, SQL, or arbitrary
rendering instructions.

## Acceptance Criteria

- Result profiling is deterministic and unit-tested without provider calls.
- Planner input uses the profiler contract, not raw unbounded query rows.
- Invalid planner output cannot break chat responses.
- Backend validation happens before frontend rendering.
- Frontend renders only allowlisted chart specs through `recharts`.
- Chart type selection comes from the LLM planner, not from deterministic
  fallback heuristics.
- Table fallback works for wide, unsupported, empty, or low-confidence results.

## Suggested Slices

1. Add the prompt contract and deterministic result profiler.
2. Add chart spec schemas and parser validation.
3. Add planner service with safe fallback metadata.
4. Attach visualization metadata to the ask pipeline.
5. Add the `recharts` renderer and Chart/Table switcher.
6. Update smoke docs and run full backend/frontend verification.
