"""Authentication endpoints: register, login, refresh, logout, passwords, me.

The refresh token is delivered and read as an **httpOnly** cookie scoped to the
auth path, so it is never exposed to JavaScript (XSS-safe) and is sent only on
auth requests. The access token is returned in the body for the SPA to hold in
memory and send as a Bearer header.
"""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.deps import get_current_user
from app.core.exceptions import AuthenticationError, EmailNotConfiguredError
from app.core.ratelimit import allow_reset_email, limiter
from app.database import DbSession
from app.models.user import User
from app.schemas.auth import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    RegisterRequest,
    ResetPasswordRequest,
    Token,
)
from app.schemas.user import UserPreferencesUpdate, UserRead
from app.services import auth_service, email_service, user_service
from app.services.auth_service import IssuedTokens

router = APIRouter(prefix="/auth", tags=["auth"])

REFRESH_COOKIE = "dm_refresh_token"
_REFRESH_PATH = f"{settings.api_v1_prefix}/auth"


def _set_refresh_cookie(response: Response, refresh_token: str) -> None:
    response.set_cookie(
        key=REFRESH_COOKIE,
        value=refresh_token,
        max_age=settings.refresh_token_expire_days * 86_400,
        httponly=True,
        secure=settings.is_production,  # require HTTPS in prod; relaxed for local dev
        samesite="strict",
        path=_REFRESH_PATH,
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(REFRESH_COOKIE, path=_REFRESH_PATH)


@router.post("/register", response_model=UserRead, status_code=status.HTTP_201_CREATED)
@limiter.limit(settings.rate_limit_auth)
async def register(
    request: Request, data: RegisterRequest, db: AsyncSession = DbSession
) -> User:
    """Self-service sign-up. Account is created PENDING admin approval."""
    return await auth_service.register(db, data)


@router.post("/login", response_model=Token)
@limiter.limit(settings.rate_limit_auth)
async def login(
    request: Request,
    response: Response,
    form: OAuth2PasswordRequestForm = Depends(),
    db: AsyncSession = DbSession,
) -> Token:
    """OAuth2 password flow. ``username`` is the user's email."""
    tokens: IssuedTokens = await auth_service.authenticate(db, form.username, form.password)
    _set_refresh_cookie(response, tokens.refresh_token)
    return Token(access_token=tokens.access_token)


@router.post("/refresh", response_model=Token)
@limiter.limit(settings.rate_limit_refresh)
async def refresh(
    request: Request,
    response: Response,
    db: AsyncSession = DbSession,
) -> Token:
    """Rotate the httpOnly refresh-token cookie into a fresh access token."""
    refresh_token = request.cookies.get(REFRESH_COOKIE)
    if not refresh_token:
        raise AuthenticationError("Missing refresh token.")
    tokens: IssuedTokens = await auth_service.refresh_tokens(db, refresh_token)
    _set_refresh_cookie(response, tokens.refresh_token)
    return Token(access_token=tokens.access_token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request, response: Response, db: AsyncSession = DbSession
) -> None:
    """Revoke the current refresh session and clear the cookie."""
    await auth_service.logout(db, request.cookies.get(REFRESH_COOKIE))
    _clear_refresh_cookie(response)


@router.post("/forgot-password", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit(settings.rate_limit_auth)
async def forgot_password(
    request: Request,
    data: ForgotPasswordRequest,
    background: BackgroundTasks,
    db: AsyncSession = DbSession,
) -> None:
    """Email a reset link. The response never reveals whether the account exists,
    neither by its content nor by its timing: the email is sent afterwards."""
    if not settings.email_configured:
        raise EmailNotConfiguredError()
    user = await auth_service.get_user_by_email(db, data.email.strip())
    if user is not None and user.can_login and allow_reset_email(user.email):
        lifetime = timedelta(minutes=settings.password_reset_expire_minutes)
        link = auth_service.build_reset_link(user, lifetime)
        background.add_task(email_service.send_reset_link, user.email, link)


@router.post("/reset-password", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit(settings.rate_limit_auth)
async def reset_password(
    request: Request,
    data: ResetPasswordRequest,
    background: BackgroundTasks,
    db: AsyncSession = DbSession,
) -> None:
    """Choose a new password using a reset link. Signs the user out everywhere."""
    user = await auth_service.reset_password(db, data.token, data.password)
    background.add_task(email_service.send_password_changed, user.email)


@router.post("/change-password", response_model=Token)
@limiter.limit(settings.rate_limit_auth)
async def change_password(
    request: Request,
    response: Response,
    data: ChangePasswordRequest,
    background: BackgroundTasks,
    db: AsyncSession = DbSession,
    current_user: User = Depends(get_current_user),
) -> Token:
    """Change your own password. Every other session is signed out."""
    tokens = await auth_service.change_password(
        db, current_user, data.current_password, data.new_password
    )
    background.add_task(email_service.send_password_changed, current_user.email)
    _set_refresh_cookie(response, tokens.refresh_token)
    return Token(access_token=tokens.access_token)


@router.get("/me", response_model=UserRead)
async def me(current_user: User = Depends(get_current_user)) -> User:
    return current_user


@router.patch("/me/preferences", response_model=UserRead)
async def update_my_preferences(
    body: UserPreferencesUpdate,
    db: AsyncSession = DbSession,
    current_user: User = Depends(get_current_user),
) -> User:
    """Persist the authenticated user's UI preferences (theme, custom themes, etc.)."""
    return await user_service.update_preferences(db, current_user, body.preferences)
