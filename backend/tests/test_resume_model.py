import uuid

from app.models.resume import Resume
from app.models.user import User, UserRole


def test_create_resume_and_access_via_user_relationship(db_session):
    user = User(
        id=str(uuid.uuid4()),
        email="resume-owner@example.com",
        password_hash="hashed",
        full_name="Resume Owner",
        role=UserRole.USER,
    )
    db_session.add(user)
    db_session.commit()

    resume = Resume(
        user_id=user.id,
        original_filename="my_resume.pdf",
        storage_path="abc123.pdf",
        file_type="pdf",
        file_size_bytes=1024,
        structured_profile={"summary": "Experienced engineer"},
        field_provenance={"summary": "explicit"},
    )
    db_session.add(resume)
    db_session.commit()

    fetched_user = db_session.get(User, user.id)
    assert fetched_user.resume.original_filename == "my_resume.pdf"
    assert fetched_user.resume.structured_profile["summary"] == "Experienced engineer"
