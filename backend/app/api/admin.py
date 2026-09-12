from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, require_csrf_header, require_role
from app.core.storage import StorageProvider, get_storage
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
    or active status would leave zero active admins.

    This is a plain, unlocked read used only as a fast up-front rejection
    of the common (non-racing) case, evaluated before `user` is mutated.
    It is NOT sufficient by itself to stop two concurrent requests from
    each observing "not the last admin" before either commits -- e.g.
    admin A disabling admin B while admin B simultaneously disables admin
    A, where each request's target is a different row so neither request
    is individually "the last admin" at read time, yet both succeeding
    leaves zero. Any caller that goes on to actually remove `user`'s
    admin/active status MUST re-verify with `_other_active_admins_locked`
    AFTER flushing that mutation -- see that function's docstring for why
    the ordering is what closes the race."""
    if user.role != UserRole.ADMIN or not user.is_active:
        return False
    other_active_admins = db.scalar(
        select(func.count(User.id)).where(
            User.role == UserRole.ADMIN, User.is_active.is_(True), User.id != user.id
        )
    )
    return other_active_admins == 0


def _other_active_admins_locked(db: Session, exclude_user_id: str) -> int:
    """Counts active ADMIN users other than `exclude_user_id`. Callers
    MUST call this only after `db.flush()`-ing (not committing) their own
    tentative admin/active-status-removing mutation to `exclude_user_id`'s
    row, and must `db.rollback()` (a plain, whole-transaction rollback --
    NOT `db.begin_nested()`/SAVEPOINT, which this repo's SQLite setup does
    not reliably roll back, per app/core/provider_settings.py's
    get_or_create) if this returns 0.

    That mutate-then-flush-then-count ordering is what actually closes
    the TOCTOU window that a plain read (`_is_last_active_admin`) can't:
    on this repo's SQLite-in-dev/test setup, flushing a real UPDATE/DELETE
    takes SQLite's whole-database RESERVED lock immediately, so a second
    concurrent request's own flush of a conflicting admin-removal blocks
    (up to pysqlite's default 5s busy timeout) until this transaction
    resolves -- it can no longer read a stale "admins remaining" count
    from before this one committed or rolled back.

    `.with_for_update()` below takes real row locks on Postgres, which
    additionally closes the race for two requests whose "other active
    admins" reads overlap. It does NOT fully close the race on Postgres
    for two requests each removing a *different* admin with no overlap in
    what they lock (that needs a shared advisory lock or locking the
    whole admin set unconditionally) -- SQLite silently ignores
    `FOR UPDATE` entirely (confirmed: it compiles the clause away rather
    than erroring), so it contributes nothing there and the SQLite
    guarantee above is carrying the fix for this repo's actual dev/test
    environment. Postgres is only this project's assumed prod target, not
    something wired up or exercised anywhere else in this codebase, so
    closing that residual gap is left as a known, flagged limitation
    rather than speculatively built here."""
    rows = db.scalars(
        select(User.id)
        .where(User.role == UserRole.ADMIN, User.is_active.is_(True), User.id != exclude_user_id)
        .with_for_update()
    ).all()
    return len(rows)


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
    threatens_last_admin = removes_admin_status or removes_active_status
    if threatens_last_admin and _is_last_active_admin(db, user):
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

    if threatens_last_admin and changes:
        # Re-verify after flushing our own tentative change instead of
        # trusting the plain read above -- closes the TOCTOU window a
        # concurrent request could otherwise land in. See
        # _other_active_admins_locked's docstring.
        db.flush()
        if _other_active_admins_locked(db, user.id) == 0:
            db.rollback()
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cannot remove the last active admin")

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
    storage: StorageProvider = Depends(get_storage),
):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if user_id == current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot delete your own account")
    # Defense-in-depth, not currently reachable *within a single request*:
    # require_role(ADMIN) means current_user is always an active admin
    # distinct from `user` at this point (self-delete is already handled
    # above), so `user` can never be the *last* active admin as far as
    # this plain read can see. Kept so this route degrades safely if the
    # self-delete check above is ever changed independently. The real
    # concurrency case (two different admins deleted by two simultaneous
    # requests) is closed below instead, after the deletes are flushed --
    # see _other_active_admins_locked's docstring.
    was_active_admin = user.role == UserRole.ADMIN and user.is_active
    if _is_last_active_admin(db, user):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cannot remove the last active admin")

    deleted_meta = {"email": user.email, "role": user.role.value}
    # Captured before the rows are gone so the on-disk PDFs can be cleaned
    # up (below) using the same storage.delete() call the self-service
    # DELETE /resume-versions/{id} route uses -- deleting the DB rows
    # alone would otherwise orphan these files under settings.UPLOAD_DIR.
    orphaned_pdf_paths = [
        v.pdf_storage_path
        for v in db.scalars(select(ResumeVersion).where(ResumeVersion.user_id == user.id)).all()
    ]
    # Same orphan-file concern applies to the user's own uploaded resume
    # (a separate model/table from ResumeVersion, cascade-deleted below via
    # the User.resume ORM relationship) -- capture its storage_path too so
    # it can be cleaned up in the same post-commit loop, mirroring
    # DELETE /resume's self-service equivalent (app/api/resume.py).
    orphaned_resume_path = user.resume.storage_path if user.resume else None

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

    if was_active_admin:
        db.flush()
        if _other_active_admins_locked(db, user_id) == 0:
            db.rollback()
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cannot remove the last active admin")

    db.add(
        AuditLog(
            user_id=current_user.id, action="admin_user_delete", target_type="user", target_id=user_id,
            meta=deleted_meta,
        )
    )
    db.commit()

    # Best-effort, outside the DB transaction -- same ordering as
    # DELETE /resume-versions/{id}: the DB rows are committed first, then
    # the files are removed. storage.delete() is a no-op if a path is
    # already missing.
    for pdf_path in orphaned_pdf_paths:
        storage.delete(pdf_path)
    if orphaned_resume_path:
        storage.delete(orphaned_resume_path)

    return {"data": {"deleted": True}, "error": None}
