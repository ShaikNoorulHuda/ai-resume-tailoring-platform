"""UTCDateTime's own round-trip contract, independent of any real model
(a standalone throwaway table) -- Phase 6 Spec 3 Task 1. The end-to-end
"a real model's .isoformat() now has +00:00" regression lives in
test_models.py once UTCDateTime is actually applied (Task 2)."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import Column, Integer, MetaData, String, Table, create_engine, select
from sqlalchemy.orm import Session

from app.core.db_types import UTCDateTime

_metadata = MetaData()
_scratch_table = Table(
    "scratch_utc_datetime",
    _metadata,
    Column("id", Integer, primary_key=True),
    Column("label", String(20)),
    Column("value", UTCDateTime, nullable=True),
)


def _engine():
    engine = create_engine("sqlite:///:memory:")
    _metadata.create_all(engine)
    return engine


def _round_trip(value):
    engine = _engine()
    with Session(engine) as session:
        session.execute(_scratch_table.insert().values(id=1, label="x", value=value))
        session.commit()
        row = session.execute(select(_scratch_table.c.value).where(_scratch_table.c.id == 1)).one()
        return row[0]


def test_tz_aware_value_round_trips_as_utc_and_same_instant():
    original = datetime(2026, 9, 13, 12, 0, 0, tzinfo=timezone(timedelta(hours=5)))  # UTC+5
    result = _round_trip(original)

    assert result.tzinfo == timezone.utc
    assert result == original  # same instant, different (correct) offset representation
    assert result.hour == 7  # 12:00 at UTC+5 is 07:00 UTC


def test_naive_value_round_trips_with_utc_tzinfo_attached_unchanged():
    original = datetime(2026, 9, 13, 7, 0, 0)  # naive, assumed-UTC per this codebase's convention
    result = _round_trip(original)

    assert result.tzinfo == timezone.utc
    assert result.replace(tzinfo=None) == original  # value itself untouched, only tzinfo attached


def test_none_round_trips_as_none():
    assert _round_trip(None) is None
