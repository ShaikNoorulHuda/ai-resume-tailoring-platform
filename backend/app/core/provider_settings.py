from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.models.provider_settings import ProviderSettings

# The provider set is closed: every implementation that JOB_PROVIDER /
# AI_PROVIDER can select gets its own row, so an admin can disable whichever
# one is live and usage stats stay attributed to the provider that actually
# served them. Validating against this allowlist means a typo'd provider_id
# fails loudly here rather than silently creating an orphan row no admin UI
# would ever show or let anyone clean up. Order is the admin page's order.
KNOWN_PROVIDERS = {
    "adzuna": "job",
    "demo-jobs": "job",
    "anthropic": "llm",
    "ollama": "llm",
    "demo-ai": "llm",
}


def active_llm_provider_id() -> str:
    """The provider_settings id of the LLM provider AI_PROVIDER selects.
    Unknown values fall back to "anthropic", matching get_llm_provider."""
    return {"ollama": "ollama", "demo": "demo-ai"}.get(settings.AI_PROVIDER, "anthropic")


def active_job_provider_id() -> str:
    """The provider_settings id of the job provider JOB_PROVIDER selects.
    Unknown values fall back to "adzuna", matching get_job_provider."""
    return "demo-jobs" if settings.JOB_PROVIDER == "demo" else "adzuna"


class ProviderDisabledError(Exception):
    """Raised by require_enabled() when an admin has disabled a provider.
    A single shared class (not one per provider module) so main.py can
    register one @app.exception_handler for it — this must be caught at
    the FastAPI exception-handler layer, not inside a route's own `try`
    block: get_job_provider/get_llm_provider are resolved as `Depends(...)`
    parameters, which FastAPI evaluates before the route function body
    runs, so a route's own try/except around its handler logic can never
    see an exception raised during dependency resolution."""


def get_or_create(db: Session, provider_id: str, kind: str) -> ProviderSettings:
    """Reads provider_settings[provider_id], creating it in-session with
    enabled=True, config=None if missing. Does NOT commit -- same
    add-without-committing convention as record_event/_upsert_one; the
    caller commits (or the row is discarded on rollback).

    provider_settings is a shared/global row set (like jobs' (source,
    external_id) pairs in job_upsert.py), so a concurrent request can
    insert the same id between our SELECT and this INSERT. Unlike
    job_upsert.py's _upsert_one, this does NOT use db.begin_nested() (a
    SAVEPOINT) to isolate the race-losing insert attempt -- this repo's
    SQLite engine setup (app/database.py, tests/conftest.py) has no event
    listeners disabling pysqlite's own implicit transaction handling, and
    under that default configuration a released SAVEPOINT here was
    observed to behave like a real commit that survives a later
    session.rollback() (reproduced while writing this module's tests).
    Falling back to a plain flush() + catch IntegrityError + explicit
    rollback avoids relying on SAVEPOINT semantics this setup doesn't
    reliably honor, at the cost of aborting (not isolating) the caller's
    whole in-flight transaction on the rare race-loss path -- acceptable
    here since the only thing that could be pending alongside this call is
    another provider_settings self-heal, never real business state."""
    if KNOWN_PROVIDERS.get(provider_id) != kind:
        raise ValueError(f"Unknown provider {provider_id!r} for kind {kind!r}")

    row = db.get(ProviderSettings, provider_id)
    if row is not None:
        return row

    row = ProviderSettings(id=provider_id, kind=kind, enabled=True, config=None)
    db.add(row)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        existing = db.get(ProviderSettings, provider_id)
        if existing is None:
            raise  # some other integrity error -- don't swallow it
        return existing
    return row


def get_or_create_committing_if_new(db: Session, provider_id: str, kind: str) -> ProviderSettings:
    """Same as get_or_create, but commits immediately -- and only -- when
    this call actually created the row. Used by the per-request
    get_job_provider/get_llm_provider dependencies: those already pay one
    unavoidable DB read per request for the enabled-check itself, but must
    not also pay a commit's fsync/round-trip cost on every hot-path
    request just because the (overwhelmingly common) case is "row already
    exists" -- only the rare self-heal-on-first-use path needs a commit,
    so this checks existence first and skips get_or_create's own (harmless
    but redundant on the hit path) lookup entirely when it can."""
    existing = db.get(ProviderSettings, provider_id)
    if existing is not None:
        return existing
    row = get_or_create(db, provider_id, kind)
    db.commit()
    return row


def require_enabled(db: Session, provider_id: str, kind: str, message: str) -> ProviderSettings:
    """Shared enabled-check for get_job_provider/get_llm_provider: reads
    (self-healing if needed) the row and raises ProviderDisabledError with
    `message` if an admin has disabled it. Factored out so both provider
    modules share one exception class and one check instead of
    hand-duplicating it (the two modules' constructors still differ, so
    only this shared prefix is extracted, not the whole dependency)."""
    row = get_or_create_committing_if_new(db, provider_id, kind)
    if not row.enabled:
        raise ProviderDisabledError(message)
    return row
