from app.core.job_dedup import count_sources, find_canonical_match, resolve_canonical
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

    assert count_sources(db_session, canonical.id) == 3


def test_count_sources_is_one_for_a_job_with_no_duplicates(db_session):
    job = _job("adzuna", "1")
    db_session.add(job)
    db_session.commit()

    assert count_sources(db_session, job.id) == 1
