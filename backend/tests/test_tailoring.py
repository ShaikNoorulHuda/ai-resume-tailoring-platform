import json

import pytest

from app.core.evidence import EvidenceContext, check_grounded, content_tokens
from app.core.llm_provider import LLMProvider
from app.core.resume_text import profile_full_text, split_bullets
from app.core.tailoring import (
    TailoringError,
    _merge,
    _parse_json_object,
    generate_tailored_profile,
    validate_no_fabrication,
)

SOURCE_PROFILE = {
    "personal_information": {"name": "Jane Doe", "email": "jane@example.com", "phone": "555-1234"},
    "summary": "Backend engineer building Python APIs and data pipelines for analytics teams.",
    "education": [
        {"degree": "BS Computer Science", "institution": "State University", "start_date": "2016", "end_date": "2020"},
    ],
    "experience": [
        {
            "title": "Engineer", "company": "Acme", "start_date": "2020", "end_date": "Present",
            "description": "Built REST APIs in Python for the billing platform.\nMaintained PostgreSQL schemas and nightly ETL jobs.",
        },
        {
            "title": "Junior Engineer", "company": "Beta Corp", "start_date": "2018", "end_date": "2020",
            "description": "Wrote unit tests for the checkout service in Go.",
        },
    ],
    "projects": ["CLI tool | 2019\nBuilt a command line tool in Go for log parsing.", "Blog scraper | 2018\nWrote a Python scraper for blog archives."],
    "skills": {"programming": ["Python", "Go"], "cloud": ["AWS"], "data": ["ETL"], "ai_ml": [], "databases": ["PostgreSQL"], "tools": []},
    "certifications": ["AWS Certified Developer"],
    "languages": ["English"],
    "achievements": ["Employee of the month"],
}

JD = {
    "required_skills": ["Python", "REST APIs", "Kubernetes"],
    "preferred_skills": [],
    "responsibilities": ["Design and build REST APIs"],
    "qualifications": [],
    "experience_requirements": [],
    "education_requirements": [],
    "technologies": ["Python", "Kubernetes", "Terraform"],
    "certifications": [],
    "keywords": ["backend engineering"],
    "soft_skills": [],
}


def _llm(**overrides) -> dict:
    base = {
        "summary": "Backend engineer who builds Python REST APIs and ETL data pipelines for analytics teams.",
        "experience": [
            {"index": 0, "bullets": [
                "Developed REST APIs in Python powering the billing platform.",
                "Maintained PostgreSQL schemas and nightly ETL jobs for analytics.",
            ]},
            {"index": 1, "bullets": ["Wrote unit tests in Go for the checkout service."]},
        ],
        "projects": [
            {"index": 0, "bullets": ["Built a Go command line tool for log parsing."]},
            {"index": 1, "bullets": ["Wrote a Python scraper for blog archives."]},
        ],
        "projects_order": [1, 0],
        "skills": {"programming": ["Python", "Go"], "cloud": ["AWS"], "data": ["ETL"], "ai_ml": [], "databases": ["PostgreSQL"], "tools": []},
    }
    base.update(overrides)
    return base


# ---------------------------------------------------------------- _merge


def test_merge_rejects_a_bullet_rewrite_that_drops_a_job_keyword_the_source_had():
    # "REST" is in the source bullet and the job ad; a rewrite that loses it
    # makes the resume a worse match, so the source bullet stays.
    llm = _llm(experience=[
        {"index": 0, "bullets": [
            "Developed Python APIs for the billing platform.",
            "Maintained PostgreSQL schemas and nightly ETL jobs for analytics.",
        ]},
        {"index": 1, "bullets": ["Wrote unit tests in Go for the checkout service."]},
    ])
    merged, report = _merge(SOURCE_PROFILE, llm, jd_analysis=JD)
    bullets = split_bullets(merged["experience"][0]["description"])
    assert bullets[0] == "Built REST APIs in Python for the billing platform."
    assert bullets[1] == "Maintained PostgreSQL schemas and nightly ETL jobs for analytics."
    rejected = [r for r in report["rejections"] if r["where"] == "experience[0].bullet[0]"]
    assert rejected and any("drops job-ad words" in reason for reason in rejected[0]["reasons"])


def test_merge_rejects_a_summary_that_drops_a_job_keyword_the_source_had():
    llm = _llm(summary="Backend engineer who builds APIs and ETL data pipelines for analytics teams.")
    merged, report = _merge(SOURCE_PROFILE, llm, jd_analysis=JD)
    assert merged["summary"] == SOURCE_PROFILE["summary"]
    assert report["summary"] == "kept_source"


def test_merge_uses_grounded_rewrites_and_keeps_locked_fields():
    merged, report = _merge(SOURCE_PROFILE, _llm(), jd_analysis=JD)
    assert merged["experience"][0]["company"] == "Acme"
    assert merged["experience"][0]["start_date"] == "2020"
    assert split_bullets(merged["experience"][0]["description"])[0] == "Developed REST APIs in Python powering the billing platform."
    assert merged["summary"].startswith("Backend engineer who builds Python REST APIs")
    assert report["summary"] == "rewritten"
    assert report["bullets_rewritten"] == 5
    assert report["bullets_kept_source"] == 0
    assert report["rejections"] == []


def test_merge_never_drops_experience_or_education_even_if_llm_omits_them():
    merged, _ = _merge(SOURCE_PROFILE, _llm(experience=[]), jd_analysis=JD)
    assert [e["company"] for e in merged["experience"]] == ["Acme", "Beta Corp"]
    assert merged["education"] == SOURCE_PROFILE["education"]
    # bullets fall back to source verbatim
    assert split_bullets(merged["experience"][0]["description"]) == split_bullets(SOURCE_PROFILE["experience"][0]["description"])


def test_merge_keeps_experience_in_source_order_regardless_of_llm():
    llm = _llm()
    llm["experience"].reverse()
    merged, _ = _merge(SOURCE_PROFILE, llm, jd_analysis=JD)
    assert [e["company"] for e in merged["experience"]] == ["Acme", "Beta Corp"]


def test_merge_rejects_bullet_wired_to_the_wrong_employer():
    # The Acme bullets show up under Beta Corp: content shares nothing with
    # Beta Corp's own entry, so the rewrite is refused and source stays.
    llm = _llm(experience=[
        {"index": 1, "bullets": ["Developed REST APIs in Python powering the billing platform."]},
    ])
    merged, report = _merge(SOURCE_PROFILE, llm, jd_analysis=JD)
    assert split_bullets(merged["experience"][1]["description"]) == ["Wrote unit tests for the checkout service in Go."]
    assert any(r["where"].startswith("experience[1]") for r in report["rejections"])


def test_merge_rejects_bullet_that_claims_unevidenced_jd_technology():
    llm = _llm(experience=[
        {"index": 0, "bullets": [
            "Built REST APIs in Python and deployed them on Kubernetes with Terraform.",
            "Maintained PostgreSQL schemas and nightly ETL jobs.",
        ]},
    ])
    merged, report = _merge(SOURCE_PROFILE, llm, jd_analysis=JD)
    bullets = split_bullets(merged["experience"][0]["description"])
    assert bullets[0] == "Built REST APIs in Python for the billing platform."  # source kept
    assert bullets[1] == "Maintained PostgreSQL schemas and nightly ETL jobs."
    reasons = " ".join(" ".join(r["reasons"]) for r in report["rejections"])
    assert "kubernete" in reasons and "terraform" in reasons  # stemmed tokens


def test_merge_rejects_technology_borrowed_from_another_part_of_the_resume():
    # PostgreSQL is a real skill and was used at Acme, but the Beta Corp
    # entry never mentions it -- claiming PostgreSQL work at Beta Corp is a
    # new fact, not a rewrite.
    llm = _llm(experience=[
        {"index": 1, "bullets": ["Wrote unit tests in Go for the checkout service against PostgreSQL."]},
    ])
    merged, report = _merge(SOURCE_PROFILE, llm, jd_analysis=JD)
    assert split_bullets(merged["experience"][1]["description"]) == ["Wrote unit tests for the checkout service in Go."]
    assert any("this entry itself never mentions" in " ".join(r["reasons"]) for r in report["rejections"])


def test_check_grounded_allows_technology_named_in_the_entry_heading_or_sibling_bullet():
    ctx = EvidenceContext.build(profile_full_text(SOURCE_PROFILE), JD)
    entry = "CLI tool | 2019 Built a command line tool in Go for log parsing."
    assert check_grounded(ctx, "Developed a Go command line tool for log parsing.", source_entry_text=entry).ok


def test_evidence_map_lets_an_attested_skill_appear_in_that_entry_only():
    # The user confirms PostgreSQL was used at Beta Corp -> allowed there,
    # still rejected at a project that has no such attestation.
    profile = {**SOURCE_PROFILE, "skill_evidence": {"e1": {"skills": ["PostgreSQL"], "notes": []}}}
    llm = _llm(
        experience=[{"index": 1, "bullets": ["Wrote unit tests in Go for the checkout service against PostgreSQL."]}],
        projects=[{"index": 0, "bullets": ["Built a Go command line tool for PostgreSQL log parsing."]}],
    )
    merged, report = _merge(profile, llm, jd_analysis=JD)
    assert split_bullets(merged["experience"][1]["description"]) == [
        "Wrote unit tests in Go for the checkout service against PostgreSQL."
    ]
    assert "PostgreSQL" not in merged["projects"][1]  # CLI tool project (order [1, 0] puts it second)
    assert any(r["where"].startswith("projects[0]") for r in report["rejections"])
    assert merged["skill_evidence"] == profile["skill_evidence"]


def test_evidence_notes_become_source_bullets_and_reach_the_prompt():
    profile = {
        **SOURCE_PROFILE,
        "skill_evidence": {"e0": {"skills": ["AWS"], "notes": ["Deployed the billing API to AWS Lambda behind an API gateway."]}},
    }
    ctx = EvidenceContext.build(profile_full_text(profile), JD)
    from app.core.tailoring import _units

    e0 = next(u for u in _units(profile) if u["entry"]["id"] == "e0")
    assert e0["entry"]["skills_used_here"] == ["AWS"]
    assert [b["id"] for b in e0["bullets"]] == ["e0.0", "e0.1", "e0.2"]
    assert e0["bullets"][2]["text"].startswith("Deployed the billing API to AWS Lambda")
    # with no LLM output at all, the note still lands in the tailored resume verbatim
    merged, _ = _merge(profile, {}, ctx)
    assert split_bullets(merged["experience"][0]["description"])[2].startswith("Deployed the billing API")
    assert validate_no_fabrication(merged, profile) == []


def test_merge_rejects_invented_numbers():
    llm = _llm(experience=[
        {"index": 0, "bullets": [
            "Built REST APIs in Python for the billing platform, cutting latency by 40%.",
            "Maintained PostgreSQL schemas and nightly ETL jobs.",
        ]},
    ])
    merged, report = _merge(SOURCE_PROFILE, llm, jd_analysis=JD)
    assert "40" not in merged["experience"][0]["description"]
    assert any("numbers" in " ".join(r["reasons"]) for r in report["rejections"])


def test_merge_rejects_summary_copied_from_the_jd():
    llm = _llm(summary="Kubernetes and Terraform expert specialising in backend engineering at scale.")
    merged, report = _merge(SOURCE_PROFILE, llm, jd_analysis=JD)
    assert merged["summary"] == SOURCE_PROFILE["summary"]
    assert report["summary"] == "kept_source"


def test_merge_rejects_filler_wording():
    llm = _llm(summary="Passionate, results-driven backend engineer building Python APIs and data pipelines.")
    merged, report = _merge(SOURCE_PROFILE, llm, jd_analysis=JD)
    assert merged["summary"] == SOURCE_PROFILE["summary"]
    assert any("filler" in " ".join(r["reasons"]) for r in report["rejections"])


def test_merge_aligns_bullets_by_content_when_llm_reorders_or_drops_one():
    llm = _llm(experience=[
        {"index": 0, "bullets": ["Maintained PostgreSQL schemas and nightly ETL jobs for analytics."]},  # only the 2nd bullet, alone
    ])
    merged, report = _merge(SOURCE_PROFILE, llm, jd_analysis=JD)
    bullets = split_bullets(merged["experience"][0]["description"])
    assert bullets == [
        "Built REST APIs in Python for the billing platform.",
        "Maintained PostgreSQL schemas and nightly ETL jobs for analytics.",
    ]
    assert report["bullets_rewritten"] == 3  # this one + the two untouched project bullets
    assert any(r["where"] == "experience[0].bullet[0]" and r["text"] is None for r in report["rejections"])


def test_merge_projects_keep_titles_and_follow_llm_order():
    merged, _ = _merge(SOURCE_PROFILE, _llm(), jd_analysis=JD)
    assert merged["projects"][0].startswith("Blog scraper | 2018\n")
    assert merged["projects"][1].startswith("CLI tool | 2019\n")
    assert "Built a Go command line tool for log parsing." in merged["projects"][1]


def test_merge_projects_order_falls_back_to_source_when_not_a_permutation():
    merged, _ = _merge(SOURCE_PROFILE, _llm(projects_order=[0, 0, 7]), jd_analysis=JD)
    assert merged["projects"][0].startswith("CLI tool")


def test_merge_skills_drop_invented_and_restore_forgotten():
    llm = _llm(skills={"programming": ["Python", "Rust"], "cloud": [], "data": [], "ai_ml": [], "databases": [], "tools": ["AWS"]})
    merged, report = _merge(SOURCE_PROFILE, llm, jd_analysis=JD)
    flat = {s for values in merged["skills"].values() for s in values}
    assert flat == {"Python", "Go", "AWS", "ETL", "PostgreSQL"}
    assert merged["skills"]["tools"] == ["AWS"]  # recategorised as the LLM asked
    assert report["skills_dropped_as_invented"] == ["Rust"]
    assert set(report["skills_restored"]) == {"Go", "ETL", "PostgreSQL"}


def test_merge_with_empty_llm_output_is_the_source_resume():
    merged, report = _merge(SOURCE_PROFILE, {}, jd_analysis=JD)
    assert merged["summary"] == SOURCE_PROFILE["summary"]
    assert [e["company"] for e in merged["experience"]] == ["Acme", "Beta Corp"]
    assert merged["education"] == SOURCE_PROFILE["education"]
    assert len(merged["projects"]) == 2
    assert {s for v in merged["skills"].values() for s in v} == {"Python", "Go", "AWS", "ETL", "PostgreSQL"}
    assert report["bullets_kept_source"] == report["bullets_total"]


def test_merge_locked_fields_ignore_rogue_llm_keys():
    llm = _llm()
    llm["personal_information"] = {"name": "Someone Else"}
    llm["certifications"] = ["Fake Cert"]
    llm["education"] = [{"degree": "PhD"}]
    merged, _ = _merge(SOURCE_PROFILE, llm, jd_analysis=JD)
    assert merged["personal_information"] == SOURCE_PROFILE["personal_information"]
    assert merged["certifications"] == SOURCE_PROFILE["certifications"]
    assert merged["education"] == SOURCE_PROFILE["education"]


@pytest.mark.asyncio
async def test_generate_keeps_good_units_when_one_call_fails():
    good = _llm()
    rewritten = {  # source text -> rewritten text, as the per-entry calls would answer
        "Built REST APIs in Python for the billing platform.": good["experience"][0]["bullets"][0],
        "Maintained PostgreSQL schemas and nightly ETL jobs.": good["experience"][0]["bullets"][1],
        "Wrote unit tests for the checkout service in Go.": good["experience"][1]["bullets"][0],
    }

    class Flaky(LLMProvider):
        async def complete(self, *, system: str, user: str, max_tokens: int = 1024, json_mode: bool = False) -> str:
            payload = json.loads(user)
            if "entry" in payload:
                if payload["entry"]["id"] == "e1":
                    raise RuntimeError("boom")
                return json.dumps({"bullets": [{"id": b["id"], "text": rewritten.get(b["text"], b["text"])} for b in payload["bullets"]]})
            return json.dumps({"summary": good["summary"], "skills": good["skills"], "projects_order": good["projects_order"]})

    profile, report = await generate_tailored_profile(Flaky(), SOURCE_PROFILE, JD)
    assert "llm_error" not in report
    assert any("e1" in w for w in report["llm_warnings"])
    assert split_bullets(profile["experience"][0]["description"])[0] == "Developed REST APIs in Python powering the billing platform."
    assert split_bullets(profile["experience"][1]["description"]) == ["Wrote unit tests for the checkout service in Go."]


def test_merge_reads_flat_id_keyed_bullets_the_prompt_asks_for():
    llm = {
        "summary": SOURCE_PROFILE["summary"],
        "bullets": [
            {"id": "e0.1", "text": "Maintained PostgreSQL schemas and nightly ETL jobs for analytics."},
            {"id": "e0.0", "text": "Developed REST APIs in Python powering the billing platform."},
            {"id": "p1.0", "text": "Wrote a Python scraper covering blog archives."},
            {"id": "zz", "text": "ignored"},
        ],
        "projects_order": [0, 1],
        "skills": SOURCE_PROFILE["skills"],
    }
    merged, report = _merge(SOURCE_PROFILE, llm, jd_analysis=JD)
    assert split_bullets(merged["experience"][0]["description"]) == [
        "Developed REST APIs in Python powering the billing platform.",
        "Maintained PostgreSQL schemas and nightly ETL jobs for analytics.",
    ]
    assert "Wrote a Python scraper covering blog archives." in merged["projects"][1]
    assert report["bullets_rewritten"] == 3


def test_single_call_prompt_sends_flat_id_keyed_bullets():
    from app.core.tailoring import _build_user_prompt

    ctx = EvidenceContext.build(profile_full_text(SOURCE_PROFILE), JD)
    sent = json.loads(_build_user_prompt(SOURCE_PROFILE, JD, ctx))
    assert [b["id"] for b in sent["bullets"]] == ["e0.0", "e0.1", "e1.0", "p0.0", "p1.0"]
    entry = dict(sent["entries"][0])
    not_here = entry.pop("technologies_not_used_here")
    assert entry == {"id": "e0", "type": "experience", "heading": "Engineer – Acme", "skills_used_here": []}
    assert "Python" not in not_here  # used in this entry, so allowed here


# ---------------------------------------------------- validate_no_fabrication


def test_validate_no_fabrication_passes_clean_merge():
    merged, _ = _merge(SOURCE_PROFILE, _llm(), jd_analysis=JD)
    assert validate_no_fabrication(merged, SOURCE_PROFILE) == []


@pytest.mark.parametrize(
    "mutate, expected",
    [
        (lambda t: t["experience"][0].__setitem__("company", "MegaCorp"), "experience entry not found in source"),
        (lambda t: t["experience"][0].__setitem__("start_date", "1999"), "experience entry not found in source"),
        (lambda t: t["education"][0].__setitem__("institution", "Fictional University"), "education entry not found in source"),
        (lambda t: t["skills"]["programming"].append("Rust"), "skills not present in source"),
        (lambda t: t["projects"].append("A third project."), "more project entries than source"),
        (lambda t: t["experience"].append(dict(t["experience"][0])), "more experience entries than source"),
        (lambda t: t["personal_information"].__setitem__("email", "hacked@example.com"), "personal_information was changed"),
    ],
)
def test_validate_no_fabrication_catches_tampering(mutate, expected):
    merged, _ = _merge(SOURCE_PROFILE, _llm(), jd_analysis=JD)
    merged["personal_information"] = dict(merged["personal_information"])
    mutate(merged)
    assert any(expected in v for v in validate_no_fabrication(merged, SOURCE_PROFILE))


# ---------------------------------------------------------- JSON parsing


def test_parse_json_object_strips_fences_and_think_blocks():
    assert _parse_json_object("```json\n{\"a\": 1}\n```") == {"a": 1}
    assert _parse_json_object("<think>hmm</think>\nSure! {\"a\": 2} done") == {"a": 2}


def test_parse_json_object_rejects_garbage_and_non_objects():
    with pytest.raises(TailoringError, match="not valid JSON"):
        _parse_json_object("not json at all")
    with pytest.raises(TailoringError, match="not a JSON object"):
        _parse_json_object("[1, 2]")


# ------------------------------------------------ generate_tailored_profile


class FakeLLMProvider(LLMProvider):
    def __init__(self, responses: list[str]):
        self.responses = list(responses)
        self.call_count = 0
        self.prompts: list[str] = []

    async def complete(self, *, system: str, user: str, max_tokens: int = 1024, json_mode: bool = False) -> str:
        self.call_count += 1
        self.prompts.append(user)
        return self.responses[min(self.call_count - 1, len(self.responses) - 1)]


@pytest.mark.asyncio
async def test_generate_returns_profile_and_report_in_one_call_when_clean():
    llm = FakeLLMProvider([json.dumps(_llm())])
    profile, report = await generate_tailored_profile(llm, SOURCE_PROFILE, JD)
    assert profile["experience"][0]["company"] == "Acme"
    assert report["attempts"] == 1
    assert llm.call_count == 5  # summary + 2 jobs + 2 projects
    assert report["llm_calls"] == 5
    assert report["bullets_rewritten"] == 5
    assert "llm_error" not in report


@pytest.mark.asyncio
async def test_generate_prompt_tells_model_which_terms_it_may_and_may_not_use():
    llm = FakeLLMProvider([json.dumps(_llm())])
    await generate_tailored_profile(llm, SOURCE_PROFILE, JD)
    prompts = [json.loads(p) for p in llm.prompts]
    assert all("Python" in p["terms_you_may_use"] for p in prompts)
    assert all("Kubernetes" in p["terms_you_must_not_claim"] for p in prompts)
    e0 = next(p for p in prompts if p.get("entry", {}).get("id") == "e0")
    assert [b["text"] for b in e0["bullets"]] == split_bullets(SOURCE_PROFILE["experience"][0]["description"])
    assert [b["id"] for b in e0["bullets"]] == ["e0.0", "e0.1"]
    summary_prompt = next(p for p in prompts if "skills" in p)
    assert summary_prompt["summary"] == SOURCE_PROFILE["summary"]
    assert [e["id"] for e in summary_prompt["entries"]] == ["e0", "e1", "p0", "p1"]


@pytest.mark.asyncio
async def test_generate_retries_with_feedback_when_most_rewrites_are_rejected():
    bad = _llm(
        summary="Kubernetes guru.",
        experience=[
            {"index": 0, "bullets": ["Ran Kubernetes clusters.", "Wrote Terraform modules."]},
            {"index": 1, "bullets": ["Scaled Kubernetes to 500 nodes."]},
        ],
    )
    # first pass (5 calls) all bad, every retry call good
    llm = FakeLLMProvider([json.dumps(bad)] * 5 + [json.dumps(_llm())])
    profile, report = await generate_tailored_profile(llm, SOURCE_PROFILE, JD)
    assert llm.call_count > 5
    assert any("previous_attempt_problems" in json.loads(p) for p in llm.prompts[5:])
    assert report["attempts"] == 2
    assert report["bullets_rewritten"] == 5
    assert report["summary"] == "rewritten"


@pytest.mark.asyncio
async def test_generate_falls_back_to_deterministic_resume_when_llm_never_returns_json():
    llm = FakeLLMProvider(["not json"])
    profile, report = await generate_tailored_profile(llm, SOURCE_PROFILE, JD)
    assert llm.call_count == 5
    assert "not valid JSON" in report["llm_error"]
    assert profile["summary"] == SOURCE_PROFILE["summary"]
    assert [e["company"] for e in profile["experience"]] == ["Acme", "Beta Corp"]
    assert validate_no_fabrication(profile, SOURCE_PROFILE) == []


@pytest.mark.asyncio
async def test_generate_falls_back_when_llm_call_itself_fails():
    class BrokenLLMProvider(LLMProvider):
        async def complete(self, *, system: str, user: str, max_tokens: int = 1024, json_mode: bool = False) -> str:
            raise RuntimeError("connection refused")

    profile, report = await generate_tailored_profile(BrokenLLMProvider(), SOURCE_PROFILE, JD)
    assert "connection refused" in report["llm_error"]
    assert validate_no_fabrication(profile, SOURCE_PROFILE) == []


@pytest.mark.asyncio
async def test_generate_works_with_a_provider_that_lacks_json_mode_kwarg():
    class OldStyle(LLMProvider):
        async def complete(self, *, system: str, user: str, max_tokens: int = 1024) -> str:
            return json.dumps(_llm())

    profile, report = await generate_tailored_profile(OldStyle(), SOURCE_PROFILE, JD)
    assert report["bullets_rewritten"] == 5


# ------------------------------------------------------------- evidence


def test_evidence_context_splits_jd_terms_into_evidenced_and_unevidenced():
    ctx = EvidenceContext.build(profile_full_text(SOURCE_PROFILE), JD)
    assert "Python" in ctx.evidenced_terms
    assert "REST APIs" in ctx.evidenced_terms
    assert "Kubernetes" in ctx.unevidenced_terms
    assert "kubernete" in ctx.forbidden_tokens or "kubernetes" in ctx.forbidden_tokens


def test_check_grounded_accepts_british_american_and_hyphen_variants():
    ctx = EvidenceContext.build("Optimised LLM-based models and analysed pipelines.", {"technologies": ["LLMs", "optimization"]})
    assert ctx.forbidden_tokens == set()
    assert check_grounded(ctx, "Optimized LLM models; analyzed pipelines.").ok


def test_content_tokens_drop_stopwords_and_generic_resume_words():
    assert content_tokens("strong experience with Python and SQL") == {"python", "sql"}


# ------------------------------------------------ 2026-09-27 tailoring fixes


def test_forbidden_words_name_the_jd_words_the_referee_rejects():
    jd = {**JD, "responsibilities": ["Benchmark GPU inference workloads in an evidence-led way"]}
    ctx = EvidenceContext.build(profile_full_text(SOURCE_PROFILE), jd)
    assert {"benchmark", "gpu", "inference", "workloads"} <= set(ctx.forbidden_words)
    # generic words must not be banned: the prompt itself asks for "Led ..." bullets
    assert "led" not in ctx.forbidden_words
    assert check_grounded(ctx, "Led the Python REST API work for the billing platform.").ok


def test_technologies_outside_entry_lists_tech_from_other_entries():
    from app.core.evidence import technologies_outside_entry

    names = technologies_outside_entry(profile_full_text(SOURCE_PROFILE), "Engineer Acme Built REST APIs in Python")
    assert "ETL" not in names  # allowlisted acronym
    assert "Python" not in names  # used in this entry
    assert "AWS" in names  # only in skills/certifications, never in this job


def test_bullet_without_id_is_kept_by_position_not_dropped():
    from app.core.tailoring import _combine

    outs = {"e0": {"bullets": [
        {"id": "e0.0", "text": "Developed REST APIs in Python powering the billing platform."},
        {"text": "Maintained PostgreSQL schemas and nightly ETL jobs for analytics."},
    ]}}
    combined = _combine(None, outs)
    assert [b["id"] for b in combined["bullets"]] == ["e0.0", "e0.1"]
    merged, report = _merge(SOURCE_PROFILE, combined, jd_analysis=JD)
    assert "Maintained PostgreSQL schemas and nightly ETL jobs for analytics." in merged["experience"][0]["description"]
    assert not any("no rewrite returned" in r["reasons"][0] for r in report["rejections"] if r["where"].startswith("experience[0]"))


def test_skills_are_ordered_by_jd_relevance_even_when_model_drops_them():
    profile = {**SOURCE_PROFILE, "skills": {**SOURCE_PROFILE["skills"], "programming": ["Go", "Bash", "Python"]}}
    # model forgets Python entirely: it gets restored, and must still lead the category
    llm = _llm(skills={"programming": ["Go", "Bash"]})
    merged, report = _merge(profile, llm, jd_analysis=JD)
    assert "Python" in report["skills_restored"]
    assert merged["skills"]["programming"][0] == "Python"


def test_summary_keeps_supported_sentences_when_one_copies_a_jd_claim():
    bad = (
        "Backend engineer who builds Python REST APIs for the billing platform. "
        "Maintains PostgreSQL schemas and nightly ETL jobs for analytics teams. "
        "Runs Kubernetes clusters in production."
    )
    merged, report = _merge(SOURCE_PROFILE, _llm(summary=bad), jd_analysis=JD)
    assert report["summary"] == "rewritten_partial"
    assert "Kubernetes" not in merged["summary"]
    assert merged["summary"].startswith("Backend engineer who builds Python REST APIs")


def test_summary_with_only_one_supported_sentence_falls_back_to_source():
    bad = "Backend engineer who builds Python REST APIs. Runs Kubernetes clusters. Writes Terraform modules."
    merged, report = _merge(SOURCE_PROFILE, _llm(summary=bad), jd_analysis=JD)
    assert report["summary"] == "kept_source"
    assert merged["summary"] == SOURCE_PROFILE["summary"]


def test_one_word_skill_cannot_be_moved_into_a_job_that_never_used_it():
    from app.core.tailoring import build_context

    # Go appears only in the Beta Corp job and a project; Acme never used it.
    ctx = build_context(SOURCE_PROFILE, JD)
    acme = "Engineer Acme Built REST APIs in Python for the billing platform. Maintained PostgreSQL schemas and nightly ETL jobs."
    bad = check_grounded(ctx, "Built REST APIs in Python and Go for the billing platform.", source_entry_text=acme)
    assert not bad.ok and any("go" in r for r in bad.reasons)
    good = check_grounded(ctx, "Built REST APIs in Python for the billing platform.", source_entry_text=acme)
    assert good.ok


def test_key_skills_use_job_wording_and_only_evidenced_terms():
    from app.core.tailoring import key_skills_for

    ks = key_skills_for(SOURCE_PROFILE, JD)
    assert "Python" in ks and "REST APIs" in ks
    assert "Kubernetes" not in ks and "Terraform" not in ks
    merged, _ = _merge(SOURCE_PROFILE, _llm(), jd_analysis=JD)
    assert merged["key_skills"] == ks
    assert validate_no_fabrication(merged, SOURCE_PROFILE) == []
    assert validate_no_fabrication({**merged, "key_skills": ["Kubernetes"]}, SOURCE_PROFILE)


def test_attested_skill_becomes_a_key_skill():
    from app.core.tailoring import key_skills_for

    profile = {**SOURCE_PROFILE, "skill_evidence": {"e0": {"skills": ["Kubernetes"], "notes": []}}}
    assert "Kubernetes" in key_skills_for(profile, JD)


def test_keyword_bolted_onto_an_unrelated_entry_is_rejected():
    from app.core.tailoring import build_context

    ctx = build_context(SOURCE_PROFILE, JD)
    scraper = "Blog scraper Wrote a Python scraper for blog archives."
    stuffed = check_grounded(ctx, "Wrote a Python scraper for blog archives using REST APIs.", source_entry_text=scraper)
    assert not stuffed.ok and any("adds job keywords" in r for r in stuffed.reasons)
    natural = check_grounded(ctx, "Wrote a Python scraper that collects blog archives.", source_entry_text=scraper)
    assert natural.ok


def test_multiword_keyword_needs_its_words_together():
    from app.core.keywords import cv_segments, keyword_present

    profile = {**SOURCE_PROFILE, "skills": {"data": ["Performance Monitoring", "Feature Engineering"]}}
    assert not keyword_present("performance engineering", cv_segments(profile))
    assert keyword_present("feature engineering", cv_segments(profile))


class _FakeLLMEcho(LLMProvider):
    """Answers every call with an empty-but-valid object, so _merge falls
    back to source text everywhere — isolates selection from rewriting."""

    async def complete(self, *, system: str, user: str, max_tokens: int = 1024, json_mode: bool = False) -> str:
        return json.dumps({"bullets": [], "summary": None})


@pytest.mark.asyncio
async def test_generate_attaches_selection_and_skips_low_match_projects():
    profile = {
        **SOURCE_PROFILE,
        "projects": SOURCE_PROFILE["projects"] + [
            "Painting | 2017\nPainted landscapes in oil.",
            "Python API | 2021\nBuilt REST APIs in Python.",
            "Knitting | 2016\nKnitted scarves.",
            "Python ETL | 2022\nWrote Python ETL jobs.",
            "Go service | 2020\nBuilt a Go service.",
        ],
    }
    tailored, report = await generate_tailored_profile(_FakeLLMEcho(), profile, JD)
    assert "selection" in report
    omitted_titles = {o["title"] for o in report["selection"]["omitted"] if o["kind"] == "project"}
    assert {"Painting | 2017", "Knitting | 2016"} <= omitted_titles
    assert len(tailored["projects"]) <= 4
    assert not any("Painted landscapes" in p for p in tailored["projects"])


@pytest.mark.asyncio
async def test_generate_keeps_attested_skills_for_a_reindexed_project():
    # "API" scores 2 (attested Python); the zero-score "Painting" fills the
    # two-project minimum; "Knitting" is left out. Selected order is source
    # order, so source p2 (API) becomes selected p1.
    profile = {
        **SOURCE_PROFILE,
        "projects": ["Painting | 2017\nPainted landscapes.", "Knitting | 2016\nKnitted scarves.", "API | 2021\nBuilt services."],
        "skill_evidence": {"p2": {"skills": ["Python"], "notes": []}},
    }
    tailored, report = await generate_tailored_profile(_FakeLLMEcho(), profile, JD)
    assert [p.split("\n")[0] for p in tailored["projects"]] == ["Painting | 2017", "API | 2021"]
    assert tailored["skill_evidence"] == {"p1": {"skills": ["Python"], "notes": []}}
    assert [o["title"] for o in report["selection"]["omitted"] if o["kind"] == "project"] == ["Knitting | 2016"]
