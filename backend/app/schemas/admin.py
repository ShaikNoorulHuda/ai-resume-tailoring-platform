from pydantic import BaseModel, model_validator

from app.models.user import UserRole


class AdminUserUpdate(BaseModel):
    is_active: bool | None = None
    role: UserRole | None = None

    @model_validator(mode="after")
    def _at_least_one_field(self):
        if self.is_active is None and self.role is None:
            raise ValueError("At least one of is_active or role must be provided")
        return self
