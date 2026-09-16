from app.core.job_upsert import upsert_jobs
from app.core.timeutil import utcnow
from app.models.job import Job
from app.schemas.job import NormalizedJob


def _normalized(external_id="1", source="adzuna", title="Engineer", salary_min=None):
    return NormalizedJob(
        external_id=external_id, source=source, title=title, company="Acme",
        location="London", description="Build things.", url=f"https://example.com/{external_id}",
        salary_min=salary_min,
    )


def test_upsert_inserts_a_new_job(db_session):
    result = upsert_jobs(db_session, [_normalized()])
    assert len(result) == 1
    job = result[0]
    assert job.id is not None
    assert job.source == "adzuna"
    assert job.external_id == "1"
    assert job.title == "Engineer"
    assert job.first_seen_at is not None
    assert job.last_seen_at == job.first_seen_at
    assert db_session.query(Job).count() == 1


def test_upsert_updates_existing_job_and_bumps_last_seen_at_without_changing_first_seen_at(db_session):
    first = upsert_jobs(db_session, [_normalized(salary_min=None, title="Engineer")])[0]
    first_seen = first.first_seen_at
    last_seen_before = first.last_seen_at

    updated = upsert_jobs(db_session, [_normalized(salary_min=90000, title="Senior Engineer")])[0]

    assert db_session.query(Job).count() == 1  # no duplicate row
    assert updated.id == first.id
    assert updated.title == "Senior Engineer"
    assert updated.salary_min == 90000
    assert updated.first_seen_at == first_seen
    assert updated.last_seen_at >= last_seen_before


def test_upsert_keeps_different_external_ids_as_distinct_rows(db_session):
    upsert_jobs(db_session, [_normalized(external_id="1"), _normalized(external_id="2")])
    assert db_session.query(Job).count() == 2


def test_upsert_keeps_different_sources_with_same_external_id_as_distinct_rows(db_session):
    upsert_jobs(db_session, [
        _normalized(external_id="1", source="adzuna"),
        _normalized(external_id="1", source="indeed"),
    ])
    assert db_session.query(Job).count() == 2


def test_upsert_returns_empty_list_for_empty_input(db_session):
    assert upsert_jobs(db_session, []) == []
    assert db_session.query(Job).count() == 0


def test_upsert_recovers_when_a_concurrent_insert_wins_the_race(db_session, monkeypatch):
    """Simulates the race window: our own existence-check misses a row
    that another (simulated-concurrent) transaction already committed, so
    our own insert attempt hits the real unique constraint — upsert_jobs
    must recover by falling back to updating that row, not propagate a
    raw IntegrityError."""
    existing = Job(
        source="adzuna", external_id="1", title="Original", company="Acme",
        location="London", description="Old.", requirements=[], skills=[],
        url="https://example.com/1", first_seen_at=utcnow(), last_seen_at=utcnow(),
    )
    db_session.add(existing)
    db_session.commit()
    original_id = existing.id

    real_scalar = db_session.scalar
    call_count = {"n": 0}

    def fake_scalar(stmt, *args, **kwargs):
        call_count["n"] += 1
        if call_count["n"] == 1:
            return None  # simulate our transaction's snapshot missing the other transaction's commit
        return real_scalar(stmt, *args, **kwargs)

    monkeypatch.setattr(db_session, "scalar", fake_scalar)

    result = upsert_jobs(db_session, [_normalized(external_id="1", title="Updated")])

    assert len(result) == 1
    assert result[0].id == original_id  # same row, not a duplicate
    assert result[0].title == "Updated"
    assert db_session.query(Job).count() == 1


def test_upsert_sets_experience_level_from_title(db_session):
    job = upsert_jobs(db_session, [_normalized(title="Senior Engineer")])[0]
    assert job.experience_level == "senior"


def test_upsert_recomputes_experience_level_on_update(db_session):
    first = upsert_jobs(db_session, [_normalized(title="Engineer")])[0]
    assert first.experience_level is None

    updated = upsert_jobs(db_session, [_normalized(title="Senior Engineer")])[0]
    assert updated.experience_level == "senior"


def test_upsert_sets_duplicate_of_job_id_when_a_matching_canonical_exists(db_session):
    first = upsert_jobs(db_session, [
        NormalizedJob(
            external_id="1", source="adzuna", title="Engineer", company="Acme",
            location="London", description="Build things.", url="https://example.com/1",
        )
    ])[0]
    assert first.duplicate_of_job_id is None  # first-seen is canonical

    second = upsert_jobs(db_session, [
        NormalizedJob(
            external_id="1", source="indeed", title="Engineer", company="Acme",
            location="London", description="Build things.", url="https://example.com/2",
        )
    ])[0]
    assert second.duplicate_of_job_id == first.id


def test_upsert_does_not_dedup_two_jobs_from_the_same_source(db_session):
    first = upsert_jobs(db_session, [
        NormalizedJob(
            external_id="1", source="adzuna", title="Engineer", company="Acme",
            location="London", description="Build things.", url="https://example.com/1",
        )
    ])[0]
    second = upsert_jobs(db_session, [
        NormalizedJob(
            external_id="2", source="adzuna", title="Engineer", company="Acme",
            location="London", description="Build things.", url="https://example.com/2",
        )
    ])[0]
    assert second.duplicate_of_job_id is None  # same source, same triple -> NOT deduped


def test_upsert_leaves_duplicate_of_job_id_unset_when_no_match_exists(db_session):
    job = upsert_jobs(db_session, [_normalized()])[0]
    assert job.duplicate_of_job_id is None


def test_upsert_batch_dedups_every_new_row_against_a_pre_existing_canonical(db_session):
    """Every row in one upsert_jobs() call shares one candidates_cache
    entry (see job_upsert.py's docstring) -- proves the cache still
    matches correctly for every row in the batch, not just the first one
    to populate it."""
    canonical = upsert_jobs(db_session, [
        NormalizedJob(
            external_id="c1", source="adzuna", title="Engineer", company="Acme",
            location="London", description="Build things.", url="https://example.com/c1",
        )
    ])[0]

    batch = upsert_jobs(db_session, [
        NormalizedJob(
            external_id="i1", source="indeed", title="Engineer", company="Acme",
            location="London", description="Build things.", url="https://example.com/i1",
        ),
        NormalizedJob(
            external_id="i2", source="indeed", title="Product Manager", company="Globex",
            location="Remote", description="Own the roadmap.", url="https://example.com/i2",
        ),
    ])
    assert batch[0].duplicate_of_job_id == canonical.id
    assert batch[1].duplicate_of_job_id is None  # genuinely no match, cache correctly says so too


def test_upsert_batch_issues_one_canonical_candidates_query_regardless_of_row_count(db_session):
    from sqlalchemy import event

    upsert_jobs(db_session, [
        NormalizedJob(
            external_id="c1", source="adzuna", title="Engineer", company="Acme",
            location="London", description="Build things.", url="https://example.com/c1",
        )
    ])

    normalized_jobs = [
        NormalizedJob(
            external_id=f"i{i}", source="indeed", title=f"Role {i}", company="Acme",
            location="London", description="JD", url=f"https://example.com/i{i}",
        )
        for i in range(5)
    ]

    queries = []

    def _before_cursor_execute(conn, cursor, statement, *_args):
        if "jobs" in statement and "duplicate_of_job_id IS NULL" in statement:
            queries.append(statement)

    engine = db_session.get_bind()
    event.listen(engine, "before_cursor_execute", _before_cursor_execute)
    try:
        upsert_jobs(db_session, normalized_jobs)
    finally:
        event.remove(engine, "before_cursor_execute", _before_cursor_execute)

    # 5 new rows, all sharing one (source, scope_user_id) pair -- before
    # the candidates_cache fix this was 5 separate canonical-candidate
    # queries, one per row.
    assert len(queries) == 1


def test_upsert_never_touches_duplicate_of_job_id_on_update(db_session):
    from app.models.job import Job

    canonical = upsert_jobs(db_session, [
        NormalizedJob(
            external_id="1", source="adzuna", title="Engineer", company="Acme",
            location="London", description="Build things.", url="https://example.com/1",
        )
    ])[0]
    duplicate = upsert_jobs(db_session, [
        NormalizedJob(
            external_id="1", source="indeed", title="Engineer", company="Acme",
            location="London", description="Build things.", url="https://example.com/2",
        )
    ])[0]
    assert duplicate.duplicate_of_job_id == canonical.id

    # Re-upserting the duplicate (an update, not a new insert) must not
    # re-evaluate or clear its canonical pointer.
    updated_duplicate = upsert_jobs(db_session, [
        NormalizedJob(
            external_id="1", source="indeed", title="Engineer (Updated)", company="Acme",
            location="London", description="Build things.", url="https://example.com/2",
        )
    ])[0]
    assert updated_duplicate.id == duplicate.id
    assert updated_duplicate.duplicate_of_job_id == canonical.id
    assert db_session.query(Job).count() == 2
