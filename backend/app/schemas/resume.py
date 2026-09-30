from pydantic import BaseModel, Field


class PersonalInformation(BaseModel):
    name: str | None = None
    email: str | None = None
    phone: str | None = None
    location: str | None = None
    links: list[str] = []


class ExperienceEntry(BaseModel):
    title: str
    company: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    description: str | None = None


class EducationEntry(BaseModel):
    degree: str
    institution: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    description: str | None = None


class Skills(BaseModel):
    programming: list[str] = []
    data: list[str] = []
    cloud: list[str] = []
    ai_ml: list[str] = []
    databases: list[str] = []
    tools: list[str] = []


class SkillEvidence(BaseModel):
    """The user's attestation for one job/project: which listed skills they
    genuinely used there, plus bullets they never wrote down. Keyed in
    ResumeProfile.skill_evidence by entry id ("e0" = experience[0],
    "p1" = projects[1]) — the same ids the tailoring prompt uses."""

    skills: list[str] = []
    notes: list[str] = []


class ResumeProfile(BaseModel):
    """The editable profile shape. Every field the parser can populate is
    declared here — a field missing from this schema would be silently
    dropped by `model_dump()` the first time the user saved the editor,
    destroying parsed data they never touched (this bit soft_skills,
    location and links before they were added)."""

    personal_information: PersonalInformation = PersonalInformation()
    summary: str | None = None
    education: list[EducationEntry] = []
    experience: list[ExperienceEntry] = []
    projects: list[str] = []
    skills: Skills = Field(default_factory=Skills)
    certifications: list[str] = []
    languages: list[str] = []
    achievements: list[str] = []
    soft_skills: list[str] = []
    skill_evidence: dict[str, SkillEvidence] = {}


class ResumeUpdate(BaseModel):
    structured_profile: ResumeProfile


class TailoredProfile(ResumeProfile):
    """A tailored version's profile: the resume shape plus the job keywords
    it lists as Key Skills. Every field a tailored profile carries must be
    declared here or an edit save silently drops it."""

    key_skills: list[str] = []


class TailoredProfileUpdate(BaseModel):
    structured_profile: TailoredProfile
