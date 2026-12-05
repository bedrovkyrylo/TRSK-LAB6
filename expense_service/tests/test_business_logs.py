import logging

from opentelemetry.sdk.trace import TracerProvider

from app import user_client
from app.logging_config import OTelTraceContextFilter


def make_global_category(client, admin):
    response = client.post(
        "/category/global", headers=admin["headers"], json={"name": "Food"}
    )
    assert response.status_code == 201
    return response.json["id"]


def service_events(caplog):
    return [record for record in caplog.records if record.name == "app.services"]


def test_record_lifecycle_is_logged(client, admin, ivan, caplog):
    category_id = make_global_category(client, admin)
    caplog.set_level(logging.INFO, logger="app")
    created = client.post(
        "/record",
        headers=ivan["headers"],
        json={"category_id": category_id, "amount": 100},
    )
    record_id = created.json["id"]
    client.delete(f"/record/{record_id}", headers=ivan["headers"])
    created_log, deleted_log = service_events(caplog)
    assert created_log.getMessage() == "record created"
    assert created_log.record_id == record_id
    assert created_log.user_id == ivan["id"]
    assert created_log.category_id == category_id
    assert created_log.amount == 100.0
    assert created_log.actor_id == ivan["id"]
    assert deleted_log.getMessage() == "record deleted"
    assert deleted_log.record_id == record_id


def test_category_events_are_logged(client, admin, ivan, caplog):
    caplog.set_level(logging.INFO, logger="app")
    shared = make_global_category(client, admin)
    personal = client.post(
        "/category", headers=ivan["headers"], json={"name": "Hobby"}
    ).json["id"]
    client.delete(f"/category/{personal}", headers=ivan["headers"])
    global_log, personal_log, deleted_log = service_events(caplog)
    assert global_log.getMessage() == "global category created"
    assert (global_log.category_id, global_log.actor_id) == (shared, admin["id"])
    assert personal_log.getMessage() == "category created"
    assert (personal_log.owner_id, personal_log.actor_id) == (ivan["id"], ivan["id"])
    assert deleted_log.getMessage() == "category deleted"
    assert deleted_log.category_id == personal


def test_business_logs_carry_the_trace_id_of_the_request(
    client, admin, ivan, caplog
):
    category_id = make_global_category(client, admin)
    caplog.handler.addFilter(OTelTraceContextFilter())
    caplog.set_level(logging.INFO, logger="app")
    tracer = TracerProvider().get_tracer("test")
    with tracer.start_as_current_span("request") as span:
        response = client.post(
            "/record",
            headers=ivan["headers"],
            json={"category_id": category_id, "amount": 10},
        )
    assert response.status_code == 201
    expected = format(span.get_span_context().trace_id, "032x")
    (created,) = [r for r in caplog.records if r.getMessage() == "record created"]
    assert created.trace_id == expected


def test_user_service_failure_is_logged_as_warning(client, ivan, caplog, monkeypatch):
    monkeypatch.setattr(user_client, "_stub", None)
    monkeypatch.setenv("USER_SERVICE_GRPC_ADDR", "127.0.0.1:1")
    caplog.set_level(logging.INFO, logger="app")
    assert client.get("/category", headers=ivan["headers"]).status_code == 503
    (record,) = [r for r in caplog.records if r.name == "app.user_client"]
    assert record.levelno == logging.WARNING
    assert record.grpc_method == "ValidateToken"
    assert record.grpc_code in {"UNAVAILABLE", "DEADLINE_EXCEEDED"}
