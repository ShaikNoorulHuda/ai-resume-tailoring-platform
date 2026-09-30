from app.core.version_edits import recompute_omitted, unbacked_terms

BASE = {
    "summary": "ML engineer using Python and PyTorch. Improved accuracy by 12%.",
    "experience": [{"title": "ML Engineer", "company": "Acme", "description": "Trained PyTorch models.\nBuilt Python APIs."}],
    "projects": ["Chatbot\nBuilt an NLP chatbot.\nAdded a Python API."],
    "skills": {"programming": ["Python"], "ai_ml": ["PyTorch", "NLP"]},
    "certifications": ["AWS Cert"], "achievements": [],
    "skill_evidence": {"e0": {"skills": ["Docker"], "notes": []}},
}
JD = {"required_skills": ["Kubernetes", "Python"], "technologies": ["Kubernetes"]}

GENERATED = {
    "summary": "ML engineer.",
    "key_skills": ["Python", "PyTorch"],
    "experience": [{"title": "ML Engineer", "company": "Acme", "description": "Trained PyTorch models.\nBuilt Python APIs."}],
    "projects": ["Chatbot\nBuilt an NLP chatbot.\nAdded a Python API."],
    "skills": {"programming": ["Python"], "ai_ml": ["PyTorch", "NLP"]},
    "certifications": ["AWS Cert"], "achievements": [],
}

ORIGINAL_OMITTED = [
    {"id": "project-1", "kind": "project", "title": "Recipe site", "content": "Recipe site\nMade a website.",
     "score": 0, "reason": "low_match", "detail": "matches 0 of 5 job keywords"},
    {"id": "skill-1", "kind": "skill", "title": "Excel", "content": "Excel", "score": 0,
     "reason": "budget", "detail": "not asked for by this job", "category": "tools"},
]


def test_unedited_profile_shows_original_omitted_list():
    assert recompute_omitted(ORIGINAL_OMITTED, GENERATED, GENERATED) == ORIGINAL_OMITTED


def test_added_back_item_leaves_the_list():
    edited = {**GENERATED, "projects": GENERATED["projects"] + ["Recipe site\nMade a website."]}
    ids = [o["id"] for o in recompute_omitted(ORIGINAL_OMITTED, GENERATED, edited)]
    assert ids == ["skill-1"]


def test_added_back_skill_matches_case_insensitively():
    edited = {**GENERATED, "skills": {**GENERATED["skills"], "tools": ["excel"]}}
    assert [o["id"] for o in recompute_omitted(ORIGINAL_OMITTED, GENERATED, edited)] == ["project-1"]


def test_deleted_items_appear_as_removed_by_you():
    edited = {
        **GENERATED,
        "projects": ["Chatbot\nBuilt an NLP chatbot."],
        "certifications": [],
        "key_skills": ["Python"],
    }
    removed = [o for o in recompute_omitted(ORIGINAL_OMITTED, GENERATED, edited) if o["reason"] == "removed_by_you"]
    by_kind = {o["kind"]: o for o in removed}
    assert by_kind["project_bullet"]["content"] == "Added a Python API."
    assert by_kind["project_bullet"]["parent"] == {"kind": "project", "title": "Chatbot"}
    assert by_kind["certification"]["content"] == "AWS Cert"
    assert by_kind["key_skill"]["content"] == "PyTorch"


def test_deleted_project_and_job_are_whole_items():
    edited = {**GENERATED, "projects": [], "experience": []}
    removed = {o["kind"]: o for o in recompute_omitted([], GENERATED, edited)}
    assert removed["project"]["content"] == GENERATED["projects"][0]
    assert removed["experience"]["entry"] == GENERATED["experience"][0]
    assert removed["experience"]["title"] == "ML Engineer – Acme"


def test_warns_on_jd_keyword_not_in_base_resume():
    edited = {**GENERATED, "experience": [{**GENERATED["experience"][0], "description": "Trained PyTorch models on Kubernetes."}]}
    warnings = unbacked_terms(edited, BASE, JD)
    assert {"where": "experience[0].bullets[0]", "term": "Kubernetes", "kind": "term"} in warnings


def test_warns_on_tech_like_token_not_in_base_resume():
    edited = {**GENERATED, "summary": "ML engineer using TensorFlow."}
    assert {"where": "summary", "term": "TensorFlow", "kind": "term"} in unbacked_terms(edited, BASE, None)


def test_attested_skill_is_not_flagged():
    edited = {**GENERATED, "summary": "ML engineer using Docker and PyTorch."}
    assert unbacked_terms(edited, BASE, JD) == []


def test_warns_on_invented_number_but_not_on_existing_one():
    edited = {**GENERATED, "summary": "Improved accuracy by 12% and cut costs by 40%."}
    warnings = unbacked_terms(edited, BASE, JD)
    assert {"where": "summary", "term": "40", "kind": "number"} in warnings
    assert not any(w["term"] == "12" for w in warnings)


def test_no_base_resume_means_no_warnings():
    assert unbacked_terms({**GENERATED, "summary": "Kubernetes TensorFlow 99%"}, None, JD) == []


def test_serializer_recomputes_omitted_for_edited_versions():
    from types import SimpleNamespace
    from datetime import datetime, timezone
    from app.core.version_serializers import _serialize_version

    edited = {**GENERATED, "projects": GENERATED["projects"] + ["Recipe site\nMade a website."]}
    version = SimpleNamespace(
        id="v", job_description_id="j", version_number=1, match_result={}, ats_score={},
        created_at=datetime.now(timezone.utc), structured_profile=edited, generated_profile=GENERATED,
        tailoring_report={"selection": {"kept": [], "omitted": ORIGINAL_OMITTED, "fit_failed": False}},
        page_count=2, edited_at=datetime.now(timezone.utc),
    )
    body = _serialize_version(version, "Role")
    assert [o["id"] for o in body["tailoring_report"]["selection"]["omitted"]] == ["skill-1"]
    assert [o["id"] for o in version.tailoring_report["selection"]["omitted"]] == ["project-1", "skill-1"]


def _version(report, edited=None, generated=GENERATED):
    from types import SimpleNamespace
    from datetime import datetime, timezone

    return SimpleNamespace(
        id="v", job_description_id="j", version_number=1, match_result={}, ats_score={},
        created_at=datetime.now(timezone.utc), structured_profile=edited if edited is not None else GENERATED,
        generated_profile=generated, tailoring_report=report, page_count=2, edited_at=datetime.now(timezone.utc),
    )


def test_serializer_offers_removed_items_for_versions_tailored_before_selection():
    from app.core.version_serializers import _serialize_version

    edited = {**GENERATED, "certifications": []}
    report = {"summary": "kept_source", "bullets_total": 2, "evidenced_terms": []}
    version = _version(report, edited)
    omitted = _serialize_version(version, "Role")["tailoring_report"]["selection"]["omitted"]
    assert [(o["kind"], o["content"], o["reason"]) for o in omitted] == [("certification", "AWS Cert", "removed_by_you")]
    assert _serialize_version(version, "Role")["tailoring_report"]["bullets_total"] == 2
    assert "selection" not in version.tailoring_report  # the stored report is never written to


def test_serializer_offers_removed_items_when_the_report_is_missing():
    from app.core.version_serializers import _serialize_version

    version = _version(None, {**GENERATED, "certifications": []})
    view = _serialize_version(version, "Role")["tailoring_report"]
    assert [o["content"] for o in view["selection"]["omitted"]] == ["AWS Cert"]
    assert version.tailoring_report is None


def test_serializer_leaves_unedited_reports_alone():
    from app.core.version_serializers import _serialize_version

    assert _serialize_version(_version(None, generated=None), "Role")["tailoring_report"] is None
    report = {"summary": "kept_source"}
    assert _serialize_version(_version(report, generated=None), "Role")["tailoring_report"] == report
