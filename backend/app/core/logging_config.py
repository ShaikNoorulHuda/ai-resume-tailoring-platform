from contextvars import ContextVar
from datetime import datetime, timezone
import json
import logging
import logging.config
import sys

# Set by app.main's request_context middleware for the duration of one
# request; read back by RequestIdFilter so every log line emitted while
# handling that request (from any module, at any call depth) carries the
# same request id without threading it through every function signature.
request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)


class RequestIdFilter(logging.Filter):
    """Stamps record.request_id from the current request's contextvar (None
    outside a request, e.g. at startup or in a background task)."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get()
        return True


_STANDARD_RECORD_ATTRS = frozenset(logging.LogRecord("", 0, "", 0, "", (), None).__dict__) | {
    "message", "asctime", "request_id",
}


class JsonFormatter(logging.Formatter):
    """One JSON object per line. `exception` is present only when the
    record actually carries exc_info -- most log lines have none, and an
    always-present `"exception": null` would be noise. Any `extra={...}`
    fields a caller passed to logger.info/.warning/etc (e.g. the access-log
    middleware's http_method/http_path/http_status/duration_ms) are merged
    in directly, not nested under a sub-key -- they land on the LogRecord
    as plain attributes indistinguishable from stdlib ones except by name,
    so _STANDARD_RECORD_ATTRS is the exclusion list that separates them."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", None),
        }
        for key, value in record.__dict__.items():
            if key not in _STANDARD_RECORD_ATTRS:
                payload[key] = value
        if record.exc_info:
            exc_type, exc_value, _ = record.exc_info
            payload["exception"] = {
                "type": exc_type.__name__ if exc_type else None,
                "message": str(exc_value) if exc_value else None,
                "traceback": self.formatException(record.exc_info),
            }
        return json.dumps(payload)


def configure_logging() -> None:
    """Wires a single stdout JSON handler onto the root logger. Called once
    at app.main import time -- every `logging.getLogger(__name__)` call
    anywhere in the app inherits this automatically, no per-module setup."""
    logging.config.dictConfig(
        {
            "version": 1,
            "disable_existing_loggers": False,
            "filters": {"request_id": {"()": RequestIdFilter}},
            "formatters": {"json": {"()": JsonFormatter}},
            "handlers": {
                "stdout": {
                    "class": "logging.StreamHandler",
                    "stream": sys.stdout,
                    "formatter": "json",
                    "filters": ["request_id"],
                },
            },
            "root": {"level": "INFO", "handlers": ["stdout"]},
        }
    )
