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


def test_non_serializable_extra_field_degrades_instead_of_dropping_the_line():
    # Before the default=str fix, this raised TypeError out of format()
    # itself -- StreamHandler.emit() would catch it and print an internal
    # Python traceback to stderr instead of a JSON line, silently losing
    # the log line from the structured stream with no trace of it there.
    class Unserializable:
        def __str__(self):
            return "unserializable-repr"

    formatter = JsonFormatter()
    record = _make_record("failed with weird payload")
    record.weird = Unserializable()
    RequestIdFilter().filter(record)

    payload = json.loads(formatter.format(record))  # must not raise
    assert payload["weird"] == "unserializable-repr"


def test_extra_field_cannot_overwrite_a_reserved_payload_key():
    formatter = JsonFormatter()
    record = _make_record("spoofed?")
    record.level = "DEBUG-SPOOFED"
    record.logger = "spoofed-logger"
    RequestIdFilter().filter(record)

    payload = json.loads(formatter.format(record))
    assert payload["level"] == "INFO"  # the record's real level, not the spoofed extra
    assert payload["logger"] == "app.test"  # the record's real logger name
