"""Admin user-management endpoints (all require the ADMIN role)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_admin
from app.database import DbSession
from app.models.user import User
from app.schemas.user import PasswordResetLink, UserRead, UserRoleUpdate, UserStatusUpdate
from app.services import user_service

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=list[UserRead])
async def list_users(
    db: AsyncSession = DbSession,
    _: User = Depends(require_admin),
) -> list[User]:
    return list(await user_service.list_users(db))


@router.get("/{user_id}", response_model=UserRead)
async def get_user(
    user_id: uuid.UUID,
    db: AsyncSession = DbSession,
    _: User = Depends(require_admin),
) -> User:
    return await user_service.get_user_or_404(db, user_id)


@router.patch("/{user_id}/role", response_model=UserRead)
async def update_role(
    user_id: uuid.UUID,
    body: UserRoleUpdate,
    db: AsyncSession = DbSession,
    admin: User = Depends(require_admin),
) -> User:
    return await user_service.set_role(db, user_id, body.role, admin)


@router.patch("/{user_id}/status", response_model=UserRead)
async def update_status(
    user_id: uuid.UUID,
    body: UserStatusUpdate,
    db: AsyncSession = DbSession,
    admin: User = Depends(require_admin),
) -> User:
    """Approve / reject / disable / re-enable an account."""
    return await user_service.set_status(db, user_id, body.status, admin)


@router.post("/{user_id}/password-reset-link", response_model=PasswordResetLink)
async def create_password_reset_link(
    user_id: uuid.UUID,
    db: AsyncSession = DbSession,
    admin: User = Depends(require_admin),
) -> PasswordResetLink:
    """Create a one-time link for the user to choose a new password."""
    return await user_service.create_reset_link(db, user_id, admin)


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(
    user_id: uuid.UUID,
    db: AsyncSession = DbSession,
    admin: User = Depends(require_admin),
) -> None:
    await user_service.delete_user(db, user_id, admin)
