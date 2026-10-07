"""Migration 0017: stored bare-line bullets become "• "-marked, without
changing how any already-readable description splits."""

import contextlib
import importlib.util
import json
import os
import tempfile
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

import app.config
from app.core.resume_text import split_bullets, split_project

_PATH = Path(__file__).resolve().parents[1] / "migrations" / "versions" / "0017_mark_stored_bullets.py"
_spec = importlib.util.spec_from_file_location("migration_0017", _PATH)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)


def test_bare_lines_become_one_bullet_each():
    assert m.mark_bullets("Built Airflow pipelines\nLed the dbt migration", True) == (
        "• Built Airflow pipelines\n• Led the dbt migration"
    )


def test_already_marked_text_is_unchanged():
    marked = "• Built Airflow pipelines\n• Led the dbt migration"
    assert m.mark_bullets(marked, True) == marked
    assert m.mark_bullets(marked, False) == marked


def test_raw_glyph_text_keeps_the_glyph_aware_reading():
    raw = "• Developed NLP models using Python, supporting data-driven\ndecision systems.\n• Worked with pipelines"
    assert split_bullets(m.mark_bullets(raw, True)) == split_bullets(raw)


def test_bare_project_body_in_a_resume_keeps_todays_reading():
    project = "Chatbot\nBuilt a retrieval pipeline for the support\nteam using embeddings."
    assert split_project(m.mark_project(project, False)) == split_project(project)


def test_bare_project_body_in_a_version_is_one_bullet_per_line():
    assert split_project(m.mark_project("Chatbot\nBuilt the API\nWrote the docs", True)) == (
        "Chatbot", ["Built the API", "Wrote the docs"],
    )


def test_empty_and_odd_values_pass_through():
    assert m.mark_bullets(None, True) is None
    assert m.mark_bullets("  \n ", True) is None
    assert m.mark_project("Title only", True) == "Title only"
    assert m.mark_profile({"experience": None, "projects": [3]}, True) == {"experience": None, "projects": [3]}


def test_marking_is_idempotent():
    profile = {
        "experience": [{"title": "DE", "description": "Built pipelines\nLed migration"}],
        "projects": ["Chatbot\nBuilt the API\nWrote docs"],
        "skills": {"programming": ["Python"]},
    }
    once = m.mark_profile(profile, True)
    assert m.mark_profile(once, True) == once
    assert once["skills"] == profile["skills"]


@contextlib.contextmanager
def _scratch_db(monkeypatch):
    # Same reasoning as test_perf_indexes._scratch_sqlite_url: patch the
    # settings object app.config holds right now, which env.py reads.
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    os.remove(path)
    url = f"sqlite:///{path}"
    monkeypatch.setattr(app.config.settings, "DATABASE_URL", url)
    try:
        yield url
    finally:
        with contextlib.suppress(OSError):
            os.remove(path)


def test_upgrade_rewrites_resumes_and_versions(monkeypatch):
    with _scratch_db(monkeypatch) as url:
        cfg = Config("alembic.ini")
        command.upgrade(cfg, "f7c2e8a9d104")

        profile = {
            "experience": [{"title": "DE", "description": "Built pipelines\nLed migration"}],
            "projects": ["Chatbot\nBuilt the API\nWrote docs"],
        }
        engine = create_engine(url)
        try:
            with engine.begin() as conn:
                conn.execute(text(
                    "INSERT INTO users (id, email, password_hash, full_name, role, is_active, created_at, updated_at) "
                    "VALUES ('u1', 'a@example.com', 'x', 'A', 'user', 1, '2026-01-01', '2026-01-01')"
                ))
                conn.execute(text(
                    "INSERT INTO resumes (id, user_id, original_filename, file_type, file_size_bytes, storage_path, "
                    "structured_profile, uploaded_at, updated_at) "
                    "VALUES ('r1', 'u1', 'cv.pdf', 'pdf', 1, 'p', :p, '2026-01-01', '2026-01-01')"
                ), {"p": json.dumps(profile)})
                conn.execute(text(
                    "INSERT INTO job_descriptions (id, user_id, title, source, raw_text, created_at) "
                    "VALUES ('j1', 'u1', 'Job', 'paste', 'text', '2026-01-01')"
                ))
                conn.execute(text(
                    "INSERT INTO resume_versions (id, user_id, job_description_id, version_number, structured_profile, "
                    "ats_score, match_result, generated_profile, pdf_storage_path, created_at) "
                    "VALUES ('v1', 'u1', 'j1', 1, :p, '{}', '{}', :p, 'p', '2026-01-01')"
                ), {"p": json.dumps(profile)})
        finally:
            engine.dispose()

        command.upgrade(cfg, "head")

        engine = create_engine(url)
        try:
            with engine.connect() as conn:
                resume = json.loads(conn.execute(text("SELECT structured_profile FROM resumes")).scalar_one())
                version, generated = conn.execute(
                    text("SELECT structured_profile, generated_profile FROM resume_versions")
                ).one()
        finally:
            engine.dispose()

        for stored in (resume, json.loads(version), json.loads(generated)):
            assert split_bullets(stored["experience"][0]["description"]) == ["Built pipelines", "Led migration"]
        # Resume projects keep today's reading (raw text); version projects are one bullet per line.
        assert split_project(resume["projects"][0]) == ("Chatbot", ["Built the API Wrote docs"])
        assert split_project(json.loads(version)["projects"][0]) == ("Chatbot", ["Built the API", "Wrote docs"])
