from app.core.profile_utils import compute_completeness
from app.models.profile import UserProfile


def test_completeness_zero_for_no_profile():
    assert compute_completeness(None) == 0


def test_completeness_partial():
    profile = UserProfile(user_id="u1", phone="+44...", location="London")
    score = compute_completeness(profile)
    assert 0 < score < 100


def test_completeness_full():
    profile = UserProfile(
        user_id="u1",
        phone="+44...",
        location="London",
        current_role="Data Scientist",
        years_experience=5,
        skills={"programming": ["Python"]},
        target_roles=["AI Engineer"],
        industries=["Tech"],
        preferred_countries=["UK"],
        preferred_cities=["London"],
        remote_preference="remote",
        salary_min=50000,
        job_types=["full_time"],
    )
    assert compute_completeness(profile) == 100
