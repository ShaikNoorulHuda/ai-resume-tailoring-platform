# Phase 6 Spec 3: Timezone-Aware DateTime — Design

Phase 6 Specs 1 (security) and 2 (perf) are merged. This spec is next per the priority order in `.superpowers/sdd/progress.md`: "the timezone/DateTime migration (`DateTime(timezone=True)` across all 12 models — invasive, needs its own migration + backfill-verification)".

## The actual bug

Every model uses plain `DateTime` (timezone-naive) columns, always written via `app/core/timeutil.utcnow()` (`datetime.now(timezone.utc)` — genuinely tz-aware in Python) or, for `Job.posted_at`, `datetime.fromisoformat(adzuna_value.replace("Z", "+00:00"))` (also tz-aware). Confirmed by direct inspection (`sqlite3` row read + `repr()`):

- SQLAlchemy's sqlite dialect strips `tzinfo` when binding a tz-aware `datetime` into a plain `DateTime` column — the raw stored TEXT is `'2026-09-13 15:56:46.341843'`, no offset, already indistinguishable from a naive value.
- Reading it back gives a **naive** `datetime` (`tzinfo=None`) despite the value always having been a UTC instant.

The user-visible consequence: all 14 `.isoformat()` serialization call sites (`app/api/jobs.py`, `resume.py`, `job_descriptions.py`, `admin.py`, `admin_analytics.py` ×2, `admin_providers.py` ×2, `core/version_serializers.py`, `core/admin_analytics.py` ×2) emit a string with no `Z`/`+00:00` suffix (e.g. `"2026-09-13T15:56:46.341843"`), which most JS `Date` parsers read as **local time**, not UTC — every timestamp the frontend displays is silently offset by the viewer's local UTC offset.

## Corrected scope (vs. the priority-order's framing)

The priority order describes this as needing "its own migration + backfill-verification." Investigation shows neither is actually required, for a reason specific to this app's stack:

- **No Postgres driver is installed** (`grep -i psycopg\|asyncpg requirements.txt` → nothing) — `DATABASE_URL` is SQLite-only, dev and prod. SQLite has no native tz-aware column type; SQLAlchemy's `DateTime(timezone=True)` on the sqlite dialect does not change the underlying storage or add real tz enforcement — it would be a no-op find/replace that fixes nothing.
- **No schema/DDL change is needed either way** — a `TypeDecorator` (below) changes only Python-side bind/result processing, not the column's actual SQL type (`impl = DateTime`, same affinity). Alembic has nothing to migrate.
- **No data backfill is needed** — every existing stored value is already a naive-text UTC instant (confirmed above); the fix is Python correctly re-labeling what's already there as UTC on read, not transforming any value. A row written last month reads correctly under the new type with no touch.

Given that, this spec is actually small and mechanical (much like Spec 2's index-audit correction) — no migration file, no backfill script, no `backfill-verification` step.

## The fix

New `app/core/db_types.py`:

```python
from datetime import datetime, timezone

from sqlalchemy import DateTime
from sqlalchemy.types import TypeDecorator


class UTCDateTime(TypeDecorator):
    """DateTime that round-trips as tz-aware UTC in Python, on a column
    whose actual SQL storage is unchanged (impl = DateTime -- SQLite has
    no native tz-aware type, so this fixes the Python-side representation,
    not the wire format). On bind: a tz-aware value is converted to UTC
    then stored naive (byte-identical to what SQLAlchemy's default
    DateTime bind processor already silently produces for a tz-aware
    input -- this changes representation, not stored values, so existing
    rows need no backfill); a naive value is passed through unchanged,
    assumed already UTC (this codebase's sole convention -- utcnow() is
    always tz-aware, so a naive input here would itself be a bug
    elsewhere, not something to silently reinterpret via astimezone(),
    which for a naive datetime assumes the SERVER's local time, not UTC).
    On result: tzinfo=utc is attached to whatever naive value comes back."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is not None:
            value = value.astimezone(timezone.utc).replace(tzinfo=None)
        return value

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return value.replace(tzinfo=timezone.utc)
```

Every model's `DateTime` → `UTCDateTime` (import from `app.core.db_types` instead of `sqlalchemy`), same `nullable`/`default`/`index`/`onupdate` kwargs unchanged. 12 model classes, 24 columns total: `AuditLog.created_at`; `Job.posted_at/analyzed_at/first_seen_at/last_seen_at`; `JobDescription.analyzed_at/created_at`; `JobState.created_at/updated_at`; `UserProfile.updated_at`; `ProviderSettings.updated_at`; `Resume.uploaded_at/updated_at`; `ResumeVersion.created_at`; `RefreshToken.expires_at/revoked_at/created_at`; `PasswordResetToken.expires_at/used_at/created_at`; `UsageEvent.created_at`; `User.created_at/updated_at/last_login_at`.

No changes needed to any of the 14 `.isoformat()` call sites, any `WHERE <col> >= since`-shaped query (already compares via bind params, which pass through the same processor on both sides — SQL comparisons stay correct, verified: no Python-level `datetime1 > datetime2` object comparisons exist anywhere in the codebase, only SQL-expression comparisons via `.where()`), or `core/timeutil.utcnow()` itself.

## Non-goals

No Postgres migration path (not deployed, not in scope). No change to the 2 `cursor.isoformat()` calls in `core/admin_analytics.py`'s `time_series`/`rate_series` (their `cursor` values are already tz-aware Python `datetime` arithmetic off `utcnow()`, not read from a DB column — already correct today, unaffected either way). No touch to logging or further test-coverage work (Spec 4, separate).

## Testing

New `tests/test_db_types.py`: `UTCDateTime` round-trips a tz-aware value (converts to UTC, stores, reads back tz-aware and instant-equal to the input), round-trips a naive value (passes through, reads back tz-aware assuming UTC), and `None` stays `None` both directions. A model-level regression test (reuse `db_session`, any one model) proves `.isoformat()` on a freshly-committed-and-refreshed row's timestamp now ends in `+00:00`, closing the loop from "raw type round-trips" to "the actual frontend-visible bug is fixed." No test needs a real migration (there isn't one) or a backfill fixture (nothing to backfill).
