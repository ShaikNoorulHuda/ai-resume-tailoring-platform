from datetime import datetime, timedelta, timezone

from app.core.admin_analytics import (
    bucket_size_days,
    rate_series,
    since_for_window,
    sum_meta_field,
    time_series,
    top_n_by_meta_field,
)

NOW = datetime(2026, 9, 12, 12, 0, 0, tzinfo=timezone.utc)


def test_since_for_window_subtracts_days():
    assert since_for_window(7, NOW) == NOW - timedelta(days=7)


def test_bucket_size_days_is_daily_for_7_and_30():
    assert bucket_size_days(7) == 1
    assert bucket_size_days(30) == 1


def test_bucket_size_days_is_weekly_for_90():
    assert bucket_size_days(90) == 7


def test_time_series_counts_per_day_bucket():
    since = since_for_window(7, NOW)
    timestamps = [since + timedelta(hours=1), since + timedelta(hours=2), since + timedelta(days=1, hours=3)]
    points = time_series(timestamps, 7, NOW)
    assert len(points) == 8  # since.date() through NOW.date() inclusive, 8 calendar days
    assert points[0]["date"] == since.date().isoformat()
    assert points[0]["value"] == 2
    assert points[1]["value"] == 1
    assert points[2]["value"] == 0  # zero-filled, not skipped


def test_time_series_empty_window_still_returns_zero_filled_points():
    points = time_series([], 7, NOW)
    assert len(points) == 8
    assert all(p["value"] == 0 for p in points)


def test_time_series_weekly_buckets_for_90_day_window():
    since = since_for_window(90, NOW)
    timestamps = [since + timedelta(hours=1), since + timedelta(days=6, hours=1)]  # same weekly bucket
    points = time_series(timestamps, 90, NOW)
    assert points[0]["value"] == 2
    # 90 days / 7-day buckets = 13 buckets (ceil), not 90 daily points
    assert len(points) < 20


def test_rate_series_computes_failure_over_total_per_bucket():
    since = since_for_window(7, NOW)
    totals = [since + timedelta(hours=1), since + timedelta(hours=2), since + timedelta(hours=3)]
    failures = [since + timedelta(hours=1)]
    points = rate_series(totals, failures, 7, NOW)
    assert points[0]["value"] == round(1 / 3, 4)


def test_rate_series_zero_total_in_bucket_reports_zero_not_divide_error():
    points = rate_series([], [], 7, NOW)
    assert all(p["value"] == 0.0 for p in points)


def test_top_n_by_meta_field_counts_case_insensitively():
    metas = [{"query": "Data Scientist"}, {"query": "data scientist"}, {"query": "ML Engineer"}]
    result = top_n_by_meta_field(metas, "query")
    assert result[0] == {"label": "data scientist", "value": 2}
    assert result[1] == {"label": "ml engineer", "value": 1}


def test_top_n_by_meta_field_skips_missing_and_blank_values():
    metas = [{"query": "x"}, {}, None, {"query": ""}, {"query": "  "}]
    result = top_n_by_meta_field(metas, "query")
    assert result == [{"label": "x", "value": 1}]


def test_top_n_by_meta_field_respects_n_limit():
    metas = [{"query": f"role-{i}"} for i in range(15)]
    result = top_n_by_meta_field(metas, "query", n=10)
    assert len(result) == 10


def test_sum_meta_field_adds_numeric_values():
    metas = [{"result_count": 5}, {"result_count": 3}, {"result_count": 0}]
    assert sum_meta_field(metas, "result_count") == 8


def test_sum_meta_field_skips_missing_and_non_numeric():
    metas = [{"result_count": 5}, {}, None, {"result_count": "oops"}]
    assert sum_meta_field(metas, "result_count") == 5
