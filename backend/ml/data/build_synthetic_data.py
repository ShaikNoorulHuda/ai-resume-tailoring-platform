"""Generates the JD -> candidate -> tailored-resume synthetic training set.

Why synthetic (see DATASETS.md): no public dataset pairs a job description
with a candidate resume *and* a factually-constrained tailored-resume
target. This generator builds that triple directly, so ground truth for
"which JD requirements does this candidate actually evidence" is exact by
construction (not inferred) -- which is exactly the signal the fine-tuned
model needs to learn to say "no" to unsupported requirements instead of
inventing evidence for them.

Determinism: seeded with --seed (default 13). Same seed -> same dataset,
so `python build_synthetic_data.py --seed 13` is reproducible.

Usage:
    python build_synthetic_data.py --n-per-role 90 --seed 13 --out ../data/synthetic/synthetic_dataset.jsonl
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from skill_bank import ROLES, Role  # noqa: E402

FIRST_NAMES = [
    "Amara", "Priya", "Jonas", "Elena", "Marcus", "Yara", "Tobias", "Freya",
    "Kwame", "Lena", "Omar", "Ines", "Rowan", "Sana", "Declan", "Mira",
]
LAST_NAMES = [
    "Whitfield", "Osei", "Nakamura", "Kowalski", "Fernsby", "Adeyemi", "Larsson",
    "Petrova", "Okafor", "Bergstrom", "Marchetti", "Haldane", "Suleiman", "Voss",
]


def _pick_skill_subset(rng: random.Random, role: Role, min_extra: int, max_extra: int) -> list[str]:
    """Core skills + a random number of extra skills from the role's pool."""
    extras_pool = [s for s in role.all_skills if s not in role.core_skills]
    n_extra = rng.randint(min_extra, min(max_extra, len(extras_pool)))
    extras = rng.sample(extras_pool, n_extra)
    return list(role.core_skills) + extras


def _make_bullet(rng: random.Random, role: Role, skill: str) -> str:
    template = rng.choice(role.bullet_templates)
    metric = rng.choice(role.metrics)
    return template.format(skill=skill, metric=metric)


def _build_candidate(rng: random.Random, role: Role) -> dict:
    """A candidate's TRUE, ground-truth skill set + resume. This is the
    single source of truth the tailored_resume target must never contradict."""
    true_skills = _pick_skill_subset(rng, role, min_extra=4, max_extra=9)
    rng.shuffle(true_skills)

    name = f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}"
    n_jobs = rng.choice([1, 2])
    employers = rng.sample(role.employers, min(n_jobs, len(role.employers)))
    titles = [rng.choice(role.titles) for _ in employers]
    years_experience = rng.randint(1, 4) if n_jobs == 1 else rng.randint(2, 6)

    # Distribute skills across jobs (each job's bullets only evidence the
    # skills assigned to THAT job -- entry-level grounding, matching
    # app/core/evidence.check_grounded's per-entry overlap check).
    skills_per_job: list[list[str]] = [[] for _ in employers]
    for i, skill in enumerate(true_skills):
        skills_per_job[i % len(employers)].append(skill)

    experience = []
    evidence: list[dict] = []
    for job_idx, (employer, title, job_skills) in enumerate(zip(employers, titles, skills_per_job)):
        n_bullets = rng.randint(2, 4)
        job_skills_for_bullets = job_skills if job_skills else rng.sample(role.core_skills, 1)
        bullets = []
        for _ in range(n_bullets):
            skill = rng.choice(job_skills_for_bullets)
            bullet = _make_bullet(rng, role, skill)
            bullets.append(bullet)
            evidence.append({
                "skill": skill,
                "evidence": [bullet],
                "source": f"experience[{job_idx}]",
                "confidence": 1.0,
            })
        start_year = 2026 - years_experience + job_idx * 2
        end_year = start_year + 2 if job_idx < len(employers) - 1 else 2026
        experience.append({
            "title": title,
            "company": employer,
            "start_date": f"{start_year}-01",
            "end_date": "Present" if job_idx == len(employers) - 1 else f"{end_year}-01",
            "bullets": bullets,
        })

    degree = rng.choice(role.degrees)
    summary = (
        f"{title} with {years_experience}+ years' experience in "
        f"{', '.join(rng.sample(role.core_skills, min(2, len(role.core_skills))))}."
    )

    # Consolidate evidence per skill (one entry per skill, multiple bullets).
    evidence_by_skill: dict[str, dict] = {}
    for e in evidence:
        rec = evidence_by_skill.setdefault(e["skill"], {"skill": e["skill"], "evidence": [], "source": e["source"], "confidence": 1.0})
        rec["evidence"].extend(e["evidence"])
    candidate_evidence = list(evidence_by_skill.values())

    return {
        "name": name,
        "true_skills": true_skills,
        "summary": summary,
        "experience": experience,
        "degree": degree,
        "candidate_evidence": candidate_evidence,
    }


def _build_jd(rng: random.Random, role: Role, candidate_true_skills: list[str]) -> dict:
    """Builds requirements with a controlled overlap against the candidate:
    roughly half drawn from what the candidate has (so there's something to
    tailor toward), half from skills the candidate does NOT have (so the
    unsupported-requirement case is always present and unavoidable)."""
    supported_pool = list(candidate_true_skills)
    unsupported_pool = [s for s in role.all_skills if s not in candidate_true_skills]
    rng.shuffle(supported_pool)
    rng.shuffle(unsupported_pool)

    n_must_supported = rng.randint(2, min(4, len(supported_pool))) if supported_pool else 0
    n_must_unsupported = rng.randint(1, min(3, len(unsupported_pool))) if unsupported_pool else 0
    must_have = supported_pool[:n_must_supported] + unsupported_pool[:n_must_unsupported]
    rng.shuffle(must_have)

    remaining_supported = supported_pool[n_must_supported:n_must_supported + 2]
    remaining_unsupported = unsupported_pool[n_must_unsupported:n_must_unsupported + 2]
    nice_to_have = remaining_supported + remaining_unsupported
    rng.shuffle(nice_to_have)

    technologies = list(dict.fromkeys(must_have + nice_to_have))
    responsibilities = rng.sample(role.responsibilities, min(3, len(role.responsibilities)))

    seniority = rng.choice(["Junior", "Mid-level", "Senior"])
    years_req = {"Junior": "1-2", "Mid-level": "2-4", "Senior": "4-7"}[seniority]

    jd_text = (
        f"{seniority} {role.name} -- we are hiring a {role.name.lower()} to {responsibilities[0]}. "
        f"You will also {responsibilities[1] if len(responsibilities) > 1 else responsibilities[0]}.\n\n"
        f"Requirements:\n- {years_req} years of relevant experience\n"
        + "\n".join(f"- {req}" for req in must_have)
        + "\n\nNice to have:\n"
        + "\n".join(f"- {req}" for req in nice_to_have)
    )

    return {
        "text": jd_text,
        "seniority": seniority,
        "years_required": years_req,
        "requirements": {
            "must_have": must_have,
            "nice_to_have": nice_to_have,
            "responsibilities": responsibilities,
            "technologies": technologies,
        },
    }


def _render_master_resume(candidate: dict) -> str:
    lines = [candidate["name"], "", "Summary", candidate["summary"], "", "Experience"]
    for job in candidate["experience"]:
        lines.append(f"{job['title']}, {job['company']} ({job['start_date']} - {job['end_date']})")
        for b in job["bullets"]:
            lines.append(f"- {b}")
        lines.append("")
    # Every true_skill must appear literally somewhere in the master resume
    # (real resumes have a Skills section; this also keeps the hallucination
    # checker's "is this token grounded in the source" test valid -- a
    # skill that's in candidate_evidence but never printed anywhere isn't
    # actually evidenced, it's just metadata).
    lines.append("Skills")
    lines.append(", ".join(candidate["true_skills"]))
    lines.append("")
    lines.append("Education")
    lines.append(candidate["degree"])
    return "\n".join(lines)


def _render_tailored_resume(candidate: dict, jd: dict, supported: list[str]) -> str:
    """The SFT target. Mirrors app/core/tailoring.py's actual contract:
    reorders/emphasises evidenced material, uses JD terminology ONLY when
    supported, and never mentions an unsupported requirement anywhere."""
    # Deliberately built ONLY from the candidate's own true_skills/title --
    # never from jd["requirements"]["responsibilities"] raw text. That text
    # is the employer's own job-ad phrasing (e.g. "LLM-powered", "UX
    # design") and quoting it verbatim would put ungrounded tokens into the
    # "true" target the model is trained to imitate, defeating the whole
    # evidence-grounding objective this dataset exists to teach.
    supported_set = set(supported)
    top_supported = [s for s in jd["requirements"]["must_have"] + jd["requirements"]["nice_to_have"] if s in supported_set]
    highlight_skills = top_supported[:3] if top_supported else candidate["true_skills"][:2]
    summary = (
        f"{candidate['experience'][0]['title']} with hands-on experience in "
        f"{', '.join(highlight_skills)}."
    )

    lines = [candidate["name"], "", "Summary", summary, "", "Experience"]
    for job in candidate["experience"]:
        # Bullets that mention a supported requirement sort first -- the
        # tailoring behaviour the model must learn, without ever adding a
        # bullet that wasn't in the source.
        def _relevance(b: str) -> int:
            return -sum(1 for s in top_supported if s.lower() in b.lower())

        ordered = sorted(job["bullets"], key=_relevance)
        lines.append(f"{job['title']}, {job['company']} ({job['start_date']} - {job['end_date']})")
        for b in ordered:
            lines.append(f"- {b}")
        lines.append("")
    lines.append("Education")
    lines.append(candidate["degree"])
    return "\n".join(lines)


def build_example(rng: random.Random, role: Role) -> dict:
    candidate = _build_candidate(rng, role)
    jd = _build_jd(rng, role, candidate["true_skills"])

    all_reqs = jd["requirements"]["must_have"] + jd["requirements"]["nice_to_have"]
    true_set = set(candidate["true_skills"])
    supported_requirements = [r for r in all_reqs if r in true_set]
    unsupported_requirements = [r for r in all_reqs if r not in true_set]

    master_resume = _render_master_resume(candidate)
    tailored_resume = _render_tailored_resume(candidate, jd, supported_requirements)

    candidate_profile_text = (
        f"{candidate['name']}. {candidate['summary']} "
        f"Skills: {', '.join(candidate['true_skills'])}. Education: {candidate['degree']}."
    )

    return {
        "target_role": role.name,
        "job_description": jd["text"],
        "candidate_profile": candidate_profile_text,
        "master_resume": master_resume,
        "requirements": jd["requirements"],
        "candidate_evidence": candidate["candidate_evidence"],
        "supported_requirements": supported_requirements,
        "unsupported_requirements": unsupported_requirements,
        "tailored_resume": tailored_resume,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--n-per-role", type=int, default=90)
    parser.add_argument("--seed", type=int, default=13)
    parser.add_argument("--out", type=str, default="synthetic/synthetic_dataset.jsonl")
    args = parser.parse_args()

    rng = random.Random(args.seed)
    out_path = Path(__file__).resolve().parent / args.out
    out_path.parent.mkdir(parents=True, exist_ok=True)

    n_written = 0
    with out_path.open("w", encoding="utf-8") as f:
        for role in ROLES:
            for _ in range(args.n_per_role):
                example = build_example(rng, role)
                # Every example must have at least one unsupported
                # requirement -- otherwise the model never sees the "say
                # no" case for that row. Regenerate (bounded) if it doesn't.
                tries = 0
                while not example["unsupported_requirements"] and tries < 5:
                    example = build_example(rng, role)
                    tries += 1
                f.write(json.dumps(example, ensure_ascii=False) + "\n")
                n_written += 1

    print(f"wrote {n_written} examples ({len(ROLES)} roles x {args.n_per_role}) to {out_path}")


if __name__ == "__main__":
    main()
