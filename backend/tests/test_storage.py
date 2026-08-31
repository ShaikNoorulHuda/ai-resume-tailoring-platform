import os
import tempfile

import pytest

from app.core.storage import LocalStorage


@pytest.fixture()
def local_storage():
    with tempfile.TemporaryDirectory() as tmp_dir:
        yield LocalStorage(tmp_dir)


def test_save_and_read_roundtrip(local_storage):
    path = local_storage.save(b"hello world", "resume.txt")
    assert local_storage.read(path) == b"hello world"


def test_save_generates_unique_paths_for_same_filename(local_storage):
    path_a = local_storage.save(b"content a", "resume.pdf")
    path_b = local_storage.save(b"content b", "resume.pdf")
    assert path_a != path_b
    assert local_storage.read(path_a) == b"content a"
    assert local_storage.read(path_b) == b"content b"


def test_delete_removes_file(local_storage):
    path = local_storage.save(b"content", "resume.docx")
    local_storage.delete(path)
    with pytest.raises(FileNotFoundError):
        local_storage.read(path)


def test_delete_is_idempotent_on_missing_file(local_storage):
    local_storage.delete("does-not-exist.pdf")  # must not raise


def test_get_storage_returns_the_module_singleton():
    from app.core.storage import get_storage, storage

    assert get_storage() is storage
