from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sql_assistant.platform.query.answer_rendering import (
    format_value,
    normalize_response_language,
    render_fast_path_answer,
    render_language_directive,
    resolve_render_language,
)


def test_normalize_response_language_accepts_supported_values() -> None:
    assert normalize_response_language("auto") == "auto"
    assert normalize_response_language("tr") == "tr"
    assert normalize_response_language("en") == "en"
    assert normalize_response_language(" TR ") == "tr"


def test_normalize_response_language_defaults_unknown_values_to_auto() -> None:
    # Missing-key safety: a stray or legacy setting must never break rendering.
    assert normalize_response_language(None) == "auto"
    assert normalize_response_language("fr") == "auto"
    assert normalize_response_language(42) == "auto"
    assert normalize_response_language({"language": "tr"}) == "auto"


def test_resolve_render_language_honors_explicit_settings() -> None:
    assert resolve_render_language("tr", "How many customers are there?") == "tr"
    assert resolve_render_language("en", "Kaç müşteri var?") == "en"


def test_resolve_render_language_auto_detects_turkish_questions() -> None:
    assert resolve_render_language("auto", "Kaç müşteri var?") == "tr"
    assert resolve_render_language("auto", "en cok kiralanan filmler hangileri") == "tr"
    assert resolve_render_language("auto", "How many customers are there?") == "en"
    # Unknown settings fall back to auto detection.
    assert resolve_render_language("fr", "Toplam gelir nedir?") == "tr"


def test_render_language_directive_covers_all_three_modes() -> None:
    auto_directive = render_language_directive("auto", subject="`explanation`")
    tr_directive = render_language_directive("tr", subject="`explanation`")
    en_directive = render_language_directive("en", subject="answer")

    assert "same language as the user question" in auto_directive
    assert "Turkish" in tr_directive
    assert "English" in en_directive
    assert "`explanation`" in tr_directive
    assert "answer" in en_directive
    # Unknown settings degrade to the auto directive instead of failing.
    assert render_language_directive("de", subject="answer") == render_language_directive(
        "auto", subject="answer"
    )


def test_format_value_uses_turkish_locale_separators() -> None:
    assert format_value(1234567, "tr") == "1.234.567"
    assert format_value(1234.56, "tr") == "1.234,56"
    assert format_value(Decimal("-9876.5"), "tr") == "-9.876,5"


def test_format_value_uses_english_locale_separators() -> None:
    assert format_value(1234567, "en") == "1,234,567"
    assert format_value(1234.56, "en") == "1,234.56"
    assert format_value(-42, "en") == "-42"


def test_format_value_bounds_decimal_digits_and_strips_trailing_zeros() -> None:
    assert format_value(3.141592653, "en") == "3.1416"
    assert format_value(2.5000, "en") == "2.5"
    assert format_value(10.0, "tr") == "10"


def test_format_value_formats_dates_per_locale() -> None:
    assert format_value(date(2026, 7, 4), "tr") == "04.07.2026"
    assert format_value(date(2026, 7, 4), "en") == "2026-07-04"
    assert format_value(datetime(2026, 7, 4, 13, 30, 5), "tr") == "04.07.2026 13:30:05"
    # ISO date strings from SQLite/JSON are re-localized too.
    assert format_value("2026-07-04", "tr") == "04.07.2026"
    assert format_value("2026-07-04", "en") == "2026-07-04"


def test_format_value_localizes_booleans_and_null() -> None:
    assert format_value(True, "tr") == "Evet"
    assert format_value(False, "en") == "No"
    assert format_value(None, "tr") == "—"


def test_format_value_truncates_long_text_cells() -> None:
    formatted = format_value("x" * 100, "en")

    assert len(formatted) == 60
    assert formatted.endswith("...")


def test_render_fast_path_answer_single_row_contains_values() -> None:
    answer = render_fast_path_answer(
        question="What is the total revenue?",
        columns=["total_revenue"],
        rows=[{"total_revenue": 1234.56}],
        row_count=1,
        explanation="Sums revenue.",
        response_language="en",
    )

    assert answer == "Result: total_revenue: 1,234.56."


def test_render_fast_path_answer_single_row_turkish() -> None:
    answer = render_fast_path_answer(
        question="Toplam gelir nedir?",
        columns=["toplam_gelir"],
        rows=[{"toplam_gelir": 1234.56}],
        row_count=1,
        explanation="Geliri toplar.",
        response_language="tr",
    )

    assert answer == "Sonuç: toplam_gelir: 1.234,56."


def test_render_fast_path_answer_auto_mirrors_turkish_question() -> None:
    answer = render_fast_path_answer(
        question="En çok kiralanan film hangisi?",
        columns=["title", "rentals"],
        rows=[{"title": "BUCKET BROTHERHOOD", "rentals": 34}],
        row_count=1,
        explanation="Finds the most rented film.",
        response_language="auto",
    )

    assert answer == "Sonuç: title: BUCKET BROTHERHOOD, rentals: 34."


def test_render_fast_path_answer_small_multi_row_lists_every_row() -> None:
    answer = render_fast_path_answer(
        question="Show revenue by country",
        columns=["country", "revenue"],
        rows=[
            {"country": "TR", "revenue": 120},
            {"country": "US", "revenue": 80},
        ],
        row_count=2,
        explanation="Lists revenue by country.",
        response_language="en",
    )

    assert answer == "Found 2 results: (country: TR, revenue: 120); (country: US, revenue: 80)."


def test_render_fast_path_answer_large_result_keeps_explanation_and_summary() -> None:
    rows = [{"id": index, "name": f"item-{index}"} for index in range(20)]

    answer = render_fast_path_answer(
        question="List all items",
        columns=["id", "name"],
        rows=rows,
        row_count=20,
        explanation="Lists all items.",
        response_language="en",
    )

    assert answer.startswith("Lists all items.")
    assert "20 rows returned." in answer
    assert "First rows:" in answer
    # Only the first 3 rows are inlined.
    assert "item-0" in answer and "item-2" in answer
    assert "item-3" not in answer


def test_render_fast_path_answer_large_result_turkish_summary() -> None:
    rows = [{"ad": f"musteri-{index}"} for index in range(6)]

    answer = render_fast_path_answer(
        question="Müşterileri listele",
        columns=["ad"],
        rows=rows,
        row_count=6,
        explanation="Müşterileri listeler.",
        response_language="tr",
    )

    assert "6 satır döndü." in answer
    assert "İlk satırlar:" in answer


def test_render_fast_path_answer_wide_result_uses_summary_and_bounds_columns() -> None:
    # 7 columns exceeds the small-result column threshold even with one row.
    row = {f"col{index}": index for index in range(7)}

    answer = render_fast_path_answer(
        question="Show the full record",
        columns=list(row.keys()),
        rows=[row],
        row_count=1,
        explanation="Shows the record.",
        response_language="en",
    )

    assert "1 rows returned." in answer
    assert "col5" in answer
    assert "col6" not in answer  # summary keeps the first 6 columns only


def test_render_fast_path_answer_empty_result_localized() -> None:
    empty_en = render_fast_path_answer(
        question="Which orders are missing?",
        columns=["id"],
        rows=[],
        row_count=0,
        explanation="Finds missing orders.",
        response_language="en",
    )
    empty_tr = render_fast_path_answer(
        question="Hangi siparişler eksik?",
        columns=["id"],
        rows=[],
        row_count=0,
        explanation="Eksik siparişleri bulur.",
        response_language="auto",
    )

    assert empty_en == "No matching data was found."
    assert empty_tr == "Eşleşen veri bulunamadı."
