import uuid

from app.models.job_description import JobDescription
from app.models.resume_version import ResumeVersion
from app.models.user import User, UserRole


def test_create_resume_version_and_access_via_job_description_relationship(db_session):
    user = User(
        id=str(uuid.uuid4()), email="rv-owner@example.com", password_hash="x", full_name="RV Owner",
        role=UserRole.USER,
    )
    db_session.add(user)
    db_session.commit()

    jd = JobDescription(user_id=user.id, title="Backend Engineer", source="pasted", raw_text="Build APIs.")
    db_session.add(jd)
    db_session.commit()

    version = ResumeVersion(
        user_id=user.id,
        job_description_id=jd.id,
        version_number=1,
        structured_profile={"summary": "tailored"},
        ats_score={"score": 80, "issues": []},
        match_result={"overall_score": 75, "categories": {}, "requirements": []},
        pdf_storage_path="some-uuid.pdf",
    )
    db_session.add(version)
    db_session.commit()

    fetched_jd = db_session.get(JobDescription, jd.id)
    assert len(fetched_jd.resume_versions) == 1
    assert fetched_jd.resume_versions[0].version_number == 1
    assert fetched_jd.resume_versions[0].structured_profile == {"summary": "tailored"}


def test_resume_version_deleted_when_job_description_deleted(db_session):
    user = User(
        id=str(uuid.uuid4()), email="rv-cascade@example.com", password_hash="x", full_name="Cascade",
        role=UserRole.USER,
    )
    db_session.add(user)
    db_session.commit()
    jd = JobDescription(user_id=user.id, title="Temp", source="pasted", raw_text="x")
    db_session.add(jd)
    db_session.commit()
    db_session.add(ResumeVersion(
        user_id=user.id, job_description_id=jd.id, version_number=1,
        structured_profile={}, ats_score={}, match_result={}, pdf_storage_path="x.pdf",
    ))
    db_session.commit()

    db_session.delete(jd)
    db_session.commit()

    remaining = db_session.query(ResumeVersion).count()
    assert remaining == 0
