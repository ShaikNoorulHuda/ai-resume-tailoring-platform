from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded

from app.api import admin, admin_analytics, admin_providers, auth, job_descriptions, job_states, jobs, profile, resume, resume_versions
from app.config import settings
from app.core.provider_settings import ProviderDisabledError
from app.core.rate_limit import limiter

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
    return JSONResponse(status_code=500, content={"data": None, "error": {"message": "Internal server error"}})


app.include_router(admin.router, prefix="/api/admin", tags=["admin"])
app.include_router(admin_analytics.router, prefix="/api/admin", tags=["admin"])
app.include_router(admin_providers.router, prefix="/api/admin/providers", tags=["admin"])
app.include_router(auth.router, prefix="/api/auth", tags=["auth"])
app.include_router(job_descriptions.router, prefix="/api/job-descriptions", tags=["job-descriptions"])
app.include_router(jobs.router, prefix="/api/jobs", tags=["jobs"])
# job_states MUST be included after jobs — its GET /{job_id} is a catch-all
# that would otherwise swallow jobs.router's literal GET /search.
app.include_router(job_states.router, prefix="/api/jobs", tags=["job-states"])
app.include_router(profile.router, prefix="/api/profile", tags=["profile"])
app.include_router(resume.router, prefix="/api/resume", tags=["resume"])
app.include_router(resume_versions.router, prefix="/api/resume-versions", tags=["resume-versions"])
