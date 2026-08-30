from pydantic import BaseModel


class ProfileUpdate(BaseModel):
    phone: str | None = None
    location: str | None = None
    current_role: str | None = None
    target_roles: list[str] | None = None
    years_experience: int | None = None
    industries: list[str] | None = None
    skills: dict | None = None
    preferred_countries: list[str] | None = None
    preferred_cities: list[str] | None = None
    remote_preference: str | None = None
    salary_min: int | None = None
    salary_max: int | None = None
    salary_currency: str | None = None
    job_types: list[str] | None = None
    work_authorization: str | None = None
