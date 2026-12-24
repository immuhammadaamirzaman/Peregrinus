"""Admin-facing user management: list, approve/reject, role changes, delete."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.exceptions import ConflictError, InvalidStateError, NotFoundError
from app.models.enums import Role, UserStatus
from app.models.user import User
from app.schemas.user import PasswordResetLink
from app.services import auth_service

logger = logging.getLogger(__name__)


async def list_users(db: AsyncSession) -> Sequence[User]:
    result = await db.execute(select(User).order_by(User.created_at.desc()))
    return result.scalars().all()


async def get_user_or_404(db: AsyncSession, user_id: uuid.UUID) -> User:
    user = await db.get(User, user_id)
    if user is None:
        raise NotFoundError("User not found.")
    return user


async def set_role(
    db: AsyncSession, user_id: uuid.UUID, role: Role, acting_user: User
) -> User:
    if user_id == acting_user.id:
        raise InvalidStateError("You cannot change your own role.")
    user = await get_user_or_404(db, user_id)
    user.role = role
    return user


async def set_status(
    db: AsyncSession, user_id: uuid.UUID, status: UserStatus, acting_user: User
) -> User:
    """Approve, reject, disable or re-enable an account."""
    if user_id == acting_user.id:
        raise InvalidStateError("You cannot change your own account status.")
    user = await get_user_or_404(db, user_id)
    user.status = status
    return user


async def create_reset_link(
    db: AsyncSession, user_id: uuid.UUID, acting_user: User
) -> PasswordResetLink:
    """Create a password-reset link for an admin to pass on."""
    if user_id == acting_user.id:
        # Otherwise a hijacked session could skip the current-password check.
        raise InvalidStateError("Change your own password in Settings.")
    user = await get_user_or_404(db, user_id)
    if not user.can_login:
        raise InvalidStateError("Approve this account before resetting its password.")

    lifetime = timedelta(hours=settings.admin_reset_link_expire_hours)
    logger.info("Admin %s created a password-reset link for %s", acting_user.email, user.email)
    return PasswordResetLink(
        url=auth_service.build_reset_link(user, lifetime),
        expires_at=datetime.now(timezone.utc) + lifetime,
    )


async def delete_user(
    db: AsyncSession, user_id: uuid.UUID, acting_user: User
) -> None:
    if user_id == acting_user.id:
        raise InvalidStateError("You cannot delete your own account.")
    user = await get_user_or_404(db, user_id)
    await db.delete(user)
    try:
        await db.flush()
    except IntegrityError as exc:
        # ON DELETE RESTRICT: a migration still references their connections.
        raise ConflictError(
            "This user's connections are used by other users' migrations. "
            "Delete those migrations first."
        ) from exc


async def update_preferences(
    db: AsyncSession, user: User, preferences: dict
) -> User:
    """Merge the given preferences dict into the user's current preferences."""
    current = dict(user.preferences or {})
    current.update(preferences)
    user.preferences = current
    return user
