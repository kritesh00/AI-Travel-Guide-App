from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field


# ---- auth / user
class SendOTPRequest(BaseModel):
    email: EmailStr


class SendOTPResponse(BaseModel):
    message: str
    dev_otp: str | None = Field(None, description="Only present when DEBUG_RETURN_OTP=true (development).")


class VerifyOTPRequest(BaseModel):
    email: EmailStr
    code: str = Field(min_length=4, max_length=8)


class UserOut(BaseModel):
    id: UUID
    email: str
    name: str
    subscription_status: str
    subscription_expires_at: datetime | None
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    is_new_user: bool
    user: UserOut


class UpdateProfileRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)


# ---- places / jobs
class PlaceSummary(BaseModel):
    id: UUID
    google_place_id: str
    name: str
    address: str
    lat: float
    lng: float


class PlaceOut(PlaceSummary):
    description: str
    history: str
    architecture: str
    significance: str
    visitor_info: str
    facts: list[str]
    maps_url: str


class CandidateOut(BaseModel):
    index: int
    google_place_id: str
    name: str
    address: str
    lat: float
    lng: float
    confidence: float


class JobOut(BaseModel):
    job_id: UUID
    status: str
    confidence: float | None = None
    place: PlaceOut | None = None
    candidates: list[CandidateOut] = []
    error: str | None = None
    image_url: str
    created_at: datetime


class ConfirmRequest(BaseModel):
    candidate_index: int = Field(ge=0, le=2)


class HistoryItem(BaseModel):
    job_id: UUID
    place: PlaceSummary
    confidence: float | None
    image_url: str
    identified_at: datetime


# ---- chat
class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


class ChatMessageOut(BaseModel):
    id: UUID
    role: str
    content: str
    created_at: datetime


class ChatReply(BaseModel):
    session_id: UUID
    user_message: ChatMessageOut
    assistant_message: ChatMessageOut


# ---- billing
class CheckoutRequest(BaseModel):
    plan: str = Field(examples=["pro_monthly"])


class CheckoutOut(BaseModel):
    subscription_id: UUID
    payment_id: UUID
    provider_ref: str
    plan: str
    amount: int
    currency: str
    status: str
    note: str


class PlanOut(BaseModel):
    id: str
    amount: int
    currency: str
    days: int


class SubscriptionOut(BaseModel):
    is_active: bool
    plan: str | None
    expires_at: datetime | None
    available_plans: list[PlanOut]
