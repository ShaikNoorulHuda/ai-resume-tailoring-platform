from sqlalchemy import event

from app.core.job_dedup import (
    count_sources,
    count_sources_batch,
    find_canonical_match,
    resolve_canonical,
    resolve_canonical_batch,
)
from app.models.job import Job


def _job(source, external_id, title="Engineer", company="Acme", location="London", duplicate_of_job_id=None):
    return Job(
        source=source, external_id=external_id, title=title, company=company, location=location,
        description="Build things.", requirements=[], skills=[], url=f"https://example.com/{source}/{external_id}",
        duplicate_of_job_id=duplicate_of_job_id,
    )


def test_normalize_ignores_case_and_extra_whitespace(db_session):
    canonical = _job("adzuna", "1", title="Senior  Engineer", company="Acme  Ltd", location="  London ")
    db_session.add(canonical)
    db_session.commit()

    match = find_canonical_match(db_session, "indeed", "senior engineer", "acme ltd", "london")
    assert match.id == canonical.id


def test_no_match_when_triple_differs(db_session):
    db_session.add(_job("adzuna", "1", title="Senior Engineer", company="Acme", location="London"))
    db_session.commit()

    assert find_canonical_match(db_session, "indeed", "Senior Engineer", "Acme", "Manchester") is None


def test_ignores_non_canonical_rows(db_session):
    canonical = _job("adzuna", "1", title="Engineer", company="Acme", location="London")
    db_session.add(canonical)
    db_session.commit()
    duplicate = _job("indeed", "1", title="Engineer", company="Acme", location="London", duplicate_of_job_id=canonical.id)
    db_session.add(duplicate)
    db_session.commit()

    # A third source with the same triple must match the canonical, not the duplicate
    match = find_canonical_match(db_session, "reed", "Engineer", "Acme", "London")
    assert match.id == canonical.id


def test_no_match_when_same_source_even_with_matching_triple(db_session):
    db_session.add(_job("adzuna", "1", title="Engineer", company="Acme", location="London"))
    db_session.commit()

    assert find_canonical_match(db_session, "adzuna", "Engineer", "Acme", "London") is None


def test_resolve_canonical_returns_self_when_canonical(db_session):
    job = _job("adzuna", "1")
    db_session.add(job)
    db_session.commit()

    assert resolve_canonical(db_session, job).id == job.id


def test_resolve_canonical_follows_duplicate_pointer(db_session):
    canonical = _job("adzuna", "1")
    db_session.add(canonical)
    db_session.commit()
    duplicate = _job("indeed", "1", duplicate_of_job_id=canonical.id)
    db_session.add(duplicate)
    db_session.commit()

    assert resolve_canonical(db_session, duplicate).id == canonical.id


def test_count_sources_includes_canonical_and_all_duplicates(db_session):
    canonical = _job("adzuna", "1")
    db_session.add(canonical)
    db_session.commit()
    db_session.add(_job("indeed", "1", duplicate_of_job_id=canonical.id))
    db_session.add(_job("reed", "1", duplicate_of_job_id=canonical.id))
    db_session.commit()

    assert count_sources(db_session, canonical.id, viewer_user_id="viewer") == 3


def test_count_sources_is_one_for_a_job_with_no_duplicates(db_session):
    job = _job("adzuna", "1")
    db_session.add(job)
    db_session.commit()

    assert count_sources(db_session, job.id, viewer_user_id="viewer") == 1


def test_resolve_canonical_falls_back_to_self_when_pointed_to_row_is_gone(db_session):
    duplicate = _job("indeed", "1", duplicate_of_job_id="00000000-0000-0000-0000-000000000000")
    db_session.add(duplicate)
    db_session.commit()

    assert resolve_canonical(db_session, duplicate).id == duplicate.id


class _QueryCounter:
    def __init__(self, engine):
        self.count = 0
        self.engine = engine

    def __enter__(self):
        def _before_cursor_execute(*args, **kwargs):
            self.count += 1

        self._listener = _before_cursor_execute
        event.listen(self.engine, "before_cursor_execute", self._listener)
        return self

    def __exit__(self, *exc):
        event.remove(self.engine, "before_cursor_execute", self._listener)


def _setup_mixed_batch(db_session):
    """3 canonical jobs: one with no duplicates, one with 2 duplicates,
    one whose duplicate_of_job_id points at a since-deleted row."""
    plain = _job("adzuna", "plain")
    canonical_with_dupes = _job("adzuna", "canon")
    db_session.add_all([plain, canonical_with_dupes])
    db_session.commit()

    dup1 = _job("indeed", "canon", duplicate_of_job_id=canonical_with_dupes.id)
    dup2 = _job("reed", "canon", duplicate_of_job_id=canonical_with_dupes.id)
    orphan_dup = _job("indeed", "orphan", duplicate_of_job_id="00000000-0000-0000-0000-000000000000")
    db_session.add_all([dup1, dup2, orphan_dup])
    db_session.commit()

    # Mirrors upsert_jobs' own db.refresh() call on every job it returns --
    # real callers of resolve_canonical_batch/count_sources_batch always
    # get already-fresh (not expired-post-commit) instances, so attribute
    # access inside the batch functions doesn't trigger a per-instance
    # implicit-refresh SELECT that would silently defeat the batching.
    for job in (plain, canonical_with_dupes, dup1, dup2, orphan_dup):
        db_session.refresh(job)

    return plain, canonical_with_dupes, dup1, dup2, orphan_dup


def test_resolve_canonical_batch_matches_single_job_semantics(db_session):
    plain, canonical_with_dupes, dup1, dup2, orphan_dup = _setup_mixed_batch(db_session)

    resolved = resolve_canonical_batch(db_session, [plain, canonical_with_dupes, dup1, dup2, orphan_dup])

    assert resolved[plain.id].id == plain.id
    assert resolved[canonical_with_dupes.id].id == canonical_with_dupes.id
    assert resolved[dup1.id].id == canonical_with_dupes.id
    assert resolved[dup2.id].id == canonical_with_dupes.id
    assert resolved[orphan_dup.id].id == orphan_dup.id  # falls back to self, pointed-to row is gone


def test_resolve_canonical_batch_issues_one_query_regardless_of_job_count(db_session):
    _plain, canonical_with_dupes, dup1, dup2, _orphan = _setup_mixed_batch(db_session)
    jobs = [dup1, dup2, canonical_with_dupes]  # attributes pre-touched via _setup_mixed_batch's refresh()

    with _QueryCounter(db_session.get_bind()) as counter:
        resolve_canonical_batch(db_session, jobs)
    assert counter.count == 1


def test_count_sources_batch_matches_single_job_semantics(db_session):
    plain, canonical_with_dupes, _dup1, _dup2, _orphan = _setup_mixed_batch(db_session)

    counts = count_sources_batch(db_session, [plain.id, canonical_with_dupes.id], viewer_user_id="viewer")

    assert counts[plain.id] == 1
    assert counts[canonical_with_dupes.id] == 3


def test_count_sources_batch_matches_single_job_semantics_for_a_non_root_id(db_session):
    """count_sources_batch must match count_sources(db, X) for ANY X, not
    just true canonical/root ids -- a COALESCE(duplicate_of_job_id, id)
    GROUP BY (an earlier, wrong implementation) would file dup1 under
    canonical_with_dupes.id instead of dup1.id itself, undercounting
    dup1's own count_sources by 1 (it should still count itself)."""
    _plain, canonical_with_dupes, dup1, _dup2, _orphan = _setup_mixed_batch(db_session)

    assert count_sources(db_session, dup1.id, viewer_user_id="viewer") == 1  # matches count_sources's own OR semantics
    assert count_sources_batch(db_session, [dup1.id], viewer_user_id="viewer")[dup1.id] == 1


def test_count_sources_batch_issues_one_query_regardless_of_job_count(db_session):
    plain, canonical_with_dupes, _dup1, _dup2, _orphan = _setup_mixed_batch(db_session)
    ids = [plain.id, canonical_with_dupes.id]

    with _QueryCounter(db_session.get_bind()) as counter:
        count_sources_batch(db_session, ids, viewer_user_id="viewer")
    assert counter.count == 1


def test_count_sources_batch_empty_input_returns_empty_dict_no_query(db_session):
    with _QueryCounter(db_session.get_bind()) as counter:
        result = count_sources_batch(db_session, [], viewer_user_id="viewer")
    assert result == {}
    assert counter.count == 0


def test_count_sources_batch_excludes_another_users_private_duplicate(db_session):
    """A private import can become a duplicate of an otherwise-global
    canonical job (find_canonical_match's own documented scope_user_id
    rule), so an unscoped count would leak that private import's mere
    existence to every OTHER user viewing the canonical job, as a
    source_count one higher than what they're allowed to see -- regardless
    of viewer, an unscoped count_sources_batch/count_sources would return
    2 here. Scoped to a viewer who isn't the importer, it must stay 1."""
    canonical = _job("adzuna", "1")
    db_session.add(canonical)
    db_session.commit()
    private_dup = _job("external:owner-1", "row-1", duplicate_of_job_id=canonical.id)
    private_dup.imported_by_user_id = "owner-1"
    db_session.add(private_dup)
    db_session.commit()

    assert count_sources(db_session, canonical.id, viewer_user_id="someone-else") == 1
    assert count_sources_batch(db_session, [canonical.id], viewer_user_id="someone-else")[canonical.id] == 1

    # The importer themself still sees their own duplicate counted.
    assert count_sources(db_session, canonical.id, viewer_user_id="owner-1") == 2
    assert count_sources_batch(db_session, [canonical.id], viewer_user_id="owner-1")[canonical.id] == 2


def test_native_upsert_never_links_to_a_private_imported_job(db_session):
    from app.core.job_upsert import upsert_jobs
    from app.schemas.job import NormalizedJob
    import uuid
    from app.models.user import User, UserRole

    owner = User(id=str(uuid.uuid4()), email="owner@example.com", password_hash="x", full_name="Owner", role=UserRole.USER)
    db_session.add(owner)
    db_session.commit()

    # User's private import, canonical (duplicate_of_job_id is None).
    imported = NormalizedJob(
        external_id="row-1", source=f"external:{owner.id}", title="AI Engineer", company="Acme",
        location="London", description="Full JD.", url="https://example.com/apply",
        source_type="external_excel", imported_by_user_id=owner.id,
    )
    upsert_jobs(db_session, [imported])

    # A completely unrelated native Adzuna search returns the "same" job by
    # (title, company, location) -- this must NOT link to the private one.
    native = NormalizedJob(
        external_id="adzuna-1", source="adzuna", title="AI Engineer", company="Acme",
        location="London", description="Full JD.", url="https://adzuna.example/1",
    )
    result = upsert_jobs(db_session, [native])
    assert result[0].duplicate_of_job_id is None


def test_import_dedups_against_the_same_users_own_prior_import(db_session):
    from app.core.job_dedup import find_canonical_match
    from app.models.job import Job
    import uuid
    from app.models.user import User, UserRole

    owner = User(id=str(uuid.uuid4()), email="owner2@example.com", password_hash="x", full_name="Owner", role=UserRole.USER)
    db_session.add(owner)
    db_session.commit()

    prior = Job(
        source=f"external:{owner.id}", external_id="row-1", title="AI Engineer", company="Acme",
        location="London", description="Full JD.", url="https://example.com/apply",
        source_type="external_excel", imported_by_user_id=owner.id,
    )
    db_session.add(prior)
    db_session.commit()

    match = find_canonical_match(db_session, "external_csv_reimport", "AI Engineer", "Acme", "London", scope_user_id=owner.id)
    assert match is not None
    assert match.id == prior.id


def test_import_never_dedups_against_another_users_private_import(db_session):
    from app.core.job_dedup import find_canonical_match
    from app.models.job import Job
    import uuid
    from app.models.user import User, UserRole

    a = User(id=str(uuid.uuid4()), email="a@example.com", password_hash="x", full_name="A", role=UserRole.USER)
    b = User(id=str(uuid.uuid4()), email="b@example.com", password_hash="x", full_name="B", role=UserRole.USER)
    db_session.add_all([a, b])
    db_session.commit()

    a_job = Job(
        source=f"external:{a.id}", external_id="row-1", title="AI Engineer", company="Acme",
        location="London", description="Full JD.", url="https://example.com/apply",
        source_type="external_excel", imported_by_user_id=a.id,
    )
    db_session.add(a_job)
    db_session.commit()

    match = find_canonical_match(db_session, f"external:{b.id}", "AI Engineer", "Acme", "London", scope_user_id=b.id)
    assert match is None
