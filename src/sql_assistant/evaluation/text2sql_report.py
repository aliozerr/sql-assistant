"""Human- and machine-readable reports for the text-to-SQL benchmark.

Beyond the aggregate accuracy numbers, the report has to *prove* what happened:
for each case it shows the question, the ground-truth (canonical) SQL and its
result next to the model's SQL and its result, whether they matched, and how the
two queries compare on efficiency (time / plan cost / buffers / peak memory).
Failures are surfaced first so "where it did badly" is as visible as "where it
did well", and a comparison table ranks several models side by side.
"""

from __future__ import annotations

import csv
import io
import math
from collections.abc import Sequence
from statistics import median

from sql_assistant.evaluation.dataset import Difficulty
from sql_assistant.evaluation.query_profile import QueryProfile
from sql_assistant.evaluation.text2sql_runner import CaseAttempt, CaseResult, EvaluationResults

_PREVIEW_CELL_CHARS = 40


def _rate(items: Sequence[bool]) -> float:
    return sum(1 for item in items if item) / len(items) if items else 0.0


def _wilson_interval(successes: int, total: int) -> tuple[float, float]:
    """Return a 95% Wilson score interval for a binomial success rate."""

    if total <= 0:
        return (0.0, 0.0)
    z = 1.96
    proportion = successes / total
    denominator = 1 + (z * z / total)
    center = (proportion + (z * z / (2 * total))) / denominator
    margin = (
        z
        * math.sqrt(
            (proportion * (1 - proportion) / total)
            + (z * z / (4 * total * total))
        )
        / denominator
    )
    return (max(0.0, center - margin), min(1.0, center + margin))


def build_evaluation_manifest(results: EvaluationResults) -> dict[str, object]:
    """Return the secretless configuration and provenance for one benchmark run."""

    return {
        "dataset_schema": results.dataset_schema,
        "dataset_hash": results.dataset_hash,
        "dataset_schema_hash": results.dataset_schema_hash,
        "database_schema_hash": results.database_schema_hash,
        "dialect": results.dialect,
        "provider_type": results.provider_type,
        "provider_endpoint": results.provider_endpoint,
        "provider_connection_id": results.provider_connection_id,
        "database_connection_id": results.database_connection_id,
        "model": results.model,
        "repeats": results.repeats,
        "memory_mode": results.memory_mode,
        "memory_corpus_hash": results.memory_corpus_hash,
        "prompt_hash": results.prompt_hash,
        "source_revision": results.source_revision,
        "started_at": results.started_at,
        "generation_config": results.generation_config,
    }


def _accuracy_by_difficulty(results: EvaluationResults) -> dict[Difficulty, float]:
    by_difficulty: dict[Difficulty, float] = {}
    for difficulty in Difficulty:
        tier = [case for case in results.cases if case.difficulty is difficulty]
        if tier:
            by_difficulty[difficulty] = _rate([case.passed for case in tier])
    return by_difficulty


def _median_int(values: Sequence[int]) -> int | None:
    return int(median(values)) if values else None


def _format_bytes(value: int | None) -> str:
    if value is None:
        return "—"
    if value >= 1_048_576:
        return f"{value / 1_048_576:.1f}MB"
    if value >= 1024:
        return f"{value / 1024:.0f}KB"
    return f"{value}B"


def _format_profile(profile: QueryProfile | None) -> str:
    """Compact one-line efficiency summary, or a dash when unavailable."""

    if profile is None or profile.execution_ms is None:
        return "—"
    parts = [f"{profile.execution_ms:.1f}ms"]
    if profile.total_cost is not None:
        parts.append(f"cost {profile.total_cost:.0f}")
    if profile.buffer_bytes is not None:
        parts.append(f"{_format_bytes(profile.buffer_bytes)} I/O")
    if profile.peak_memory_kb is not None:
        parts.append(f"{profile.peak_memory_kb}KB mem")
    return " · ".join(parts)


def _truncate(value: object) -> str:
    text = "" if value is None else str(value)
    text = text.replace("\n", " ").replace("|", "\\|")
    return text if len(text) <= _PREVIEW_CELL_CHARS else text[: _PREVIEW_CELL_CHARS - 1] + "…"


def _rows_table(rows: Sequence[dict[str, object]]) -> str:
    """Render a small result preview as a GitHub-flavoured Markdown table."""

    if not rows:
        return "_(no rows)_"
    columns = list(rows[0].keys())
    header = "| " + " | ".join(columns) + " |"
    divider = "| " + " | ".join("---" for _ in columns) + " |"
    body = [
        "| " + " | ".join(_truncate(row.get(column)) for column in columns) + " |"
        for row in rows
    ]
    return "\n".join([header, divider, *body])


def _case_status_icon(case: CaseResult) -> str:
    return "✅" if case.passed else "❌"


def _row_count_label(value: int | None) -> str:
    return str(value) if value is not None else "?"


def render_case_proof(case: CaseResult) -> str:
    """Side-by-side proof block for one case (gold vs. model SQL and results)."""

    attempt = case.representative_attempt
    lines = [
        f"### {_case_status_icon(case)} `{case.case_id}` — {case.question}",
        "",
        f"- **Difficulty:** {case.difficulty.value} · **Pass rate:** "
        f"{case.pass_rate:.0%} ({len(case.attempts)} runs) · **Tags:** "
        f"{', '.join(case.tags) if case.tags else '—'}",
    ]
    if attempt is not None:
        lines.append(f"- **Outcome:** {attempt.outcome.value} — {attempt.detail}")
        lines.append(
            "- **Efficiency (model vs gold):** "
            f"{_format_profile(attempt.model_profile)}  **vs**  "
            f"{_format_profile(attempt.gold_profile)}"
        )
    lines += ["", "**Gold SQL**", "```sql", case.canonical_sql.strip(), "```"]
    if attempt is None:
        return "\n".join([*lines, ""])
    lines += [
        "",
        "**Model SQL**",
        "```sql",
        (attempt.generated_sql or "").strip() or "-- (model produced no SQL)",
        "```",
        "",
        f"**Gold result** ({_row_count_label(attempt.gold_row_count)} rows)",
        _rows_table(list(attempt.gold_result_preview)),
        "",
        f"**Model result** ({_row_count_label(attempt.model_row_count)} rows)",
        _rows_table(list(attempt.model_result_preview)),
        "",
    ]
    return "\n".join(lines)


def render_markdown_report(results: EvaluationResults, *, max_passes_shown: int = 8) -> str:
    """Full proof report: summary, then failures, then a sample of passes."""

    cases = results.cases
    accuracy = _rate([case.passed for case in cases])
    by_difficulty = _accuracy_by_difficulty(results)
    latencies = [case.median_latency_ms for case in cases]
    failures = [case for case in cases if not case.passed]
    passes = [case for case in cases if case.passed]
    attempts = [attempt for case in cases for attempt in case.attempts]
    passed_attempts = sum(1 for attempt in attempts if attempt.passed)
    attempt_accuracy = passed_attempts / len(attempts) if attempts else 0.0
    interval_low, interval_high = _wilson_interval(passed_attempts, len(attempts))

    tier = " · ".join(f"{d.value} {by_difficulty[d]:.0%}" for d in Difficulty if d in by_difficulty)
    head = [
        f"# Text-to-SQL Benchmark — {results.model or '(model)'} on {results.dataset_schema}",
        "",
        f"Provider `{results.provider_type}` · dialect `{results.dialect}` · "
        f"{results.repeats} run(s)/case · memory `{results.memory_mode}`",
        "",
        "## Summary",
        "",
        f"- **Cases:** {len(cases)} · **Execution accuracy:** {accuracy:.1%}",
        f"- **Attempt accuracy:** {attempt_accuracy:.1%} "
        f"(95% CI {interval_low:.1%}–{interval_high:.1%})",
        f"- **By difficulty:** {tier or '—'}",
        f"- **Median latency:** {_median_int(latencies) or 0} ms · "
        f"**Failures:** {len(failures)}",
        _efficiency_summary_line(cases),
        f"- **Provenance:** dataset `{results.dataset_hash or 'unknown'}` · "
        f"schema `{results.database_schema_hash or 'unknown'}` · "
        f"prompt `{results.prompt_hash or 'unknown'}`",
        "",
        f"## Failures ({len(failures)})",
        "",
    ]
    body = [render_case_proof(case) for case in failures] or ["_None — every case passed._", ""]
    pass_head = [f"## Passes (showing {min(len(passes), max_passes_shown)} of {len(passes)})", ""]
    pass_body = [render_case_proof(case) for case in passes[:max_passes_shown]]
    return "\n".join([*head, *body, *pass_head, *pass_body])


def _efficiency_summary_line(cases: Sequence[CaseResult]) -> str:
    ratios: list[float] = []
    for case in cases:
        attempt = case.representative_attempt
        if attempt is None or attempt.model_profile is None or attempt.gold_profile is None:
            continue
        model_ms = attempt.model_profile.execution_ms
        gold_ms = attempt.gold_profile.execution_ms
        if model_ms and gold_ms and gold_ms > 0:
            ratios.append(model_ms / gold_ms)
    if not ratios:
        return "- **Efficiency:** no PostgreSQL plan data (dialect without EXPLAIN accounting)."
    return (
        f"- **Efficiency:** median model/gold execution-time ratio "
        f"{median(ratios):.2f}× over {len(ratios)} profiled case(s) "
        f"(1.0× = as fast as the hand-written SQL)."
    )


def _attempt_csv_fields(attempt: CaseAttempt | None) -> dict[str, object]:
    if attempt is None:
        return {}
    model, gold = attempt.model_profile, attempt.gold_profile
    return {
        "outcome": attempt.outcome.value,
        "reason": attempt.detail,
        "latency_ms": attempt.latency_ms,
        "model_exec_ms": model.execution_ms if model else attempt.execution_ms,
        "gold_exec_ms": gold.execution_ms if gold else attempt.gold_execution_ms,
        "model_rows": attempt.model_row_count,
        "gold_rows": attempt.gold_row_count,
        "model_cost": model.total_cost if model else None,
        "gold_cost": gold.total_cost if gold else None,
        "model_buffer_bytes": model.buffer_bytes if model else None,
        "gold_buffer_bytes": gold.buffer_bytes if gold else None,
        "model_peak_kb": model.peak_memory_kb if model else None,
        "gold_peak_kb": gold.peak_memory_kb if gold else None,
    }


CSV_COLUMNS = [
    "model",
    "dataset",
    "case_id",
    "difficulty",
    "tags",
    "passed",
    "pass_rate",
    "outcome",
    "reason",
    "latency_ms",
    "model_exec_ms",
    "gold_exec_ms",
    "model_rows",
    "gold_rows",
    "model_cost",
    "gold_cost",
    "model_buffer_bytes",
    "gold_buffer_bytes",
    "model_peak_kb",
    "gold_peak_kb",
]


def render_csv_report(results: EvaluationResults) -> str:
    """One CSV row per case with accuracy + efficiency fields."""

    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=CSV_COLUMNS, extrasaction="ignore")
    writer.writeheader()
    for case in results.cases:
        row: dict[str, object] = {
            "model": results.model,
            "dataset": results.dataset_schema,
            "case_id": case.case_id,
            "difficulty": case.difficulty.value,
            "tags": "|".join(case.tags),
            "passed": case.passed,
            "pass_rate": f"{case.pass_rate:.3f}",
        }
        row.update(_attempt_csv_fields(case.representative_attempt))
        writer.writerow(row)
    return buffer.getvalue()


def _tier_pct(by_difficulty: dict[Difficulty, float], difficulty: Difficulty) -> str:
    return f"{by_difficulty[difficulty]:.0%}" if difficulty in by_difficulty else "—"


def render_model_comparison(runs: Sequence[EvaluationResults]) -> str:
    """Markdown table ranking several model runs on the same dataset."""

    if not runs:
        return "_No runs to compare._"
    baseline_manifest = _comparison_manifest(runs[0])
    incompatible = [run.model for run in runs[1:] if _comparison_manifest(run) != baseline_manifest]
    if incompatible:
        raise ValueError(
            "Cannot compare runs with incompatible dataset, schema, prompt, memory, "
            f"or generation manifests: {', '.join(incompatible)}"
        )
    header = (
        "| Model | Provider | Case accuracy | Attempt accuracy (95% CI) | Easy | Medium | Hard | "
        "Median latency | Median model/gold |"
    )
    divider = "|---|---|---|---|---|---|---|---|---|"
    lines = [f"# Model comparison — {runs[0].dataset_schema}", "", header, divider]
    for run in sorted(runs, key=lambda r: _rate([c.passed for c in r.cases]), reverse=True):
        by_difficulty = _accuracy_by_difficulty(run)
        accuracy = _rate([case.passed for case in run.cases])
        attempts = [attempt for case in run.cases for attempt in case.attempts]
        passed_attempts = sum(1 for attempt in attempts if attempt.passed)
        attempt_accuracy = passed_attempts / len(attempts) if attempts else 0.0
        interval_low, interval_high = _wilson_interval(passed_attempts, len(attempts))
        latency = _median_int([case.median_latency_ms for case in run.cases]) or 0
        ratios = [
            a.model_profile.execution_ms / a.gold_profile.execution_ms
            for a in (case.representative_attempt for case in run.cases)
            if a and a.model_profile and a.gold_profile
            and a.model_profile.execution_ms and a.gold_profile.execution_ms
        ]
        ratio = f"{median(ratios):.2f}×" if ratios else "—"
        lines.append(
            f"| {run.model or '—'} | {run.provider_type} | {accuracy:.1%} | "
            f"{attempt_accuracy:.1%} ({interval_low:.1%}–{interval_high:.1%}) | "
            f"{_tier_pct(by_difficulty, Difficulty.EASY)} | "
            f"{_tier_pct(by_difficulty, Difficulty.MEDIUM)} | "
            f"{_tier_pct(by_difficulty, Difficulty.HARD)} | "
            f"{latency} ms | {ratio} |"
        )
    baseline = runs[0]
    lines.extend(["", f"## Paired case deltas vs {baseline.model or 'baseline'}", ""])
    baseline_by_id = {case.case_id: case for case in baseline.cases}
    for run in runs[1:]:
        improved = regressed = tied = 0
        for case in run.cases:
            baseline_case = baseline_by_id.get(case.case_id)
            if baseline_case is None or baseline_case.passed == case.passed:
                tied += 1
            elif case.passed:
                improved += 1
            else:
                regressed += 1
        lines.append(
            f"- **{run.model or 'model'}:** +{improved} improved · "
            f"-{regressed} regressed · {tied} tied"
        )
    return "\n".join(lines)


def _comparison_manifest(results: EvaluationResults) -> tuple[object, ...]:
    """Return fields that must match for a valid cross-model comparison."""

    return (
        results.dataset_schema,
        results.dataset_hash,
        results.dataset_schema_hash,
        results.database_schema_hash,
        results.database_connection_id,
        results.dialect,
        results.repeats,
        results.memory_mode,
        results.memory_corpus_hash,
        results.prompt_hash,
        results.source_revision,
        tuple(sorted(results.generation_config.items())),
        tuple(case.case_id for case in results.cases),
    )
