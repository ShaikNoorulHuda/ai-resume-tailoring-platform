"""Local, offline DEMO providers -- an ADDITION alongside AnthropicProvider/
AdzunaProvider (app/core/llm_provider.py, app/core/job_provider.py), not a
replacement. Selected via settings.AI_PROVIDER/JOB_PROVIDER == "demo" (see
get_llm_provider/get_job_provider) so the app runs fully offline with no
API keys, exactly like E2E_FAKE_PROVIDERS already made the app work with
no keys under Playwright -- this is the same shape, aimed at a human
demo instead of a test run.

Unlike app/core/fake_providers.py's FakeLLMProvider (which returns one
fixed canned JD-analysis response regardless of input, fine for proving
plumbing in a test but not for a demo where the presenter pastes a real
JD and expects the app to actually respond to it), DemoLLMProvider does
real, deterministic, offline text analysis of whatever resume/JD text it
is actually given -- different input genuinely produces different output.
No network call, no API key, no randomness (same input -> same output,
every time).

DemoJobProvider implements the exact JobProvider contract AdzunaProvider
does (one `search(params) -> JobSearchResult` call); every filter
app/core/job_search.py can't push down to a real provider (remote/hybrid,
experience level, company, skills, industry) is already applied there,
generically, on top of whatever the provider returns -- this module never
duplicates that filtering, it only needs to answer keyword/location/
salary/job_type/posted_within_days/pagination, the same subset
AdzunaProvider itself answers."""

import json
import re
from datetime import timedelta

from app.core.job_provider import JobProvider
from app.core.llm_provider import LLMProvider
from app.core.timeutil import utcnow
from app.schemas.job import JobSearchParams, JobSearchResult, NormalizedJob

# ---------------------------------------------------------------------------
# DemoJobProvider: a real, varied, offline dataset
# ---------------------------------------------------------------------------

_ROLES: list[tuple[str, list[str]]] = [
    ("AI Engineer", ["Python", "PyTorch", "LLMs", "Prompt Engineering", "Docker", "AWS"]),
    ("Senior AI Engineer", ["Python", "PyTorch", "TensorFlow", "MLOps", "Kubernetes", "GCP"]),
    ("ML Engineer", ["Python", "Scikit-learn", "MLflow", "Airflow", "SQL", "Docker"]),
    ("Senior ML Engineer", ["Python", "TensorFlow", "Kubernetes", "Feature Stores", "AWS", "CI/CD"]),
    ("Lead ML Engineer", ["Python", "MLOps", "Kubernetes", "Distributed Systems", "AWS", "Leadership"]),
    ("Data Scientist", ["Python", "R", "Statistics", "Pandas", "SQL", "A/B Testing"]),
    ("Senior Data Scientist", ["Python", "Statistics", "Causal Inference", "SQL", "Spark", "Experimentation"]),
    ("Data Engineer", ["Python", "SQL", "Airflow", "Spark", "AWS", "dbt"]),
    ("Senior Data Engineer", ["Python", "Spark", "Kafka", "Snowflake", "AWS", "Terraform"]),
    ("Analytics Engineer", ["SQL", "dbt", "Looker", "Python", "Snowflake", "BigQuery"]),
    ("BI Analyst", ["SQL", "Power BI", "Tableau", "Excel", "DAX", "Data Modeling"]),
    ("Senior BI Analyst", ["SQL", "Tableau", "Power BI", "Data Warehousing", "Python", "Stakeholder Management"]),
    ("Data Analyst", ["SQL", "Excel", "Tableau", "Python", "Data Visualization", "Reporting"]),
    ("Junior Data Analyst", ["SQL", "Excel", "Power BI", "Statistics", "Reporting"]),
    ("Software Engineer", ["Python", "JavaScript", "REST APIs", "PostgreSQL", "Git", "Docker"]),
    ("Senior Software Engineer", ["Python", "TypeScript", "Microservices", "Kubernetes", "AWS", "System Design"]),
    ("Backend Software Engineer", ["Python", "FastAPI", "PostgreSQL", "Redis", "Docker", "AWS"]),
    ("NLP Engineer", ["Python", "spaCy", "Transformers", "PyTorch", "BERT", "Text Mining"]),
    ("Senior NLP Engineer", ["Python", "Transformers", "LLMs", "Named Entity Recognition", "PyTorch", "AWS"]),
    ("Computer Vision Engineer", ["Python", "OpenCV", "PyTorch", "Image Processing", "CUDA", "Docker"]),
    ("Senior Computer Vision Engineer", ["Python", "PyTorch", "Object Detection", "CUDA", "TensorRT", "Edge Deployment"]),
    ("MLOps Engineer", ["Python", "Kubernetes", "Docker", "MLflow", "CI/CD", "Terraform"]),
    ("Senior MLOps Engineer", ["Python", "Kubernetes", "Terraform", "Model Monitoring", "AWS", "GCP"]),
    ("Principal Data Scientist", ["Python", "Statistics", "Experimentation", "Leadership", "SQL", "Causal Inference"]),
    ("Lead Data Engineer", ["Python", "Spark", "Airflow", "Data Architecture", "AWS", "Leadership"]),
    ("Entry Level Data Analyst", ["SQL", "Excel", "Python", "Reporting", "Data Cleaning"]),
    ("AI Research Engineer", ["Python", "PyTorch", "Research", "LLMs", "Experimentation", "Papers"]),
    ("Machine Learning Scientist", ["Python", "Statistics", "Deep Learning", "Research", "PyTorch", "Publications"]),
    ("Platform Data Engineer", ["Python", "Kafka", "Spark", "AWS", "Terraform", "Data Governance"]),
    ("Growth Data Analyst", ["SQL", "Python", "A/B Testing", "Product Analytics", "Tableau"]),
]

_COMPANIES = [
    "Northwind Analytics", "Bluepeak AI", "Coriander Data", "Fenwick Labs", "Harborview Technologies",
    "Meridian Insights", "Silverline ML", "Thistledown Systems", "Cascade Robotics", "Orchard Intelligence",
    "Ironwood Data Co", "Lighthouse Analytics", "Nimbus Machine Learning", "Redshift Ventures", "Sable & Finch",
    "Quillfeather AI", "Granite Peak Data", "Cobalt Sky Technologies", "Amberwood Analytics", "Foxglove Labs",
]

_LOCATIONS: list[tuple[str, str, str]] = [
    # (location display string, country code, currency)
    ("London, UK", "gb", "GBP"),
    ("Manchester, UK", "gb", "GBP"),
    ("Edinburgh, UK", "gb", "GBP"),
    ("Bristol, UK", "gb", "GBP"),
    ("Leeds, UK", "gb", "GBP"),
    ("Remote, UK", "gb", "GBP"),
    ("New York, US", "us", "USD"),
    ("San Francisco, US", "us", "USD"),
    ("Austin, US", "us", "USD"),
    ("Remote, US", "us", "USD"),
    ("Berlin, Germany", "de", "EUR"),
    ("Amsterdam, Netherlands", "nl", "EUR"),
    ("Toronto, Canada", "ca", "CAD"),
    ("Dublin, Ireland", "gb", "EUR"),
    ("Remote, Europe", "de", "EUR"),
]

_REMOTE_PHRASES = {
    "remote": "This is a fully remote position; the team collaborates across time zones with async-first practices.",
    "hybrid": "This is a hybrid role, with the team in the office 2-3 days a week for collaboration and planning.",
    "on_site": "This is an on-site role based at our office, with the team working together in person daily.",
}


def _remote_type_for(index: int) -> str:
    return ("remote", "hybrid", "on_site")[index % 3]


def _employment_type_for(index: int) -> str:
    return ("full_time_permanent", "full_time_permanent", "full_time_contract", "part_time_permanent")[index % 4]


def _salary_band_for(title: str) -> tuple[int, int]:
    lowered = title.lower()
    if "principal" in lowered or "lead" in lowered:
        return (110000, 150000)
    if "senior" in lowered:
        return (85000, 115000)
    if "junior" in lowered or "entry" in lowered:
        return (32000, 45000)
    return (55000, 80000)


def _build_demo_jobs() -> list[NormalizedJob]:
    jobs: list[NormalizedJob] = []
    now = utcnow()
    for i, (title, skills) in enumerate(_ROLES):
        company = _COMPANIES[i % len(_COMPANIES)]
        location, country, currency = _LOCATIONS[i % len(_LOCATIONS)]
        remote_type = _remote_type_for(i)
        employment_type = _employment_type_for(i)
        salary_min, salary_max = _salary_band_for(title)
        # Scaled by currency so USD/EUR postings don't look identical to GBP
        # ones in raw number -- a rough, clearly-labeled-as-demo multiplier,
        # not a real FX rate.
        if currency == "USD":
            salary_min, salary_max = int(salary_min * 1.25), int(salary_max * 1.25)
        elif currency == "EUR":
            salary_min, salary_max = int(salary_min * 1.1), int(salary_max * 1.1)
        elif currency == "CAD":
            salary_min, salary_max = int(salary_min * 1.7), int(salary_max * 1.7)

        skills_text = ", ".join(skills)
        description = (
            f"{company} is hiring a {title} to join our growing data & AI team. "
            f"You will work with {skills_text} to build and ship production systems that "
            f"directly impact the business. {_REMOTE_PHRASES[remote_type]} "
            f"We're looking for someone with hands-on experience in {skills[0]} and {skills[1]}, "
            f"comfortable working with {skills[2]} day to day. "
            f"Responsibilities include designing and building scalable systems, collaborating with "
            f"cross-functional stakeholders, and continuously improving our data and ML infrastructure. "
            f"Required skills: {skills_text}. "
            f"Bonus points if you also have experience with {skills[-1]}."
        )
        # Spread posted dates from 0 to ~59 days ago so posted_within_days
        # filtering has real, varied jobs to include/exclude.
        posted_at = now - timedelta(days=(i * 7) % 60)

        jobs.append(
            NormalizedJob(
                external_id=f"demo-{i + 1}",
                source="demo",
                title=title,
                company=company,
                location=location,
                salary_min=salary_min,
                salary_max=salary_max,
                currency=currency,
                employment_type=employment_type,
                description=description,
                requirements=[f"Experience with {skills[0]}", f"Experience with {skills[1]}"],
                skills=skills,
                url=f"https://demo.careerintel.local/jobs/demo-{i + 1}",
                posted_at=posted_at,
                remote_type=remote_type,
                source_type="native_provider",
            )
        )
    return jobs


DEMO_JOBS: list[NormalizedJob] = _build_demo_jobs()


def _job_type_matches(job: NormalizedJob, job_types: list[str] | None) -> bool:
    if not job_types:
        return True
    employment = (job.employment_type or "").lower()
    return any(jt in employment for jt in job_types)


class DemoJobProvider(JobProvider):
    """Offline stand-in for AdzunaProvider, answering the same subset of
    JobSearchParams AdzunaProvider itself answers (keyword/location/
    salary/job_type/posted_within_days/pagination) over a fixed, varied,
    locally-generated dataset (DEMO_JOBS). Every filter with no Adzuna
    query-parameter equivalent (remote/hybrid, experience level, company,
    skills, industry) is already applied generically by
    app/core/job_search.py on top of whatever this returns -- this class
    must not duplicate that."""

    async def search(self, params: JobSearchParams) -> JobSearchResult:
        candidates = list(DEMO_JOBS)

        if params.keywords:
            keywords = params.keywords.lower()
            candidates = [
                job
                for job in candidates
                if keywords in job.title.lower() or keywords in job.description.lower() or keywords in job.company.lower()
            ]
        if params.location:
            location = params.location.lower()
            candidates = [job for job in candidates if location in job.location.lower()]
        if params.salary_min is not None:
            candidates = [job for job in candidates if (job.salary_max or 0) >= params.salary_min]
        if params.salary_max is not None:
            candidates = [job for job in candidates if (job.salary_min or 0) <= params.salary_max]
        if params.posted_within_days is not None:
            cutoff = utcnow() - timedelta(days=params.posted_within_days)
            candidates = [job for job in candidates if job.posted_at and job.posted_at >= cutoff]
        candidates = [job for job in candidates if _job_type_matches(job, params.job_type)]

        total = len(candidates)
        start = (params.page - 1) * params.results_per_page
        end = start + params.results_per_page
        return JobSearchResult(jobs=candidates[start:end], total_results=total, page=params.page)


# ---------------------------------------------------------------------------
# DemoLLMProvider: real, deterministic, offline text analysis
# ---------------------------------------------------------------------------

_TECH_VOCAB = [
    "Python", "Java", "JavaScript", "TypeScript", "SQL", "R", "Go", "Scala", "C++",
    "PyTorch", "TensorFlow", "Scikit-learn", "Keras", "Pandas", "NumPy", "Spark", "Hadoop",
    "Airflow", "dbt", "Kafka", "Snowflake", "BigQuery", "Redshift",
    "AWS", "GCP", "Azure", "Docker", "Kubernetes", "Terraform", "CI/CD",
    "PostgreSQL", "MySQL", "MongoDB", "Redis", "Elasticsearch",
    "FastAPI", "Django", "Flask", "React", "Node.js", "REST APIs", "GraphQL",
    "LLMs", "Prompt Engineering", "Transformers", "BERT", "NLP", "Computer Vision", "OpenCV", "CUDA",
    "MLflow", "MLOps", "Tableau", "Power BI", "Looker", "Excel", "Git", "Linux",
]
_SOFT_SKILL_VOCAB = [
    "communication", "leadership", "teamwork", "collaboration", "problem solving", "problem-solving",
    "adaptability", "time management", "critical thinking", "mentoring", "stakeholder management",
    "ownership", "attention to detail", "analytical thinking", "cross-functional collaboration",
]
_CERT_VOCAB = [
    "AWS Certified", "Azure Certified", "Google Cloud Certified", "PMP", "Scrum Master",
    "CSM", "CISSP", "CFA", "Six Sigma", "Databricks Certified", "TensorFlow Developer Certificate",
]
_DEGREE_PATTERN = re.compile(
    r"\b(bachelor'?s?|master'?s?|ph\.?d\.?|doctorate|b\.?sc\.?|m\.?sc\.?|b\.?a\.?|m\.?a\.?|b\.?s\.?|m\.?s\.?)\b",
    re.IGNORECASE,
)
_YEARS_PATTERN = re.compile(r"\b(\d{1,2})\+?\s*(?:-\s*\d{1,2}\s*)?\+?\s*years?\b", re.IGNORECASE)
_PREFERRED_MARKERS = re.compile(
    r"\b(nice to have|preferred|bonus|a plus|desirable|advantageous|ideally)\b", re.IGNORECASE
)
_ACTION_VERBS = [
    "build", "building", "design", "designing", "develop", "developing", "manage", "managing",
    "lead", "leading", "own", "owning", "collaborate", "collaborating", "implement", "implementing",
    "architect", "architecting", "deploy", "deploying", "maintain", "maintaining", "analyze", "analyzing",
    "optimize", "optimizing", "mentor", "mentoring", "drive", "driving", "deliver", "delivering",
    "create", "creating", "support", "supporting", "research", "researching", "integrate", "integrating",
]
_STOPWORDS = frozenset(
    "the a an and or of to in for with on at by from is are be as this that will you your our we "
    "have has it their they team role work experience skills years including strong".split()
)
_WORD_RE = re.compile(r"[A-Za-z][A-Za-z+.#-]{2,}")


def _split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+|\n+", text)
    return [p.strip() for p in parts if p.strip()]


def _find_vocab_hits(text: str, vocab: list[str]) -> list[str]:
    hits: list[str] = []
    for term in vocab:
        if re.search(rf"(?<![A-Za-z0-9]){re.escape(term)}(?![A-Za-z0-9])", text, re.IGNORECASE):
            hits.append(term)
    return hits


def _top_keywords(text: str, limit: int = 12) -> list[str]:
    counts: dict[str, int] = {}
    for match in _WORD_RE.finditer(text.lower()):
        # _WORD_RE's character class includes '.'/'#'/'+'/'-' so a real
        # embedded token like "Node.js"/"C++"/"C#" isn't split apart, but
        # that also lets ordinary sentence-final punctuation (e.g.
        # "required.") ride along -- strip only TRAILING punctuation, never
        # touching a genuine embedded one.
        word = match.group(0).strip(".+#-")
        if word in _STOPWORDS or len(word) < 4:
            continue
        counts[word] = counts.get(word, 0) + 1
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return [word for word, _count in ranked[:limit]]


def analyze_job_description_text(jd_text: str) -> dict:
    """Real, deterministic, offline JD analysis -- different JD text
    genuinely produces different output (unlike fake_providers.py's fixed
    canned response). Returns exactly jd_analysis.JD_ANALYSIS_KEYS'
    shape (every value a list of strings)."""
    sentences = _split_sentences(jd_text)

    required_sentences = [s for s in sentences if not _PREFERRED_MARKERS.search(s)]
    preferred_sentences = [s for s in sentences if _PREFERRED_MARKERS.search(s)]

    all_tech_hits = _find_vocab_hits(jd_text, _TECH_VOCAB)
    preferred_text = " ".join(preferred_sentences)
    preferred_tech = set(_find_vocab_hits(preferred_text, _TECH_VOCAB)) if preferred_sentences else set()
    required_skills = [t for t in all_tech_hits if t not in preferred_tech]
    preferred_skills = [t for t in all_tech_hits if t in preferred_tech]

    responsibilities = [
        s for s in required_sentences
        if any(re.search(rf"\b{verb}\b", s, re.IGNORECASE) for verb in _ACTION_VERBS)
    ][:8]

    qualifications = [
        s for s in sentences
        if _YEARS_PATTERN.search(s) or _DEGREE_PATTERN.search(s)
    ][:6]

    experience_requirements = sorted(set(m.group(0).strip() for m in _YEARS_PATTERN.finditer(jd_text)))

    education_requirements = [s for s in sentences if _DEGREE_PATTERN.search(s)][:4]

    certifications = _find_vocab_hits(jd_text, _CERT_VOCAB)

    keywords = _top_keywords(jd_text)

    soft_skills = _find_vocab_hits(jd_text, _SOFT_SKILL_VOCAB)

    return {
        "required_skills": required_skills or all_tech_hits,
        "preferred_skills": preferred_skills,
        "responsibilities": responsibilities,
        "qualifications": qualifications,
        "experience_requirements": experience_requirements,
        "education_requirements": education_requirements,
        "technologies": all_tech_hits,
        "certifications": certifications,
        "keywords": keywords,
        "soft_skills": soft_skills,
    }


def _overlap_score(text: str | None, keywords: set[str]) -> int:
    if not text or not keywords:
        return 0
    lowered = text.lower()
    return sum(1 for kw in keywords if kw and kw.lower() in lowered)


def _tailor_response_text(user_prompt: str) -> str:
    """Real, input-driven reordering (never invents text): project entries
    are ranked by how many of the JD's own extracted keywords/skills appear
    in that project's existing bullets, and skills are reordered so the
    JD-relevant ones come first. Every bullet echoes back verbatim, so
    tailoring.py's evidence guard trivially passes -- same fabrication-
    safety guarantee as fake_providers.py's identity-mapped tailor."""
    original = json.loads(user_prompt)
    jd_analysis = original.get("job") or original.get("job_description_analysis") or {}
    keyword_pool: set[str] = set()
    for key in ("required_skills", "preferred_skills", "technologies", "keywords"):
        keyword_pool.update(str(k) for k in (jd_analysis.get(key) or []))

    bullets = original.get("bullets") or []
    projects = [e for e in (original.get("entries") or []) if e.get("type") == "project"]
    for project in projects:
        project["_text"] = str(project.get("heading") or "") + " " + " ".join(
            b["text"] for b in bullets if b.get("entry") == project["id"]
        )
    ranked_projects = sorted(projects, key=lambda p: -_overlap_score(p["_text"], keyword_pool))

    skills = original.get("skills") or {}
    reordered_skills = {
        category: sorted(values or [], key=lambda s: -_overlap_score(s, keyword_pool))
        for category, values in skills.items()
    }

    return json.dumps(
        {
            "summary": original.get("summary"),
            "bullets": [{"id": b["id"], "text": b["text"]} for b in bullets],
            "projects_order": [int(p["id"][1:]) for p in ranked_projects],
            "skills": reordered_skills,
        }
    )


class DemoLLMProvider(LLMProvider):
    """Offline stand-in for AnthropicProvider. Dispatches on the system
    prompt's own wording, same technique fake_providers.FakeLLMProvider
    uses (LLMProvider.complete()'s interface has no other way to tell
    jd_analysis.py's caller apart from tailoring.py's)."""

    async def complete(self, *, system: str, user: str, max_tokens: int = 1024, json_mode: bool = False) -> str:
        if "resume tailoring assistant" in system.lower():
            return _tailor_response_text(user)
        return json.dumps(analyze_job_description_text(user))
