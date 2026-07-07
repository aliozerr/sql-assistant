"""Deterministic, value-bearing fast-path answers and response-language binding.

The default pipeline fast path used to answer with the *pre-execution*
``explanation``, which describes the query rather than the result — users saw
"the data is there but it won't tell me". This module renders a natural-language
answer that CONTAINS the actual result values, localized for Turkish or English
(locale-aware number/date formatting), and provides the response-language
directives that bind the ``explanation`` / answer to the resolved language.

Language resolution:
- Workspace setting ``auto`` mirrors the language of the user's question. For the
  deterministic renderer (which must pick a concrete template) ``auto`` is
  resolved with a light Turkish heuristic; ``tr``/``en`` are honored explicitly.
- The prompt *directive* is derived from the raw setting, so the LLM is told to
  mirror the question (auto) or use a named language (tr/en).

Formatting rules (documented so callers/tests can rely on them):
- tr: thousands ``.``, decimal ``,`` (``1.234,56``), dates ``DD.MM.YYYY``.
- en: thousands ``,``, decimal ``.`` (``1,234.56``), dates ISO ``YYYY-MM-DD``
  (unambiguous in an analytics context; en date format is unspecified in the
  brief so ISO is chosen deliberately).
- Decimals are rounded to at most 4 fractional digits with trailing zeros
  stripped; booleans render as Evet/Hayır (tr) or Yes/No (en); ``None`` → ``—``.

Renderer thresholds:
- Small result: ``row_count <= 5`` and ``columns <= 6`` -> a value-bearing
  natural-language answer stating the actual cells.
- Larger/wider result: keep the ``explanation`` and append a compact localized
  summary (total row count + first 3 rows, first 6 columns each).
- Empty result: a localized "no matching data" sentence.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from sql_assistant.platform.query.prompt_context import truncate_prompt_text

RESPONSE_LANGUAGE_AUTO = "auto"
RESPONSE_LANGUAGE_TR = "tr"
RESPONSE_LANGUAGE_EN = "en"
RESPONSE_LANGUAGE_VALUES: tuple[str, ...] = (
    RESPONSE_LANGUAGE_AUTO,
    RESPONSE_LANGUAGE_TR,
    RESPONSE_LANGUAGE_EN,
)
DEFAULT_RESPONSE_LANGUAGE = RESPONSE_LANGUAGE_AUTO

# Concrete render languages the deterministic templates support.
RENDER_LANGUAGE_TR = "tr"
RENDER_LANGUAGE_EN = "en"

SMALL_RESULT_MAX_ROWS = 5
SMALL_RESULT_MAX_COLUMNS = 6
SUMMARY_PREVIEW_ROWS = 3
SUMMARY_PREVIEW_COLUMNS = 6
CELL_TRUNCATION_LIMIT = 60

_LOCALE_SEPARATORS: dict[str, tuple[str, str]] = {
    # (thousands, decimal)
    RENDER_LANGUAGE_TR: (".", ","),
    RENDER_LANGUAGE_EN: (",", "."),
}

# Letters that essentially never occur in English but are common in Turkish.
_TURKISH_CHARS = set("çğıİöşüÇĞÖŞÜ")
# Diacritic-free fallback markers for Turkish questions.
_TURKISH_WORDS = {
    "kac",
    "kaç",
    "hangi",
    "hangisi",
    "nedir",
    "kim",
    "kimler",
    "ne",
    "icin",
    "için",
    "ile",
    "ve",
    "bu",
    "su",
    "şu",
    "cok",
    "çok",
    "az",
    "toplam",
    "ortalama",
    "goster",
    "göster",
    "listele",
    "satis",
    "satış",
    "satislar",
    "satışlar",
    "musteri",
    "müşteri",
    "adet",
    "fiyat",
    "yil",
    "yıl",
    "gelir",
    "tutar",
    "sayisi",
    "sayısı",
}
_WORD_RE = re.compile(r"[a-zâçğıiöşü]+")
_ISO_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?:[T ]([0-9:.+\-Z]+))?$")


def normalize_response_language(value: object) -> str:
    """Return a valid ``auto|tr|en`` setting, defaulting to ``auto``.

    Missing-key safe: any unknown / non-string value collapses to ``auto`` so a
    stray setting never breaks prompt rendering or answer generation.
    """

    if isinstance(value, str):
        candidate = value.strip().lower()
        if candidate in RESPONSE_LANGUAGE_VALUES:
            return candidate
    return DEFAULT_RESPONSE_LANGUAGE


def resolve_render_language(setting: object, question: str) -> str:
    """Resolve the concrete render language (``tr`` or ``en``).

    ``tr``/``en`` settings are honored verbatim; ``auto`` detects Turkish from
    the question and otherwise defaults to English.
    """

    normalized = normalize_response_language(setting)
    if normalized == RESPONSE_LANGUAGE_TR:
        return RENDER_LANGUAGE_TR
    if normalized == RESPONSE_LANGUAGE_EN:
        return RENDER_LANGUAGE_EN
    return RENDER_LANGUAGE_TR if _looks_turkish(question) else RENDER_LANGUAGE_EN


def render_language_directive(setting: object, *, subject: str) -> str:
    """Return the prompt language directive block for the given output subject.

    ``subject`` is the thing the model writes (for example ``"explanation"`` or
    ``"answer"``). The directive is derived from the raw setting: ``auto`` tells
    the model to mirror the user's question language; ``tr``/``en`` name it.
    """

    normalized = normalize_response_language(setting)
    if normalized == RESPONSE_LANGUAGE_TR:
        instruction = f"Write the {subject} in Turkish (Türkçe)."
    elif normalized == RESPONSE_LANGUAGE_EN:
        instruction = f"Write the {subject} in English."
    else:
        instruction = (
            f"Write the {subject} in the same language as the user question: if the "
            "question is Turkish answer in Turkish, if it is English answer in English."
        )
    return f"\nLanguage:\n- {instruction}\n"


def render_fast_path_answer(
    *,
    question: str,
    columns: Sequence[object],
    rows: Sequence[Mapping[str, object]],
    row_count: int,
    explanation: str,
    response_language: object = DEFAULT_RESPONSE_LANGUAGE,
) -> str:
    """Render a deterministic, value-bearing answer for a successful execution.

    The row-limit truncation caveat is intentionally NOT added here; the pipeline
    keeps applying ``_with_truncation_notice`` around this text.
    """

    language = resolve_render_language(response_language, question)
    safe_columns = [str(column) for column in columns]
    safe_rows = [row for row in rows if isinstance(row, Mapping)]

    if row_count <= 0 or not safe_rows:
        return _empty_result_answer(language)
    if row_count <= SMALL_RESULT_MAX_ROWS and len(safe_columns) <= SMALL_RESULT_MAX_COLUMNS:
        return _small_result_answer(safe_columns, safe_rows, language)
    return _large_result_answer(safe_columns, safe_rows, row_count, explanation, language)


def format_value(value: object, language: str) -> str:
    """Format a single result cell for the given render language."""

    if value is None:
        return "—"
    if isinstance(value, bool):
        if language == RENDER_LANGUAGE_TR:
            return "Evet" if value else "Hayır"
        return "Yes" if value else "No"
    if isinstance(value, int):
        return _format_integer(value, language)
    if isinstance(value, float | Decimal):
        return _format_decimal(value, language)
    if isinstance(value, datetime | date):
        return _format_temporal(value, language)
    text = _maybe_reformat_iso_date(str(value), language)
    return truncate_prompt_text(text, max_chars=CELL_TRUNCATION_LIMIT)


def _looks_turkish(text: str) -> bool:
    if any(char in _TURKISH_CHARS for char in text):
        return True
    words = set(_WORD_RE.findall(text.casefold()))
    return bool(words & _TURKISH_WORDS)


def _empty_result_answer(language: str) -> str:
    if language == RENDER_LANGUAGE_TR:
        return "Eşleşen veri bulunamadı."
    return "No matching data was found."


def _small_result_answer(
    columns: Sequence[str],
    rows: Sequence[Mapping[str, object]],
    language: str,
) -> str:
    if len(rows) == 1:
        pairs = _row_pairs(columns, rows[0], language)
        lead = "Sonuç" if language == RENDER_LANGUAGE_TR else "Result"
        return f"{lead}: {pairs}."
    segments = "; ".join(f"({_row_pairs(columns, row, language)})" for row in rows)
    if language == RENDER_LANGUAGE_TR:
        return f"{format_value(len(rows), language)} sonuç bulundu: {segments}."
    return f"Found {len(rows)} results: {segments}."


def _large_result_answer(
    columns: Sequence[str],
    rows: Sequence[Mapping[str, object]],
    row_count: int,
    explanation: str,
    language: str,
) -> str:
    preview_columns = list(columns[:SUMMARY_PREVIEW_COLUMNS])
    preview_rows = rows[:SUMMARY_PREVIEW_ROWS]
    segments = "; ".join(
        f"({_row_pairs(preview_columns, row, language)})" for row in preview_rows
    )
    count_text = format_value(row_count, language)
    if language == RENDER_LANGUAGE_TR:
        summary = f"{count_text} satır döndü. İlk satırlar: {segments}."
    else:
        summary = f"{count_text} rows returned. First rows: {segments}."
    explanation_text = explanation.strip()
    if not explanation_text:
        return summary
    return f"{explanation_text}\n\n{summary}"


def _row_pairs(columns: Sequence[str], row: Mapping[str, object], language: str) -> str:
    return ", ".join(
        f"{column}: {format_value(row.get(column), language)}" for column in columns
    )


def _format_integer(value: int, language: str) -> str:
    thousands, _ = _LOCALE_SEPARATORS[language]
    grouped = _group_thousands(str(abs(value)), thousands)
    return f"-{grouped}" if value < 0 else grouped


def _format_decimal(value: float | Decimal, language: str) -> str:
    thousands, decimal_separator = _LOCALE_SEPARATORS[language]
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return truncate_prompt_text(str(value), max_chars=CELL_TRUNCATION_LIMIT)
    sign = "-" if number < 0 else ""
    number = abs(number)
    quantized = number.quantize(Decimal("1.0000"), rounding=ROUND_HALF_UP)
    text = format(quantized, "f")
    integer_part, _, fraction_part = text.partition(".")
    fraction_part = fraction_part.rstrip("0")
    grouped = _group_thousands(integer_part, thousands)
    if fraction_part:
        return f"{sign}{grouped}{decimal_separator}{fraction_part}"
    return f"{sign}{grouped}"


def _format_temporal(value: datetime | date, language: str) -> str:
    date_format = "%d.%m.%Y" if language == RENDER_LANGUAGE_TR else "%Y-%m-%d"
    if isinstance(value, datetime) and (value.hour or value.minute or value.second):
        return value.strftime(f"{date_format} %H:%M:%S")
    return value.strftime(date_format)


def _maybe_reformat_iso_date(text: str, language: str) -> str:
    match = _ISO_DATE_RE.match(text)
    if match is None:
        return text
    year, month, day, time_part = match.groups()
    if language == RENDER_LANGUAGE_TR:
        formatted = f"{day}.{month}.{year}"
    else:
        formatted = f"{year}-{month}-{day}"
    if time_part:
        return f"{formatted} {time_part}"
    return formatted


def _group_thousands(digits: str, thousands: str) -> str:
    groups: list[str] = []
    remaining = digits
    while len(remaining) > 3:
        groups.insert(0, remaining[-3:])
        remaining = remaining[:-3]
    groups.insert(0, remaining)
    return thousands.join(groups)
