import logging
import time
import uuid

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api import admin, admin_analytics, admin_providers, auth, job_descriptions, job_imports, job_states, jobs, profile, resume, resume_versions, search_history, skill_gaps
from app.config import settings
from app.core.logging_config import configure_logging, request_id_var
from app.core.provider_settings import ProviderDisabledError
from app.core.rate_limit import limiter
from app.database import get_db

configure_logging()
logger = logging.getLogger(__name__)

app = FastAPI(title="AI Career Intelligence Platform API")
app.state.limiter = limiter

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.FRONTEND_ORIGIN],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
    response.headers["Content-Security-Policy"] = "default-src 'none'"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
    return response


@app.middleware("http")
async def request_context(request: Request, call_next):
    # Registered AFTER security_headers above -- Starlette's
    # add_middleware() inserts each new middleware at index 0, so the
    # LAST-registered middleware ends up OUTERMOST (first to run on the
    # way in, last to touch the response on the way out), not the first-
    # registered one. Registering this one last, deliberately, is what
    # makes request_id_var set (and reset, in `finally` below) around
    # security_headers too, not just around routing -- so request_id_var
    # is visible to literally everything downstream, including a future
    # logger.*() call added inside security_headers itself, not only
    # route handlers (which a request_context registered *first* would
    # still correctly wrap either way, since it wraps routing regardless
    # of where security_headers sits relative to it).
    incoming_id = request.headers.get("X-Request-ID")
    request_id = incoming_id or str(uuid.uuid4())
    token = request_id_var.set(request_id)
    start = time.monotonic()
    try:
        try:
            response = await call_next(request)
        except Exception as exc:
            # Starlette's @app.middleware("http") (BaseHTTPMiddleware) runs
            # call_next() in a way that re-raises an exception here even
            # after app.exception_handler(Exception) already built and sent
            # a response for it deeper in the stack (a known BaseHTTPMiddleware
            # limitation -- confirmed empirically: every exception type WITH
            # its own registered handler that gets raised from inside a
            # route body already passes through call_next() cleanly; only a
            # truly unanticipated exception raised during dependency
            # resolution hits this). Building the same response directly
            # here, rather than letting it escape uncaught, is what actually
            # makes unhandled_exception_handler's response (and its log
            # line) reach the client instead of crashing the ASGI call.
            response = await unhandled_exception_handler(request, exc)
        duration_ms = int((time.monotonic() - start) * 1000)
        # Logged while request_id_var is still set (reset happens in
        # `finally` below) so this line itself carries the request id, not
        # just the ones logged from inside the route handler.
        logger.info(
            "request",
            extra={
                "http_method": request.method,
                "http_path": request.url.path,
                "http_status": response.status_code,
                "duration_ms": duration_ms,
            },
        )
        response.headers["X-Request-ID"] = request_id
        return response
    finally:
        request_id_var.reset(token)


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    return JSONResponse(status_code=exc.status_code, content={"data": None, "error": {"message": exc.detail}})


@app.exception_handler(RateLimitExceeded)
async def rate_limit_exceeded_handler(request: Request, exc: RateLimitExceeded):
    # slowapi's own stock handler (`_rate_limit_exceeded_handler`) returns
    # `{"error": "Rate limit exceeded: ..."}` with no "data" key and a bare
    # string "error" — inconsistent with every other handler in this file.
    # A custom handler is needed to keep the 429 response in the same
    # {"data", "error"} envelope as everything else.
    return JSONResponse(
        status_code=429,
        content={"data": None, "error": {"message": f"Rate limit exceeded: {exc.detail}"}},
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    # exc.errors() can embed raw exception objects (e.g. ctx.error for a
    # field_validator that raises ValueError) which plain JSONResponse
    # (json.dumps) can't serialize — jsonable_encoder converts those to
    # JSON-safe values the same way FastAPI's own default handler does.
    return JSONResponse(
        status_code=422,
        content={"data": None, "error": {"message": "Validation failed", "fields": jsonable_encoder(exc.errors())}},
    )


@app.exception_handler(ProviderDisabledError)
async def provider_disabled_handler(request: Request, exc: ProviderDisabledError):
    # get_job_provider/get_llm_provider raise this from inside a
    # `Depends(...)` — FastAPI resolves dependencies before a route's own
    # function body (and its try/except) ever runs, so a route-level catch
    # can never see it. This handler is the only place it's caught.
    return JSONResponse(status_code=503, content={"data": None, "error": {"message": str(exc)}})


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.error("Unhandled exception", exc_info=exc)
    return JSONResponse(status_code=500, content={"data": None, "error": {"message": "Internal server error"}})


@app.get("/health")
def health() -> dict:
    """Liveness only -- the process is up and serving requests. No auth, no
    DB touch, so it can never itself become a false-negative under DB load
    (that's what /health/ready is for). Deliberately outside the /api
    prefix, matching the load-balancer/orchestrator convention of an
    unauthenticated top-level health path."""
    return {"status": "ok"}


@app.get("/api/demo-status")
def demo_status() -> dict:
    """Which provider mode is actually active per category -- "demo"
    (offline, no API key), "ollama" (a local Ollama server, AI only), or
    "real" (Anthropic/Adzuna). Never exposes actual credentials or even
    whether a key is configured, only which CODE PATH is selected; the
    frontend uses this to render the DEMO MODE indicator. No auth -- same
    reasoning as /health: this is not sensitive, and the indicator needs
    to render before a user is necessarily logged in."""
    return {
        "demo_mode": settings.DEMO_MODE,
        "ai_provider": settings.AI_PROVIDER if settings.AI_PROVIDER in ("demo", "ollama") else "real",
        "job_provider": "demo" if settings.JOB_PROVIDER == "demo" else "real",
    }


@app.get("/health/ready")
def health_ready(db: Session = Depends(get_db)) -> JSONResponse:
    """Readiness -- can this instance actually serve traffic right now.
    Only checks the database (the one dependency every request needs);
    AI/job-provider reachability is deliberately NOT checked here since
    those are allowed to be down or admin-disabled without taking the
    whole app out of rotation (see provider_settings.require_enabled's
    per-request 503, and app/config.py's startup warning for the
    forgotten-credential case)."""
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:
        logger.error("Readiness check failed: database unreachable", exc_info=exc)
        return JSONResponse(status_code=503, content={"status": "unavailable", "database": "unreachable"})
    return JSONResponse(status_code=200, content={"status": "ok", "database": "reachable"})


app.include_router(admin.router, prefix="/api/admin", tags=["admin"])
app.include_router(admin_analytics.router, prefix="/api/admin", tags=["admin"])
app.include_router(admin_providers.router, prefix="/api/admin/providers", tags=["admin"])
app.include_router(auth.router, prefix="/api/auth", tags=["auth"])
app.include_router(job_descriptions.router, prefix="/api/job-descriptions", tags=["job-descriptions"])
app.include_router(jobs.router, prefix="/api/jobs", tags=["jobs"])
# job_imports MUST be included after jobs but before job_states — job_states'
# GET /{job_id} is a catch-all that would otherwise swallow /import(s).
app.include_router(job_imports.router, prefix="/api/jobs", tags=["job-imports"])
# job_states MUST be included after jobs — its GET /{job_id} is a catch-all
# that would otherwise swallow jobs.router's literal GET /search.
app.include_router(job_states.router, prefix="/api/jobs", tags=["job-states"])
app.include_router(profile.router, prefix="/api/profile", tags=["profile"])
app.include_router(resume.router, prefix="/api/resume", tags=["resume"])
app.include_router(resume_versions.router, prefix="/api/resume-versions", tags=["resume-versions"])
app.include_router(search_history.router, prefix="/api/search-history", tags=["search-history"])
app.include_router(skill_gaps.router, prefix="/api/skill-gaps", tags=["skill-gaps"])
