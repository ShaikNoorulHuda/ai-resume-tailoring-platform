import os
import uuid
from abc import ABC, abstractmethod

from app.config import settings


class StorageProvider(ABC):
    @abstractmethod
    def save(self, content: bytes, extension: str) -> str:
        """Persists `content` under a name using the given extension
        (e.g. "pdf", no leading dot — caller must pass an already-validated
        value, never anything derived from client-supplied filenames) and
        returns a storage_path that later identifies it for read/delete."""
        raise NotImplementedError

    @abstractmethod
    def read(self, storage_path: str) -> bytes:
        raise NotImplementedError

    @abstractmethod
    def delete(self, storage_path: str) -> None:
        """No-op if the path doesn't exist — deletion is idempotent."""
        raise NotImplementedError


class LocalStorage(StorageProvider):
    def __init__(self, base_dir: str):
        self.base_dir = base_dir
        os.makedirs(self.base_dir, exist_ok=True)

    def save(self, content: bytes, extension: str) -> str:
        stored_name = f"{uuid.uuid4()}.{extension}"
        path = os.path.join(self.base_dir, stored_name)
        with open(path, "wb") as f:
            f.write(content)
        return stored_name

    def read(self, storage_path: str) -> bytes:
        path = os.path.join(self.base_dir, storage_path)
        with open(path, "rb") as f:
            return f.read()

    def delete(self, storage_path: str) -> None:
        path = os.path.join(self.base_dir, storage_path)
        if os.path.exists(path):
            os.remove(path)


storage = LocalStorage(settings.UPLOAD_DIR)


def get_storage() -> StorageProvider:
    """FastAPI dependency — routes take `Depends(get_storage)` rather
    than importing `storage` directly, so tests can override it with a
    temp-directory instance the same way `get_db` is overridden with a
    test session, instead of writing test fixture files into the real
    backend/uploads directory."""
    return storage
