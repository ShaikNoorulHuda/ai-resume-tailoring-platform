"""Shared time-bucketing and JSON-meta aggregation helpers for the admin
observability routes (GET /api/admin/overview and /analytics). Kept
separate from the routes themselves so this logic has one tested home
instead of two copies — see
docs/superpowers/specs/2026-09-12-phase5-admin-observability-design.md.

Pure functions only, no DB access — callers fetch rows/timestamps/meta
dicts from the DB first and pass the results in here.

JSON-field aggregation (top-N labels, summed counts) is done in Python
after fetching a window's rows, not in SQL — the `meta` column is a JSON
blob and SQLite/Postgres don't share a portable way to aggregate inside
it, same reasoning as job_dedup.py's existing JSON-backed counts.
"""
from collections import Counter
from datetime import date, datetime, timedelta


def since_for_window(window_days: int, now: datetime) -> datetime:
    """Start of the window: `now` minus `window_days` days."""
    return now - timedelta(days=window_days)


def bucket_size_days(window_days: int) -> int:
    """1-day buckets for 7/30-day windows, 7-day (weekly) buckets for the
    90-day window — a 90-day daily series is 90 mostly-noise points on a
    chart this size."""
    return 7 if window_days == 90 else 1


def _bucket_start(dt: datetime, since: datetime, bucket_days: int) -> date:
    """Floors `dt` to the start of its bucket, counting bucket boundaries
    forward from `since` (not from `dt` itself) so every timestamp in the
    same bucket floors to the same date regardless of its own
    time-of-day."""
    days_since_start = (dt.date() - since.date()).days
    bucket_index = days_since_start // bucket_days
    return since.date() + timedelta(days=bucket_index * bucket_days)


def _bucket_boundaries(window_days: int, now: datetime) -> tuple[datetime, int, date, date]:
    since = since_for_window(window_days, now)
    bucket_days = bucket_size_days(window_days)
    return since, bucket_days, since.date(), now.date()


def time_series(timestamps: list[datetime], window_days: int, now: datetime) -> list[dict]:
    """Buckets a list of already-window-filtered timestamps into
    {"date": "YYYY-MM-DD", "value": count} points, one per bucket,
    covering the FULL window even when a bucket has zero events — a
    sparse series would otherwise skip dates and misrepresent a chart's
    x-axis."""
    since, bucket_days, start, end = _bucket_boundaries(window_days, now)
    counts: Counter[date] = Counter()
    for ts in timestamps:
        counts[_bucket_start(ts, since, bucket_days)] += 1

    points = []
    cursor = start
    while cursor <= end:
        points.append({"date": cursor.isoformat(), "value": counts.get(cursor, 0)})
        cursor += timedelta(days=bucket_days)
    return points


def rate_series(
    total_timestamps: list[datetime], failure_timestamps: list[datetime], window_days: int, now: datetime
) -> list[dict]:
    """Like time_series, but each point is a failure-rate (0.0-1.0) over
    its bucket's total count, not a raw count. A bucket with zero total
    events reports rate 0.0 (not a divide-by-zero) — an empty bucket has
    no errors to report. Callers must ensure failure_timestamps is a subset
    of total_timestamps (every failure timestamp also appears in totals);
    the function does not validate or clamp this, so violating it silently
    produces a rate above 1.0."""
    since, bucket_days, start, end = _bucket_boundaries(window_days, now)
    totals: Counter[date] = Counter()
    failures: Counter[date] = Counter()
    for ts in total_timestamps:
        totals[_bucket_start(ts, since, bucket_days)] += 1
    for ts in failure_timestamps:
        failures[_bucket_start(ts, since, bucket_days)] += 1

    points = []
    cursor = start
    while cursor <= end:
        total = totals.get(cursor, 0)
        rate = (failures.get(cursor, 0) / total) if total else 0.0
        points.append({"date": cursor.isoformat(), "value": round(rate, 4)})
        cursor += timedelta(days=bucket_days)
    return points


def top_n_by_meta_field(metas: list[dict | None], field: str, n: int = 10) -> list[dict]:
    """Counts frequency of `meta[field]` across a list of event `meta`
    dicts, case-insensitively (values are lower-cased and stripped before
    counting, so "Data Scientist" and "data scientist" count as one
    label), and returns the top `n` as [{"label", "value"}] sorted by
    count descending. Missing/blank values are skipped, not counted as a
    label."""
    counter: Counter[str] = Counter()
    for meta in metas:
        if not meta:
            continue
        value = meta.get(field)
        if not value or not isinstance(value, str):
            continue
        normalized = value.strip().lower()
        if normalized:
            counter[normalized] += 1
    return [{"label": label, "value": count} for label, count in counter.most_common(n)]


def sum_meta_field(metas: list[dict | None], field: str) -> int:
    """Sums a numeric `meta[field]` across a list of event `meta` dicts.
    Missing or non-numeric values contribute 0, not an error — a job
    search's meta always has result_count, but this stays defensive
    against any future event that omits it."""
    total = 0
    for meta in metas:
        if not meta:
            continue
        value = meta.get(field)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            total += value
    return total
