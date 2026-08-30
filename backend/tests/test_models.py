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
