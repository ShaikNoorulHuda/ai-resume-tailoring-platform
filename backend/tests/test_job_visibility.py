import uuid

from app.core.job_visibility import is_visible_to, visible_to_user_clause
from app.models.job import Job
from app.models.user import User, UserRole


def _user(db_session):
    user = User(id=str(uuid.uuid4()), email="vis@example.com", password_hash="x", full_name="V", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()
    return user


def test_visible_to_user_clause_includes_native_and_own_imports_only(db_session):
    from sqlalchemy import select

    owner = _user(db_session)
    other_id = str(uuid.uuid4())
    native = Job(source="adzuna", external_id="1", title="A", company="C", location="L", description="D", url="u1")
    own = Job(
        source=f"external:{owner.id}", external_id="2", title="B", company="C", location="L", description="D",
        url="u2", imported_by_user_id=owner.id,
    )
    others = Job(
        source=f"external:{other_id}", external_id="3", title="C", company="C", location="L", description="D",
        url="u3", imported_by_user_id=other_id,
    )
    db_session.add_all([native, own, others])
    db_session.commit()

    visible = db_session.scalars(select(Job).where(visible_to_user_clause(owner.id))).all()
    visible_ids = {job.id for job in visible}
    assert native.id in visible_ids
    assert own.id in visible_ids
    assert others.id not in visible_ids


def test_is_visible_to(db_session):
    owner = _user(db_session)
    native = Job(source="adzuna", external_id="4", title="A", company="C", location="L", description="D", url="u4")
    private = Job(
        source=f"external:{owner.id}", external_id="5", title="B", company="C", location="L", description="D",
        url="u5", imported_by_user_id=owner.id,
    )
    assert is_visible_to(native, owner.id) is True
    assert is_visible_to(native, "anyone-else") is True
    assert is_visible_to(private, owner.id) is True
    assert is_visible_to(private, "anyone-else") is False
