from typing import Any, Literal

from pydantic import BaseModel, Field

LangCode = Literal["en", "te", "hi", "ta", "kn", "ml", "bn", "mr", "gu", "pa", "or", "ur", "as"]


class Profile(BaseModel):
    age: int | None = Field(default=None, ge=0, le=120)
    state: str | None = Field(default=None, max_length=60)
    district: str | None = Field(default=None, max_length=60)
    occupation: str | None = Field(default=None, max_length=40)
    annual_income: int | None = Field(default=None, ge=0, le=1_000_000_000)
    education: str | None = Field(default=None, max_length=40)
    category: str | None = Field(default=None, max_length=20)
    gender: str | None = Field(default=None, max_length=20)
    needs: list[str] = Field(default_factory=list, max_length=10)


class AssistantRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    profile: Profile = Field(default_factory=Profile)
    language: LangCode = "en"


class TranslateRequest(BaseModel):
    texts: list[str] = Field(min_length=1, max_length=100)
    target_language: LangCode


class EligibilityRequest(BaseModel):
    profile: Profile = Field(default_factory=Profile)
    scheme_ids: list[str] | None = None


class UploadedDocItem(BaseModel):
    id: str = Field(min_length=1, max_length=60)
    name: str = Field(min_length=1, max_length=200)
    filename: str | None = Field(default=None, max_length=200)


class ApplicationCreate(BaseModel):
    scheme_id: str = Field(min_length=1, max_length=160)
    eligibility_status: Literal["eligible", "not_eligible", "needs_verification"] = "needs_verification"
    form_data: dict[str, Any] = Field(default_factory=dict)
    uploaded_docs: list[UploadedDocItem] = Field(default_factory=list)


class ApplicationStatusUpdate(BaseModel):
    status: Literal["Submitted", "Under Review", "Approved", "Rejected"]
