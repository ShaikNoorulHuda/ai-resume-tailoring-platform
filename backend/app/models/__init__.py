# Importing every model module here — rather than leaving this file empty
# and relying on whichever submodule happens to be imported first — is what
# makes SQLAlchemy's forward-ref relationships (e.g. UserProfile's
# `Mapped["User"]`, User's `Mapped["UserProfile"]`) resolve correctly
# regardless of import order. Python always runs a package's __init__.py
# before any of its submodules, so `import app.models.profile` alone is
# enough to also register `User` (and vice versa) before ORM mapper
# configuration ever runs.
from app.models.audit import AuditLog
from app.models.bulk_operation import BulkOperation
from app.models.import_batch import ImportBatch
from app.models.job import Job
from app.models.job_description import JobDescription
from app.models.job_state import JobState
from app.models.profile import UserProfile
from app.models.provider_settings import ProviderSettings
from app.models.resume import Resume
from app.models.resume_version import ResumeVersion
from app.models.token import PasswordResetToken, RefreshToken
from app.models.usage_event import UsageEvent
from app.models.user import User, UserRole

__all__ = [
    "AuditLog",
    "BulkOperation",
    "ImportBatch",
    "Job",
    "JobDescription",
    "JobState",
    "PasswordResetToken",
    "ProviderSettings",
    "RefreshToken",
    "Resume",
    "ResumeVersion",
    "UsageEvent",
    "User",
    "UserProfile",
    "UserRole",
]
