import uuid
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.core.deps import get_current_user, require_csrf_header
from app.core.profile_utils import compute_completeness
from app.core.rate_limit import limiter
from app.core.security import (
    create_access_token,
    create_refresh_token,
    hash_password,
    verify_password,
    verify_refresh_token,
)
from app.core.timeutil import utcnow
from app.database import get_db
from app.models.audit import AuditLog
from app.models.token import PasswordResetToken, RefreshToken
from app.models.user import User, UserRole
from app.schemas.auth import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    RegisterRequest,
    ResetPasswordRequest,
)

router = APIRouter()

ACCESS_COOKIE = "access_token"
REFRESH_COOKIE = "refresh_token"


def _set_auth_cookies(response: Response, access_token: str, refresh_token: str) -> None:
    secure = settings.ENV != "development"
    response.set_cookie(
        ACCESS_COOKIE, access_token, httponly=True, secure=secure, samesite="lax",
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60, path="/",
    )
    response.set_cookie(
        REFRESH_COOKIE, refresh_token, httponly=True, secure=secure, samesite="lax",
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400, path="/api/auth",
    )


def _clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(ACCESS_COOKIE, path="/")
    response.delete_cookie(REFRESH_COOKIE, path="/api/auth")


def _user_out(user: User) -> dict:
    return {"id": user.id, "email": user.email, "full_name": user.full_name, "role": user.role.value}


@router.post("/register", status_code=status.HTTP_201_CREATED)
@limiter.limit("5/minute")
def register(request: Request, payload: RegisterRequest, response: Response, db: Session = Depends(get_db)):
    existing = db.scalar(select(User).where(User.email == payload.email))
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")

    user = User(
        id=str(uuid.uuid4()),
        email=payload.email,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name,
        role=UserRole.USER,
    )
    db.add(user)
    db.flush()

    raw_refresh, refresh_hash, expires_at = create_refresh_token()
    db.add(RefreshToken(user_id=user.id, token_hash=refresh_hash, expires_at=expires_at))
    db.add(AuditLog(user_id=user.id, action="register", target_type="user", target_id=user.id))
    db.commit()

    access_token = create_access_token(user.id)
    _set_auth_cookies(response, access_token, raw_refresh)
    return {"data": _user_out(user), "error": None}


@router.post("/login")
@limiter.limit("5/minute")
def login(request: Request, payload: LoginRequest, response: Response, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == payload.email))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account disabled")

    raw_refresh, refresh_hash, expires_at = create_refresh_token()
    db.add(RefreshToken(user_id=user.id, token_hash=refresh_hash, expires_at=expires_at))
    user.last_login_at = utcnow()
    db.add(AuditLog(user_id=user.id, action="login", target_type="user", target_id=user.id))
    db.commit()

    access_token = create_access_token(user.id)
    _set_auth_cookies(response, access_token, raw_refresh)
    return {"data": _user_out(user), "error": None}


@router.post("/refresh", dependencies=[Depends(require_csrf_header)])
def refresh(request: Request, response: Response, db: Session = Depends(get_db)):
    raw = request.cookies.get(REFRESH_COOKIE)
    if not raw:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="No refresh token")

    now = utcnow()
    candidates = db.scalars(
        select(RefreshToken).where(RefreshToken.revoked_at.is_(None), RefreshToken.expires_at > now)
    ).all()
    matched = next((t for t in candidates if verify_refresh_token(raw, t.token_hash)), None)
    if matched is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired refresh token")

    matched.revoked_at = now
    new_raw, new_hash, new_expires = create_refresh_token()
    db.add(RefreshToken(user_id=matched.user_id, token_hash=new_hash, expires_at=new_expires))
    db.commit()

    access_token = create_access_token(matched.user_id)
    _set_auth_cookies(response, access_token, new_raw)
    return {"data": {"refreshed": True}, "error": None}


@router.post("/logout", dependencies=[Depends(require_csrf_header)])
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    raw = request.cookies.get(REFRESH_COOKIE)
    if raw:
        candidates = db.scalars(select(RefreshToken).where(RefreshToken.revoked_at.is_(None))).all()
        matched = next((t for t in candidates if verify_refresh_token(raw, t.token_hash)), None)
        if matched:
            matched.revoked_at = utcnow()
            db.commit()
    _clear_auth_cookies(response)
    return {"data": {"logged_out": True}, "error": None}


@router.post("/forgot-password")
@limiter.limit("5/minute")
def forgot_password(request: Request, payload: ForgotPasswordRequest, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == payload.email))
    if user is None:
        # Same response shape whether or not the email exists, so this
        # endpoint can't be used to enumerate registered accounts.
        return {"data": {"message": "If that email exists, a reset link was generated."}, "error": None}

    raw = str(uuid.uuid4())
    token_hash = hash_password(raw)
    expires_at = utcnow() + timedelta(hours=1)
    db.add(PasswordResetToken(user_id=user.id, token_hash=token_hash, expires_at=expires_at))
    db.commit()

    # Dev-mode stand-in: no email provider is wired yet (see design spec
    # section 4). Returning the raw token directly keeps the reset flow
    # testable end-to-end; swapping in real email delivery later only
    # changes this one branch, not the token/endpoint contract. This must
    # never leak outside development: doing so would let anyone reset any
    # account's password by knowing their email, and would also make the
    # response body an account-enumeration oracle (an extra key present
    # only for known emails).
    data = {"message": "If that email exists, a reset link was generated."}
    if settings.ENV == "development":
        data["dev_reset_token"] = raw
    return {"data": data, "error": None}


@router.post("/reset-password")
@limiter.limit("5/minute")
def reset_password(request: Request, payload: ResetPasswordRequest, db: Session = Depends(get_db)):
    now = utcnow()
    candidates = db.scalars(
        select(PasswordResetToken).where(PasswordResetToken.used_at.is_(None), PasswordResetToken.expires_at > now)
    ).all()
    matched = next((t for t in candidates if verify_password(payload.token, t.token_hash)), None)
    if matched is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired reset token")

    user = db.get(User, matched.user_id)
    user.password_hash = hash_password(payload.new_password)
    matched.used_at = now
    db.commit()
    return {"data": {"reset": True}, "error": None}


@router.get("/me")
def me(current_user: User = Depends(get_current_user)):
    data = _user_out(current_user)
    data["profile_completeness"] = compute_completeness(current_user.profile)
    return {"data": data, "error": None}


@router.post("/change-password", dependencies=[Depends(require_csrf_header)])
@limiter.limit("5/minute")
def change_password(
    request: Request,
    payload: ChangePasswordRequest,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Current password is incorrect")

    current_user.password_hash = hash_password(payload.new_password)

    active_tokens = db.scalars(
        select(RefreshToken).where(RefreshToken.user_id == current_user.id, RefreshToken.revoked_at.is_(None))
    ).all()
    now = utcnow()
    for token in active_tokens:
        token.revoked_at = now

    db.add(
        AuditLog(user_id=current_user.id, action="password_change", target_type="user", target_id=current_user.id)
    )
    db.commit()

    _clear_auth_cookies(response)
    return {"data": {"changed": True}, "error": None}


@router.post("/deactivate", dependencies=[Depends(require_csrf_header)])
def deactivate_account(
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    current_user.is_active = False
    active_tokens = db.scalars(
        select(RefreshToken).where(RefreshToken.user_id == current_user.id, RefreshToken.revoked_at.is_(None))
    ).all()
    now = utcnow()
    for token in active_tokens:
        token.revoked_at = now
    db.add(
        AuditLog(
            user_id=current_user.id, action="account_deactivated", target_type="user", target_id=current_user.id
        )
    )
    db.commit()

    _clear_auth_cookies(response)
    return {"data": {"deactivated": True}, "error": None}
