import copy

from app.core.version_edits import recompute_omitted
from app.models.resume_version import ResumeVersion


def _report_view(version: ResumeVersion) -> dict | None:
    """The stored report, with `selection.omitted` recomputed against the
    user's edits (the stored report itself is never mutated). A version
    tailored before selection existed (no `selection`, or no report at all)
    still gets its "removed by you" items — its original list is just empty."""
    report = version.tailoring_report
    if version.generated_profile is None:
        return report
    view = copy.deepcopy(report) if report else {}
    selection = view.get("selection") or {"kept": [], "omitted": [], "fit_failed": False}
    selection["omitted"] = recompute_omitted(
        selection.get("omitted") or [], version.generated_profile, version.structured_profile
    )
    view["selection"] = selection
    return view


def _summarize_version(version: ResumeVersion, job_title: str) -> dict:
    return {
        "id": version.id,
        "job_description_id": version.job_description_id,
        "job_title": job_title,
        "version_number": version.version_number,
        "overall_score": version.match_result.get("overall_score"),
        "ats_score": version.ats_score.get("score"),
        "created_at": version.created_at.isoformat(),
    }


def _serialize_version(version: ResumeVersion, job_title: str) -> dict:
    return {
        **_summarize_version(version, job_title),
        "structured_profile": version.structured_profile,
        "match_result": version.match_result,
        "ats_result": version.ats_score,
        "tailoring_report": _report_view(version),
        "page_count": version.page_count,
        "edited_at": version.edited_at.isoformat() if version.edited_at else None,
        "is_edited": version.generated_profile is not None,
    }
