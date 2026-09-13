import uuid

from app.models.user import User, UserRole
from app.models.profile import UserProfile


def test_create_user_and_profile(db_session):
    user = User(
        id=str(uuid.uuid4()),
        email="jane@example.com",
        password_hash="hashed",
        full_name="Jane Doe",
        role=UserRole.USER,
    )
    db_session.add(user)
    db_session.commit()

    profile = UserProfile(user_id=user.id, skills={"programming": ["Python"]})
    db_session.add(profile)
    db_session.commit()

    fetched = db_session.get(User, user.id)
    assert fetched.email == "jane@example.com"
    assert fetched.role == UserRole.USER
    assert fetched.is_active is True
    assert fetched.profile.skills == {"programming": ["Python"]}


def test_created_at_is_timezone_aware_and_isoformat_has_utc_offset(db_session):
    """Phase 6 Spec 3's actual end-to-end fix, not just UTCDateTime's own
    round-trip contract (test_db_types.py) -- this is the real
    frontend-visible symptom: every model's .isoformat() previously
    produced a string with no +00:00/Z suffix, which JS Date parsers read
    as local time. Any one model exercises the same UTCDateTime type."""
    user = User(
        id=str(uuid.uuid4()), email="tz@example.com", password_hash="hashed",
        full_name="TZ Test", role=UserRole.USER,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    assert user.created_at.tzinfo is not None
    assert user.created_at.isoformat().endswith("+00:00")


def test_usage_event_model_round_trips(db_session):
    from app.models.usage_event import UsageEvent

    event = UsageEvent(
        user_id=None, event_type="job_search", provider="adzuna", success=True,
        meta={"result_count": 3, "query": "data scientist"},
    )
    db_session.add(event)
    db_session.commit()
    db_session.refresh(event)

    assert event.id is not None
    assert event.success is True
    assert event.meta == {"result_count": 3, "query": "data scientist"}
    assert event.created_at is not None
