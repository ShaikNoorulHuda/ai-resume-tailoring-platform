import json
import logging

from app.core.logging_config import JsonFormatter, RequestIdFilter, request_id_var


def _make_record(msg="hello", exc_info=None, level=logging.INFO):
    record = logging.LogRecord(
        name="app.test", level=level, pathname=__file__, lineno=1, msg=msg, args=(), exc_info=exc_info,
    )
    return record


def test_formatter_produces_parseable_json_with_expected_fields():
    formatter = JsonFormatter()
    record = _make_record("hello world")
    RequestIdFilter().filter(record)  # stamps record.request_id, same as it would via a real handler chain
    payload = json.loads(formatter.format(record))

    assert payload["message"] == "hello world"
    assert payload["level"] == "INFO"
    assert payload["logger"] == "app.test"
    assert "timestamp" in payload
    assert payload["request_id"] is None
    assert "exception" not in payload


def test_formatter_includes_exception_details_when_exc_info_set():
    formatter = JsonFormatter()
    try:
        raise ValueError("boom")
    except ValueError:
        import sys

        record = _make_record("failed", exc_info=sys.exc_info())
    RequestIdFilter().filter(record)
    payload = json.loads(formatter.format(record))

    assert payload["exception"]["type"] == "ValueError"
    assert payload["exception"]["message"] == "boom"
    assert "Traceback" in payload["exception"]["traceback"] or "ValueError: boom" in payload["exception"]["traceback"]


def test_request_id_filter_stamps_current_contextvar_value():
    token = request_id_var.set("req-123")
    try:
        record = _make_record()
        RequestIdFilter().filter(record)
        assert record.request_id == "req-123"

        formatter = JsonFormatter()
        payload = json.loads(formatter.format(record))
        assert payload["request_id"] == "req-123"
    finally:
        request_id_var.reset(token)


def test_request_id_filter_stamps_none_when_unset():
    record = _make_record()
    RequestIdFilter().filter(record)
    assert record.request_id is None
