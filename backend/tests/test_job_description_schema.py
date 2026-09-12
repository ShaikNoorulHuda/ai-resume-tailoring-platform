import pytest
from pydantic import ValidationError

from app.schemas.job_description import JobDescriptionCreate


def test_accepts_text_only():
    payload = JobDescriptionCreate(text="Build things.")
    assert payload.text == "Build things."
    assert payload.url is None


def test_accepts_url_only():
    payload = JobDescriptionCreate(url="https://example.com/job")
    assert payload.url == "https://example.com/job"
    assert payload.text is None


def test_rejects_neither_text_nor_url():
    with pytest.raises(ValidationError, match="exactly one"):
        JobDescriptionCreate()


def test_rejects_both_text_and_url():
    with pytest.raises(ValidationError, match="exactly one"):
        JobDescriptionCreate(text="Build things.", url="https://example.com/job")


def test_accepts_optional_title():
    payload = JobDescriptionCreate(title="My Dream Job", text="Build things.")
    assert payload.title == "My Dream Job"


def test_text_at_max_length_accepted():
    payload = JobDescriptionCreate(text="x" * 50_000)
    assert len(payload.text) == 50_000


def test_text_over_max_length_rejected():
    with pytest.raises(ValidationError):
        JobDescriptionCreate(text="x" * 50_001)


def test_url_at_max_length_accepted():
    payload = JobDescriptionCreate(url="a" * 2048)
    assert len(payload.url) == 2048


def test_url_over_max_length_rejected():
    with pytest.raises(ValidationError):
        JobDescriptionCreate(url="a" * 2049)
