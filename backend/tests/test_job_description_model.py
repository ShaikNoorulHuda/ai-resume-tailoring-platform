import uuid

from app.models.job_description import JobDescription
from app.models.user import User, UserRole


def test_create_job_description_and_access_via_user_relationship(db_session):
    user = User(
        id=str(uuid.uuid4()), email="jd-owner@example.com", password_hash="x", full_name="JD Owner",
        role=UserRole.USER,
    )
    db_session.add(user)
    db_session.commit()

    jd1 = JobDescription(user_id=user.id, title="Backend Engineer", source="pasted", raw_text="Build APIs.")
    jd2 = JobDescription(
        user_id=user.id, title="Frontend Engineer", source="url", source_url="https://example.com/job",
        raw_text="Build UIs.",
    )
    db_session.add_all([jd1, jd2])
    db_session.commit()

    fetched_user = db_session.get(User, user.id)
    assert len(fetched_user.job_descriptions) == 2
    titles = {jd.title for jd in fetched_user.job_descriptions}
    assert titles == {"Backend Engineer", "Frontend Engineer"}


def test_job_description_deleted_when_user_deleted(db_session):
    user = User(
        id=str(uuid.uuid4()), email="jd-cascade@example.com", password_hash="x", full_name="Cascade",
        role=UserRole.USER,
    )
    db_session.add(user)
    db_session.commit()
    db_session.add(JobDescription(user_id=user.id, title="Temp", source="pasted", raw_text="x"))
    db_session.commit()

    db_session.delete(user)
    db_session.commit()

    remaining = db_session.query(JobDescription).count()
    assert remaining == 0
