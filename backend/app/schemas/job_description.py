from pydantic import BaseModel, Field, model_validator


class JobDescriptionCreate(BaseModel):
    title: str | None = None
    # max_length mirrors app/api/job_descriptions.py's MAX_RAW_TEXT_LENGTH
    # (50_000) -- kept as a literal, not an import, to avoid the schema
    # module depending on the API module; the route's own check still
    # applies independently to text extracted from a fetched `url`.
    text: str | None = Field(default=None, max_length=50_000)
    url: str | None = Field(default=None, max_length=2048)

    @model_validator(mode="after")
    def check_exactly_one_source(self) -> "JobDescriptionCreate":
        provided = [v for v in (self.text, self.url) if v]
        if len(provided) != 1:
            raise ValueError("Provide exactly one of `text` or `url`")
        return self
