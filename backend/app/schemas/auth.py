import uuid
from datetime import datetime
from pydantic import BaseModel, ConfigDict, EmailStr, Field

class RegisterRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=160)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)

class LoginRequest(BaseModel):
    # Plain string, not EmailStr: login must return the same generic error
    # for any unknown/malformed identifier (no enumeration), and seeded
    # demo accounts use demo@hisabai.local which EmailStr rejects.
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=128)

class VerifyEmailRequest(BaseModel):
    token: str = Field(min_length=10)

class ForgotPasswordRequest(BaseModel):
    email: EmailStr

class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=10)
    new_password: str = Field(min_length=8, max_length=128)

class SelectBusinessRequest(BaseModel):
    business_id: uuid.UUID

class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    email: str
    full_name: str
    preferred_language: str = "en"
    is_active: bool
    email_verified_at: datetime | None
    last_login_at: datetime | None

class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    active_business_id: uuid.UUID | None = None
    user: UserOut
    # Development/test mail adapter only; always None outside development.
    dev_verification_token: str | None = None

class MeResponse(BaseModel):
    user: UserOut
    active_business_id: uuid.UUID | None = None

class MessageResponse(BaseModel):
    message: str
    dev_token: str | None = None


from typing import Literal

class ProfileUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=160)
    preferred_language: Literal["en", "ur", "ur-roman"] | None = None

class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=8, max_length=256)
