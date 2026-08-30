import pytest
from app.config import settings


def test_settings_load_from_env():
    assert settings.JWT_ALGORITHM == "HS256"
    assert settings.ACCESS_TOKEN_EXPIRE_MINUTES == 15
    assert settings.REFRESH_TOKEN_EXPIRE_DAYS == 7


def test_jwt_secret_too_short_raises(monkeypatch):
    import importlib
    monkeypatch.setenv("JWT_SECRET", "short")
    import app.config as config_module
    with pytest.raises(RuntimeError):
        importlib.reload(config_module)
    monkeypatch.setenv("JWT_SECRET", "test-secret-key-at-least-32-characters-long")
    importlib.reload(config_module)
