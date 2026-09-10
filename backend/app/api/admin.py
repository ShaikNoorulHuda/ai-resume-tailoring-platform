from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, require_csrf_header, require_role
from app.core.timeutil import utcnow
from app.database import get_db
from app.models.audit import AuditLog
from app.models.job_state import JobState
from app.models.resume_version import ResumeVersion
from app.models.token import PasswordResetToken, RefreshToken
from app.models.usage_event import UsageEvent
from app.models.user import User, UserRole
from app.schemas.admin import AdminUserUpdate

router = APIRouter()


def _user_row(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role.value,
        "is_active": user.is_active,
        "created_at": user.created_at.isoformat(),
        "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
    }


def _revoke_active_tokens(db: Session, user_id: str) -> None:
    tokens = db.scalars(
        select(RefreshToken).where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
    ).all()
    now = utcnow()
    for token in tokens:
        token.revoked_at = now


def _is_last_active_admin(db: Session, user: User) -> bool:
    """True if `user` is currently an active ADMIN and no *other* active
    ADMIN exists -- i.e. an action that removes this user's admin status
    or active status would leave zero active admins."""
    if user.role != UserRole.ADMIN or not user.is_active:
        return False
    other_active_admins = db.scalar(
        select(func.count(User.id)).where(
            User.role == UserRole.ADMIN, User.is_active.is_(True), User.id != user.id
        )
    )
    return other_active_admins == 0


@router.get("/users", dependencies=[Depends(require_role(UserRole.ADMIN))])
def list_users(
    q: str | None = Query(default=None),
    role: UserRole | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    db: Session = Depends(get_db),
):
    stmt = select(User)
    if q:
        stmt = stmt.where(User.email.ilike(f"%{q}%"))
    if role is not None:
        stmt = stmt.where(User.role == role)
    if is_active is not None:
        stmt = stmt.where(User.is_active == is_active)
    users = db.scalars(stmt.order_by(User.created_at.desc())).all()
    return {"data": [_user_row(u) for u in users], "error": None}


@router.patch(
    "/users/{user_id}",
    dependencies=[Depends(require_role(UserRole.ADMIN)), Depends(require_csrf_header)],
)
def update_user(
    user_id: str,
    payload: AdminUserUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    if payload.role is not None and user_id == current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot change your own role")

    removes_admin_status = payload.role is not None and payload.role != UserRole.ADMIN
    removes_active_status = payload.is_active is False
    if (removes_admin_status or removes_active_status) and _is_last_active_admin(db, user):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cannot remove the last active admin")

    changes: dict[str, dict[str, object]] = {}
    if payload.role is not None and payload.role != user.role:
        changes["role"] = {"from": user.role.value, "to": payload.role.value}
        user.role = payload.role
    if payload.is_active is not None and payload.is_active != user.is_active:
        changes["is_active"] = {"from": user.is_active, "to": payload.is_active}
        user.is_active = payload.is_active
        if not payload.is_active:
            _revoke_active_tokens(db, user.id)

    if changes:
        db.add(
            AuditLog(
                user_id=current_user.id, action="admin_user_update", target_type="user", target_id=user.id,
                meta=changes,
            )
        )
    db.commit()
    db.refresh(user)
    return {"data": _user_row(user), "error": None}


@router.delete(
    "/users/{user_id}",
    dependencies=[Depends(require_role(UserRole.ADMIN)), Depends(require_csrf_header)],
)
def delete_user(
    user_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if user_id == current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot delete your own account")
    # Defense-in-depth, not currently reachable: require_role(ADMIN) means
    # current_user is always an active admin distinct from `user` at this
    # point (self-delete is already handled above), so `user` can never be
    # the *last* active admin -- current_user is always another one. Kept
    # so this route degrades safely if the self-delete check above is ever
    # changed independently.
    if _is_last_active_admin(db, user):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cannot remove the last active admin")

    deleted_meta = {"email": user.email, "role": user.role.value}

    # None of these six tables cascade from User via an ORM relationship
    # (only UserProfile/Resume/JobDescription do), and this repo's SQLite
    # connection doesn't enforce PRAGMA foreign_keys -- bulk-deleting them
    # explicitly is what actually revokes the user's sessions (deleting
    # refresh_tokens outright, not just marking revoked_at) and avoids
    # leaving orphaned rows behind.
    db.execute(delete(RefreshToken).where(RefreshToken.user_id == user.id))
    db.execute(delete(PasswordResetToken).where(PasswordResetToken.user_id == user.id))
    db.execute(delete(JobState).where(JobState.user_id == user.id))
    db.execute(delete(ResumeVersion).where(ResumeVersion.user_id == user.id))
    db.execute(delete(AuditLog).where(AuditLog.user_id == user.id))
    db.execute(delete(UsageEvent).where(UsageEvent.user_id == user.id))
    db.delete(user)  # cascades UserProfile/Resume/JobDescription via their existing relationships

    db.add(
        AuditLog(
            user_id=current_user.id, action="admin_user_delete", target_type="user", target_id=user_id,
            meta=deleted_meta,
        )
    )
    db.commit()
    return {"data": {"deleted": True}, "error": None}
