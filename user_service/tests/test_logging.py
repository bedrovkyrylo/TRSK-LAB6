import json
import logging
import sys
from decimal import Decimal

import pytest
from flask import Flask, abort
from opentelemetry.sdk.trace import TracerProvider

from app import metrics, request_logging
from app.logging_config import (
    NO_SPAN_ID,
    NO_TRACE_ID,
    JsonFormatter,
    OTelTraceContextFilter,
)


def make_record(message="hello", args=(), exc_info=None, **extra):
    record = logging.LogRecord(
        "app.test", logging.INFO, __file__, 10, message, args, exc_info
    )
    for key, value in extra.items():
        setattr(record, key, value)
    return record


def request_logs(caplog):
    return [record for record in caplog.records if record.name == "app.request"]


@pytest.fixture
def logged_client():
    app = Flask(__name__)
    request_logging.register_request_logging(app)

    @app.route("/ok")
    def ok():
        return "fine"

    @app.route("/items/<int:item_id>")
    def item(item_id):
        return "item"

    @app.route("/bad")
    def bad():
        abort(400)

    @app.route("/boom")
    def boom():
        abort(500)

    @app.route("/healthz/live")
    def live():
        return "alive"

    return app.test_client()


def test_filter_adds_ids_of_the_active_span():
    tracer = TracerProvider().get_tracer("test")
    record = make_record()
    with tracer.start_as_current_span("work") as span:
        assert OTelTraceContextFilter().filter(record) is True
        context = span.get_span_context()
    assert record.trace_id == format(context.trace_id, "032x")
    assert record.span_id == format(context.span_id, "016x")
    assert len(record.trace_id) == 32
    assert len(record.span_id) == 16


def test_filter_uses_zero_ids_without_an_active_span():
    record = make_record()
    assert OTelTraceContextFilter().filter(record) is True
    assert record.trace_id == NO_TRACE_ID
    assert record.span_id == NO_SPAN_ID


def test_formatter_outputs_one_json_object_with_core_fields():
    line = JsonFormatter("svc").format(make_record("hello %s", ("world",)))
    entry = json.loads(line)
    assert "\n" not in line
    assert entry["message"] == "hello world"
    assert entry["level"] == "INFO"
    assert entry["service"] == "svc"
    assert entry["logger"] == "app.test"
    assert entry["trace_id"] == NO_TRACE_ID
    assert entry["span_id"] == NO_SPAN_ID
    assert entry["timestamp"].endswith("+00:00")


def test_formatter_includes_extra_fields_but_not_internal_ones():
    line = JsonFormatter("svc").format(make_record(order_id=7, user_name="ivan"))
    entry = json.loads(line)
    assert entry["order_id"] == 7
    assert entry["user_name"] == "ivan"
    for internal in ("args", "msg", "levelno", "pathname", "exc_info"):
        assert internal not in entry


def test_formatter_keeps_non_ascii_text_readable():
    line = JsonFormatter("svc").format(make_record("запис створено"))
    assert "запис створено" in line


def test_formatter_serializes_unusual_values_as_strings():
    line = JsonFormatter("svc").format(make_record(amount=Decimal("10.50")))
    assert json.loads(line)["amount"] == "10.50"


def test_formatter_includes_exception_details():
    try:
        raise ValueError("boom")
    except ValueError:
        exc_info = sys.exc_info()
    line = JsonFormatter("svc").format(make_record("failed", exc_info=exc_info))
    assert "ValueError: boom" in json.loads(line)["exception"]


@pytest.mark.parametrize(
    "path, status, level",
    [
        ("/ok", 200, logging.INFO),
        ("/bad", 400, logging.WARNING),
        ("/missing", 404, logging.WARNING),
        ("/boom", 500, logging.ERROR),
    ],
)
def test_request_log_level_follows_status_code(
    logged_client, caplog, path, status, level
):
    caplog.set_level(logging.INFO, logger="app.request")
    assert logged_client.get(path).status_code == status
    (record,) = request_logs(caplog)
    assert record.levelno == level
    assert record.http_status == status


def test_request_log_describes_the_request(logged_client, caplog):
    caplog.set_level(logging.INFO, logger="app.request")
    logged_client.get("/items/5")
    (record,) = request_logs(caplog)
    assert record.getMessage() == "request completed"
    assert record.http_method == "GET"
    assert record.http_path == "/items/5"
    assert record.http_route == "/items/<int:item_id>"
    assert record.duration_ms >= 0


def test_unmatched_route_is_logged_without_route(logged_client, caplog):
    caplog.set_level(logging.INFO, logger="app.request")
    logged_client.get("/missing")
    (record,) = request_logs(caplog)
    assert record.http_route is None


def test_health_checks_are_not_logged(logged_client, caplog):
    caplog.set_level(logging.INFO, logger="app.request")
    assert logged_client.get("/healthz/live").status_code == 200
    assert request_logs(caplog) == []


def test_requests_are_reported_to_metrics(logged_client, monkeypatch):
    calls = []
    monkeypatch.setattr(metrics, "record_request", lambda *args: calls.append(args))
    logged_client.get("/items/5")
    logged_client.get("/missing")
    logged_client.get("/healthz/live")
    assert len(calls) == 2
    method, route, status, duration = calls[0]
    assert (method, route, status) == ("GET", "/items/<int:item_id>", 200)
    assert duration >= 0
    assert calls[1][1:3] == (None, 404)
