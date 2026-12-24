"""Base request model shared by every context's Pydantic schemas."""
from pydantic import BaseModel, ConfigDict, field_validator


class StrictBody(BaseModel):
    model_config=ConfigDict(extra="forbid",strict=True)

    @field_validator("*",mode="before")
    @classmethod
    def legal_text(cls,v):
        if isinstance(v,str):
            if "\x00" in v:
                raise ValueError("不可包含 NUL")
            v.encode("utf-8")
        return v
