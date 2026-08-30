import uuid

import pytest
from fastapi import FastAPI, Depends
from fastapi.testclient import TestClient

from app.core.deps import get_current_user, require_csrf_header, require_role
from app.core.security import create_access_token
from app.database import get_db
from app.models.user import User, UserRole


@pytest.fixture()
def app_client(db_session):
    user = User(id=str(uuid.uuid4()), email="a@example.com", password_hash="x", full_name="A", role=UserRole.USER)
    admin = User(id=str(uuid.uuid4()), email="admin@example.com", password_hash="x", full_name="Admin", role=UserRole.ADMIN)
    db_session.add_all([user, admin])
    db_session.commit()

    app = FastAPI()

    @app.get("/whoami")
    def whoami(current=Depends(get_current_user)):
        return {"id": current.id}

    @app.get("/admin-only")
    def admin_only(current=Depends(require_role(UserRole.ADMIN))):
        return {"id": current.id}

    @app.post("/mutate", dependencies=[Depends(require_csrf_header)])
    def mutate():
        return {"ok": True}

    app.dependency_overrides[get_db] = lambda: db_session
    client = TestClient(app)
    return client, user, admin


def test_get_current_user_requires_cookie(app_client):
    client, user, admin = app_client
    resp = client.get("/whoami")
    assert resp.status_code == 401


def test_get_current_user_with_valid_cookie(app_client):
    client, user, admin = app_client
    token = create_access_token(user.id)
    client.cookies.set("access_token", token)
    resp = client.get("/whoami")
    assert resp.status_code == 200
    assert resp.json()["id"] == user.id


def test_require_role_blocks_wrong_role(app_client):
    client, user, admin = app_client
    token = create_access_token(user.id)
    client.cookies.set("access_token", token)
    resp = client.get("/admin-only")
    assert resp.status_code == 403


def test_require_role_allows_correct_role(app_client):
    client, user, admin = app_client
    token = create_access_token(admin.id)
    client.cookies.set("access_token", token)
    resp = client.get("/admin-only")
    assert resp.status_code == 200


def test_csrf_header_required(app_client):
    client, user, admin = app_client
    resp = client.post("/mutate")
    assert resp.status_code == 403
    resp = client.post("/mutate", headers={"X-Requested-With": "career-intel-frontend"})
    assert resp.status_code == 200
