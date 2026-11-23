import json
import logging

from papercrush.logging_setup import JsonFormatter, request_id_var


def test_json_formatter_includes_extra_fields_and_request_id() -> None:
    record = logging.LogRecord(
        "papercrush.test", logging.INFO, __file__, 1, "search.completed", None, None
    )
    record.result_count = 3
    token = request_id_var.set("req-123")
    try:
        payload = json.loads(JsonFormatter().format(record))
    finally:
        request_id_var.reset(token)
    assert payload["event"] == "search.completed"
    assert payload["result_count"] == 3
    assert payload["request_id"] == "req-123"
    assert payload["level"] == "INFO"
