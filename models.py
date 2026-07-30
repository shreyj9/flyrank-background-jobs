from pydantic import BaseModel, Field, field_validator


class JobCreate(BaseModel):
    text: str = Field(min_length=1, max_length=20_000)
    max_attempts: int = Field(default=3, ge=1, le=5)
    simulate_failures: int = Field(default=0, ge=0, le=5)

    @field_validator("text")
    @classmethod
    def text_must_not_be_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("text cannot be blank")
        return cleaned
