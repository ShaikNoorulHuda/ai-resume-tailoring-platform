from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Band = Literal["Apply First", "Strong Match", "Consider", "Stretch", "Low Match"]


class BandMove(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    job_id: str
    title: str
    company: str | None
    url: str
    from_band: Band = Field(alias="from")
    to_band: Band = Field(alias="to")
    before: int
    after: int


class SkillGap(BaseModel):
    key: str
    skill: str
    jobs_asking: int
    jobs_to_strong: int
    jobs_to_apply_first: int
    avg_gain: float
    band_moves: list[BandMove]
    ad_wording: list[str]


class PathStop(BaseModel):
    skill: str
    new_strong: int
    cumulative_strong: int


class UnanalysedJob(BaseModel):
    id: str
    kind: Literal["job", "jd"]
    title: str
    analyse_url: str


class SkillGapsResponse(BaseModel):
    """GET /api/skill-gaps `data`. Every count is a counterfactual ("if you
    learned this skill"); see app/core/skill_gaps.py."""

    jobs_considered: int
    jobs_unanalysed: list[UnanalysedJob]
    capped: bool
    cap: int
    current_bands: dict[Band, int]
    skills: list[SkillGap]
    path: list[PathStop]
    hint: str | None
