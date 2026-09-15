import uuid

from app.core.job_state import (
    clear_state,
    get_or_create_state,
    get_state,
    get_state_row,
    hidden_job_ids,
    list_applied,
    list_saved,
    set_state,
    state_for_jobs,
)
from app.models.job import Job
from app.models.job_state import JobState
from app.models.user import User, UserRole


def _user(email="a@example.com"):
    return User(id=str(uuid.uuid4()), email=email, password_hash="x", full_name="A", role=UserRole.USER)


def _job(external_id="1"):
    return Job(
        source="adzuna", external_id=external_id, title="Engineer", company="Acme", location="London",
        description="Build things.", requirements=[], skills=[], url=f"https://example.com/{external_id}",
    )


def test_get_state_returns_none_when_no_row(db_session):
    user = _user()
    job = _job()
    db_session.add_all([user, job])
    db_session.commit()

    assert get_state(db_session, user.id, job.id) is None


def test_set_state_then_get_state_round_trips(db_session):
    user = _user()
    job = _job()
    db_session.add_all([user, job])
    db_session.commit()

    set_state(db_session, user.id, job.id, "saved")
    assert get_state(db_session, user.id, job.id) == "saved"


def test_setting_hidden_overwrites_saved_not_a_second_row(db_session):
    user = _user()
    job = _job()
    db_session.add_all([user, job])
    db_session.commit()

    set_state(db_session, user.id, job.id, "saved")
    set_state(db_session, user.id, job.id, "hidden")
    assert get_state(db_session, user.id, job.id) == "hidden"
    assert db_session.query(JobState).count() == 1


def test_setting_saved_overwrites_hidden(db_session):
    user = _user()
    job = _job()
    db_session.add_all([user, job])
    db_session.commit()

    set_state(db_session, user.id, job.id, "hidden")
    set_state(db_session, user.id, job.id, "saved")
    assert get_state(db_session, user.id, job.id) == "saved"


def test_clear_state_removes_the_row(db_session):
    user = _user()
    job = _job()
    db_session.add_all([user, job])
    db_session.commit()

    set_state(db_session, user.id, job.id, "saved")
    clear_state(db_session, user.id, job.id)
    assert get_state(db_session, user.id, job.id) is None
    assert db_session.query(JobState).count() == 0


def test_clear_state_is_a_noop_when_absent(db_session):
    user = _user()
    job = _job()
    db_session.add_all([user, job])
    db_session.commit()

    clear_state(db_session, user.id, job.id)  # must not raise
    assert get_state(db_session, user.id, job.id) is None


def test_list_saved_returns_only_saved_rows(db_session):
    user = _user()
    job1, job2 = _job("1"), _job("2")
    db_session.add_all([user, job1, job2])
    db_session.commit()

    set_state(db_session, user.id, job1.id, "saved")
    set_state(db_session, user.id, job2.id, "hidden")

    saved = list_saved(db_session, user.id)
    assert [j.id for j in saved] == [job1.id]


def test_list_saved_most_recently_saved_first(db_session):
    user = _user()
    job1, job2 = _job("1"), _job("2")
    db_session.add_all([user, job1, job2])
    db_session.commit()

    set_state(db_session, user.id, job1.id, "saved")
    set_state(db_session, user.id, job2.id, "saved")

    saved = list_saved(db_session, user.id)
    assert [j.id for j in saved] == [job2.id, job1.id]


def test_hidden_job_ids_returns_only_hidden(db_session):
    user = _user()
    job1, job2 = _job("1"), _job("2")
    db_session.add_all([user, job1, job2])
    db_session.commit()

    set_state(db_session, user.id, job1.id, "saved")
    set_state(db_session, user.id, job2.id, "hidden")

    assert hidden_job_ids(db_session, user.id) == {job2.id}


def test_state_for_jobs_batch_lookup_omits_jobs_with_no_row(db_session):
    user = _user()
    job1, job2, job3 = _job("1"), _job("2"), _job("3")
    db_session.add_all([user, job1, job2, job3])
    db_session.commit()

    set_state(db_session, user.id, job1.id, "saved")
    set_state(db_session, user.id, job2.id, "hidden")

    result = state_for_jobs(db_session, user.id, [job1.id, job2.id, job3.id])
    assert result == {job1.id: "saved", job2.id: "hidden"}


def test_state_for_jobs_empty_list_returns_empty_dict_without_querying(db_session):
    user = _user()
    db_session.add(user)
    db_session.commit()

    assert state_for_jobs(db_session, user.id, []) == {}


def test_get_state_row_returns_none_when_no_row(db_session):
    user = _user()
    job = _job()
    db_session.add_all([user, job])
    db_session.commit()

    assert get_state_row(db_session, user.id, job.id) is None


def test_get_state_row_returns_the_full_row(db_session):
    user = _user()
    job = _job()
    db_session.add_all([user, job])
    db_session.commit()
    set_state(db_session, user.id, job.id, "saved")

    row = get_state_row(db_session, user.id, job.id)
    assert row is not None
    assert row.state == "saved"


def test_get_or_create_state_creates_a_neutral_row_when_absent(db_session):
    user = _user()
    job = _job()
    db_session.add_all([user, job])
    db_session.commit()

    row = get_or_create_state(db_session, user.id, job.id)
    db_session.commit()  # get_or_create_state leaves committing to the caller
    assert row.state is None
    assert row.application_status is None
    assert db_session.query(JobState).count() == 1


def test_get_or_create_state_returns_the_existing_row_unchanged(db_session):
    user = _user()
    job = _job()
    db_session.add_all([user, job])
    db_session.commit()
    set_state(db_session, user.id, job.id, "saved")

    row = get_or_create_state(db_session, user.id, job.id)
    assert row.state == "saved"
    assert db_session.query(JobState).count() == 1  # not a second row


def test_clear_state_deletes_the_row_when_no_application_status(db_session):
    user = _user()
    job = _job()
    db_session.add_all([user, job])
    db_session.commit()

    set_state(db_session, user.id, job.id, "saved")
    clear_state(db_session, user.id, job.id)
    assert db_session.query(JobState).count() == 0


def test_list_applied_returns_only_rows_with_a_non_null_application_status(db_session):
    user = _user()
    job1, job2, job3 = _job("1"), _job("2"), _job("3")
    db_session.add_all([user, job1, job2, job3])
    db_session.commit()

    row1 = get_or_create_state(db_session, user.id, job1.id)
    row1.application_status = "applied"
    row2 = get_or_create_state(db_session, user.id, job2.id)
    row2.state = "saved"  # saved but never applied -- must NOT appear
    db_session.commit()
    # job3 has no JobState row at all.

    applied = list_applied(db_session, user.id)
    assert [j.id for j in applied] == [job1.id]


def test_list_applied_includes_jobs_never_saved_or_hidden(db_session):
    """A job can carry application_status on a row whose state is still
    None -- e.g. the user applied without ever clicking Save. list_applied
    must surface it regardless of `state`."""
    user = _user()
    job = _job("1")
    db_session.add_all([user, job])
    db_session.commit()

    row = get_or_create_state(db_session, user.id, job.id)
    row.application_status = "interviewing"
    db_session.commit()
    assert row.state is None

    applied = list_applied(db_session, user.id)
    assert [j.id for j in applied] == [job.id]


def test_list_applied_scoped_to_caller_only(db_session):
    user = _user("a@example.com")
    other = _user("b@example.com")
    job = _job("1")
    db_session.add_all([user, other, job])
    db_session.commit()

    row = get_or_create_state(db_session, other.id, job.id)
    row.application_status = "applied"
    db_session.commit()

    assert list_applied(db_session, user.id) == []


def test_clear_state_keeps_the_row_when_application_status_is_set(db_session):
    """Clearing save/hide must not silently wipe application tracking on
    the same row -- the row is kept with state=None instead of deleted."""
    user = _user()
    job = _job()
    db_session.add_all([user, job])
    db_session.commit()

    row = get_or_create_state(db_session, user.id, job.id)
    row.state = "saved"
    row.application_status = "applied"
    db_session.commit()

    clear_state(db_session, user.id, job.id)

    assert get_state(db_session, user.id, job.id) is None
    row = db_session.query(JobState).filter_by(user_id=user.id, job_id=job.id).one()
    assert row.state is None
    assert row.application_status == "applied"
