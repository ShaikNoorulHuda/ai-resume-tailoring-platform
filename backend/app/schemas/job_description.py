from pydantic import BaseModel, model_validator


class JobDescriptionCreate(BaseModel):
    title: str | None = None
    text: str | None = None
    url: str | None = None

    @model_validator(mode="after")
    def check_exactly_one_source(self) -> "JobDescriptionCreate":
        provided = [v for v in (self.text, self.url) if v]
        if len(provided) != 1:
            raise ValueError("Provide exactly one of `text` or `url`")
        return self
