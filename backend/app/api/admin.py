from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, require_csrf_header, require_role
from app.core.timeutil import utcnow
from app.database import get_db
from app.models.audit import AuditLog
from app.models.token import RefreshToken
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
