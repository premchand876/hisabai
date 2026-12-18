import uuid
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

LANGUAGES = ("en", "ur", "ur-roman")


def _check_currency(v):
    if v is None:
        return v
    v = v.strip().upper()
    if len(v) != 3 or not v.isalpha():
        raise ValueError("currency_code must be a 3-letter code such as PKR")
    return v


def _check_timezone(v):
    if v is None:
        return v
    try:
        ZoneInfo(v)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError(f"Unknown timezone: {v}")
    return v


def _check_language(v):
    if v is None:
        return v
    if v not in LANGUAGES:
        raise ValueError("preferred_language must be one of: en, ur, ur-roman")
    return v

RoleName = Literal["owner", "admin", "staff"]
MemberStatus = Literal["active", "invited", "suspended"]

class BusinessCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    business_type: str = Field(default="retail", max_length=80)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=40)
    address: str | None = None
    currency_code: str = Field(default="PKR", min_length=3, max_length=3)
    timezone: str = Field(default="Asia/Karachi", max_length=64)
    preferred_language: str = Field(default="en", max_length=16)
    @field_validator("currency_code")
    @classmethod
    def _cur(cls, v: str) -> str: return _check_currency(v)
    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str) -> str: return _check_timezone(v)
    @field_validator("preferred_language")
    @classmethod
    def _lang(cls, v: str) -> str: return _check_language(v)

class BusinessUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    business_type: str | None = Field(default=None, max_length=80)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=40)
    address: str | None = None
    currency_code: str | None = Field(default=None, min_length=3, max_length=3)
    timezone: str | None = Field(default=None, max_length=64)
    preferred_language: str | None = Field(default=None, max_length=16)
    @field_validator("currency_code")
    @classmethod
    def _cur(cls, v: str | None) -> str | None: return _check_currency(v)
    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str | None) -> str | None: return _check_timezone(v)
    @field_validator("preferred_language")
    @classmethod
    def _lang(cls, v: str | None) -> str | None: return _check_language(v)

class BusinessOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    business_type: str
    email: str | None
    phone: str | None
    address: str | None
    currency_code: str
    timezone: str
    preferred_language: str
    is_active: bool

class MembershipOut(BaseModel):
    membership_id: uuid.UUID
    role: str
    permissions: list[str]
    status: str
    business: BusinessOut

class MemberOut(BaseModel):
    membership_id: uuid.UUID
    user_id: uuid.UUID
    email: str
    full_name: str
    role: str
    permissions: list[str]
    status: str

class MemberAdd(BaseModel):
    email: EmailStr
    role: RoleName = "staff"
    permissions: list[str] | None = None

class MemberUpdate(BaseModel):
    role: RoleName | None = None
    status: MemberStatus | None = None
    permissions: list[str] | None = None
