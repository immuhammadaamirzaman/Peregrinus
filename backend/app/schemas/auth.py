"""Authentication-related schemas."""

from __future__ import annotations

from typing import Annotated

from pydantic import AfterValidator, BaseModel, EmailStr, Field

from app.core.security import MIN_PASSWORD_LENGTH, is_acceptable_password


def _enforce_password_policy(value: str) -> str:
    """Apply the same floor as privileged accounts: a sane minimum length
    and a rejection of well-known weak values."""
    if not is_acceptable_password(value):
        raise ValueError(
            f"Password must be at least {MIN_PASSWORD_LENGTH} characters "
            "and not a commonly used password."
        )
    return value


# Any password being set, as opposed to one being checked.
NewPassword = Annotated[
    str,
    Field(min_length=MIN_PASSWORD_LENGTH, max_length=128),
    AfterValidator(_enforce_password_policy),
]


class RegisterRequest(BaseModel):
    email: EmailStr
    password: NewPassword
    full_name: str | None = Field(default=None, max_length=255)


class ForgotPasswordRequest(BaseModel):
    # Not EmailStr: it rejects reserved domains, so the default first admin
    # (admin@datamovers.local) could never ask. This is only looked up.
    email: str = Field(min_length=1, max_length=255)


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=1, max_length=2000)
    password: NewPassword


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: NewPassword


class Token(BaseModel):
    """Login/refresh response. The refresh token is delivered as an httpOnly
    cookie (not in the body), so it is never exposed to JavaScript."""

    access_token: str
    token_type: str = "bearer"
