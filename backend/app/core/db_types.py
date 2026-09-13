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

    def process_bind_param(self, value: datetime | None, dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is not None:
            value = value.astimezone(timezone.utc).replace(tzinfo=None)
        return value

    def process_result_value(self, value: datetime | None, dialect) -> datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=timezone.utc)
