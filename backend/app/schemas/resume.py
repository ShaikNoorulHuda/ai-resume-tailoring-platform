from pydantic import BaseModel, Field


class PersonalInformation(BaseModel):
    name: str | None = None
    email: str | None = None
    phone: str | None = None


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


class Skills(BaseModel):
    programming: list[str] = []
    data: list[str] = []
    cloud: list[str] = []
    ai_ml: list[str] = []
    databases: list[str] = []
    tools: list[str] = []


class ResumeProfile(BaseModel):
    personal_information: PersonalInformation = PersonalInformation()
    summary: str | None = None
    education: list[EducationEntry] = []
    experience: list[ExperienceEntry] = []
    projects: list[str] = []
    skills: Skills = Field(default_factory=Skills)
    certifications: list[str] = []
    languages: list[str] = []
    achievements: list[str] = []


class ResumeUpdate(BaseModel):
    structured_profile: ResumeProfile
