import uuid

from app.core.usage_tracking import record_event
from app.models.usage_event import UsageEvent
from app.models.user import User, UserRole


def _user(db_session):
    user = User(id=str(uuid.uuid4()), email="usage@example.com", password_hash="x", full_name="Usage", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()
    return user


def test_record_event_creates_a_row_with_given_fields(db_session):
    user = _user(db_session)
    event = record_event(
        db_session, user_id=user.id, event_type="job_search", provider="adzuna",
        success=True, meta={"result_count": 5, "query": "engineer"},
    )
    db_session.commit()
    db_session.refresh(event)

    assert event.id is not None
    assert event.user_id == user.id
    assert event.event_type == "job_search"
    assert event.provider == "adzuna"
    assert event.success is True
    assert event.meta == {"result_count": 5, "query": "engineer"}


def test_record_event_defaults_meta_to_none_not_empty_dict(db_session):
    user = _user(db_session)
    event = record_event(db_session, user_id=user.id, event_type="job_export")
    db_session.commit()
    db_session.refresh(event)

    assert event.meta is None
    assert event.success is True  # default
    assert event.provider is None  # default


def test_record_event_does_not_commit_itself(db_session):
    """The caller's transaction owns the commit — record_event only adds to
    the session, matching app/core/job_dedup.py's convention (contrast
    with job_state.py, which commits itself because nothing else does).
    Checked via Session.new (pending-add tracking) rather than a
    same-session query count, since SQLAlchemy autoflushes pending changes
    before executing any query — an uncommitted add IS visible to a query
    on the same session, so a query-based check can't distinguish
    "added" from "committed" here."""
    user = _user(db_session)
    event = record_event(db_session, user_id=user.id, event_type="job_search")

    assert event in db_session.new  # pending, not yet committed

    db_session.commit()

    assert event not in db_session.new
    assert db_session.query(UsageEvent).filter_by(id=event.id).count() == 1


def test_two_events_with_different_types_are_independently_queryable(db_session):
    user = _user(db_session)
    record_event(db_session, user_id=user.id, event_type="job_search", provider="adzuna")
    record_event(db_session, user_id=user.id, event_type="llm_request", provider="anthropic", success=False)
    db_session.commit()

    assert db_session.query(UsageEvent).filter_by(event_type="job_search").count() == 1
    assert db_session.query(UsageEvent).filter_by(event_type="llm_request", success=False).count() == 1
