from typing import Literal

from pydantic import BaseModel


class JobStateUpdate(BaseModel):
    state: Literal["saved", "hidden"]
