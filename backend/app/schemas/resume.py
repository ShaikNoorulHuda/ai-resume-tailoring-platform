from pydantic import BaseModel


class PersonalInformation(BaseModel):
    name: str | None = None
    email: str | None = None
    phone: str | None = None


class ResumeProfile(BaseModel):
    personal_information: PersonalInformation = PersonalInformation()
    summary: str | None = None
    education: list[dict] = []
    experience: list[dict] = []
    projects: list[str] = []
    skills: dict[str, list[str]] = {}
    certifications: list[str] = []
    languages: list[str] = []
    achievements: list[str] = []


class ResumeUpdate(BaseModel):
    structured_profile: ResumeProfile
