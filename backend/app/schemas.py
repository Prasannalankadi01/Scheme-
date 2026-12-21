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
    source_language: LangCode | None = None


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
    admin_remark: str | None = Field(default=None, max_length=1000)


class DocumentReviewUpdate(BaseModel):
    status: Literal["Pending", "Verified", "Rejected"]
    review_reason: str | None = Field(default=None, max_length=500)


class AnnouncementPayload(BaseModel):
    title_en: str = Field(min_length=2, max_length=200)
    title_te: str | None = Field(default=None, max_length=200)
    body_en: str = Field(min_length=2, max_length=2000)
    body_te: str | None = Field(default=None, max_length=2000)
    is_active: bool = True


class SchemeDocInput(BaseModel):
    id: str = Field(min_length=1, max_length=60)
    name: str = Field(min_length=1, max_length=200)


class SchemeStepInput(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    detail: str = Field(min_length=1, max_length=1000)


class AdminSchemePayload(BaseModel):
    id: str | None = Field(default=None, max_length=160)
    name: str = Field(min_length=2, max_length=300)
    level: Literal["State", "Central", "Union Territory"] = "State"
    state: str = Field(min_length=1, max_length=80)
    category: str = Field(min_length=1, max_length=80)
    summary: str = Field(min_length=2, max_length=2000)
    benefit: str | None = Field(default="", max_length=1000)
    official_url: str | None = Field(default=None, max_length=500)
    apply_url: str | None = Field(default=None, max_length=500)
    source_document: str | None = Field(default="admin-entry", max_length=200)
    verification_status: Literal["needs_verification", "verified", "demo"] = "needs_verification"
    documents: list[SchemeDocInput] = Field(default_factory=list)
    steps: list[SchemeStepInput] = Field(default_factory=list)
    eligibility_text: str | None = Field(default="", max_length=2000)


class SchemeVisibilityUpdate(BaseModel):
    is_hidden: bool


class UserBlockUpdate(BaseModel):
    is_active: bool


class SignupRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str | None = Field(default=None, max_length=255)
    mobile_number: str | None = Field(default=None, max_length=25)
    password: str = Field(min_length=1, max_length=256)
    confirm_password: str = Field(min_length=1, max_length=256)
    preferred_language: LangCode = "en"
    age: int | None = Field(default=None, ge=1, le=120)
    gender: str | None = Field(default=None, max_length=20)
    state: str | None = Field(default=None, max_length=60)
    district: str | None = Field(default=None, max_length=60)
    occupation_category: str | None = Field(default=None, max_length=40)
    annual_income_range: str | None = Field(default=None, max_length=40)


class LoginRequest(BaseModel):
    identifier: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=1, max_length=256)
    remember_me: bool = False


class ForgotPasswordRequest(BaseModel):
    identifier: str = Field(min_length=1, max_length=255)


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=10, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)
    confirm_password: str = Field(min_length=1, max_length=256)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)
    confirm_password: str = Field(min_length=1, max_length=256)


class UserProfileUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    email: str | None = Field(default=None, max_length=255)
    mobile_number: str | None = Field(default=None, max_length=25)
    preferred_language: LangCode | None = None
    age: int | None = Field(default=None, ge=1, le=120)
    gender: str | None = Field(default=None, max_length=20)
    state: str | None = Field(default=None, max_length=60)
    district: str | None = Field(default=None, max_length=60)
    occupation_category: str | None = Field(default=None, max_length=40)
    annual_income_range: str | None = Field(default=None, max_length=40)
