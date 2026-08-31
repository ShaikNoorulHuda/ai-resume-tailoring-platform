"""End-to-end resume lifecycle test through the real assembled app.

All other resume tests mount `resume_router` in an isolated bare `FastAPI()`
instance and never exercise `app.main`'s security-headers middleware, its
HTTPException -> envelope handler, or CORS. This test reuses the
`real_app_client` fixture (see test_app_wiring.py) to prove the seam between
this branch's routes and the real app: register -> upload -> get -> put ->
download -> delete, through the actual app instance.
"""

from tests.test_app_wiring import real_app_client  # noqa: F401  (reuse the shared fixture)

CSRF = {"X-Requested-With": "career-intel-frontend"}


def test_resume_lifecycle_through_real_app(real_app_client, tmp_path):
    client = real_app_client

    # real_app_client only overrides get_db — without overriding get_storage
    # too, this test would write through the real LocalStorage singleton
    # into the actual backend/uploads directory on disk. Redirect storage to
    # a throwaway directory the same way the isolated resume tests do.
    from app.core.storage import LocalStorage, get_storage

    storage_dir = tmp_path / "resume-e2e-storage"
    client.app.dependency_overrides[get_storage] = lambda: LocalStorage(str(storage_dir))

    # 1. Register a user and upload a small TXT resume.
    register_resp = client.post(
        "/api/auth/register",
        json={"email": "resume-e2e@example.com", "password": "supersecret123", "full_name": "E2E User"},
    )
    assert register_resp.status_code == 201

    resume_bytes = b"Jane Doe\nSKILLS\nPython, SQL"
    upload_resp = client.post(
        "/api/resume/upload",
        files={"file": ("resume.txt", resume_bytes, "text/plain")},
        headers=CSRF,
    )
    assert upload_resp.status_code == 200
    upload_body = upload_resp.json()["data"]
    assert upload_body["structured_profile"] is not None

    # 2. GET /api/resume — uploaded data comes back, security headers present.
    get_resp = client.get("/api/resume")
    assert get_resp.status_code == 200
    assert get_resp.headers.get("x-content-type-options") == "nosniff"
    get_body = get_resp.json()["data"]
    assert get_body["file_type"] == "txt"
    assert get_body["structured_profile"] is not None

    # 3. PUT /api/resume with a complete, valid ResumeProfile shape.
    edited_profile = {
        "personal_information": {"name": "Jane Doe", "email": "jane@example.com", "phone": "555-0100"},
        "summary": "Experienced engineer",
        "education": [
            {
                "degree": "B.Sc. Computer Science",
                "institution": "State University",
                "start_date": "2015",
                "end_date": "2019",
            }
        ],
        "experience": [
            {
                "title": "Software Engineer",
                "company": "Acme Corp",
                "start_date": "2019",
                "end_date": "2023",
                "description": "Built things.",
            }
        ],
        "projects": ["Side project"],
        "skills": {
            "programming": ["Python"],
            "data": ["SQL"],
            "cloud": ["AWS"],
            "ai_ml": [],
            "databases": ["Postgres"],
            "tools": ["Git"],
        },
        "certifications": ["Cert A"],
        "languages": ["English"],
        "achievements": ["Shipped feature X"],
    }
    put_resp = client.put(
        "/api/resume",
        json={"structured_profile": edited_profile},
        headers=CSRF,
    )
    assert put_resp.status_code == 200
    put_body = put_resp.json()["data"]
    assert put_body["structured_profile"]["summary"] == "Experienced engineer"
    assert put_body["field_provenance"] is None

    # 4. GET /api/resume/download — bytes match what was uploaded.
    download_resp = client.get("/api/resume/download")
    assert download_resp.status_code == 200
    assert download_resp.content == resume_bytes

    # 5. DELETE /api/resume, then GET /api/resume returns null data.
    delete_resp = client.delete("/api/resume", headers=CSRF)
    assert delete_resp.status_code == 200
    assert delete_resp.json()["data"]["deleted"] is True

    final_get_resp = client.get("/api/resume")
    assert final_get_resp.status_code == 200
    assert final_get_resp.json() == {"data": None, "error": None}
