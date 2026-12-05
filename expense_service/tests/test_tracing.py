import time

from opentelemetry import trace
from opentelemetry.trace import SpanKind


def make_global_category(client, admin):
    response = client.post(
        "/category/global", headers=admin["headers"], json={"name": "Food"}
    )
    assert response.status_code == 201
    return response.json["id"]


def trace_id_of(span):
    return format(span.get_span_context().trace_id, "032x")


def traceparent_trace_id(metadata):
    return metadata["traceparent"].split("-")[1]


def client_spans(span_exporter, trace_id, timeout=3.0):
    deadline = time.monotonic() + timeout
    while True:
        found = [
            span
            for span in span_exporter.get_finished_spans()
            if span.context.trace_id == trace_id and span.kind == SpanKind.CLIENT
        ]
        if found or time.monotonic() > deadline:
            return found
        time.sleep(0.05)


def test_validate_token_call_carries_the_trace_context(
    client, auth_server, span_exporter, ivan
):
    tracer = trace.get_tracer("test")
    with tracer.start_as_current_span("request") as root:
        assert client.get("/category", headers=ivan["headers"]).status_code == 200
    root_context = root.get_span_context()

    (metadata,) = auth_server.calls_to("ValidateToken")
    assert traceparent_trace_id(metadata) == trace_id_of(root)
    assert metadata["authorization"] == f"Bearer {ivan['token']}"

    (span,) = client_spans(span_exporter, root_context.trace_id)
    assert span.name.endswith("ValidateToken")
    assert span.parent.span_id == root_context.span_id


def test_user_lookup_call_carries_the_trace_context(
    client, auth_server, span_exporter, admin, ivan
):
    category_id = make_global_category(client, admin)
    auth_server.calls.clear()
    tracer = trace.get_tracer("test")
    with tracer.start_as_current_span("request") as root:
        response = client.post(
            "/record",
            headers=admin["headers"],
            json={"user_id": ivan["id"], "category_id": category_id, "amount": 10},
        )
    assert response.status_code == 201
    (metadata,) = auth_server.calls_to("GetUser")
    assert traceparent_trace_id(metadata) == trace_id_of(root)
    assert metadata["authorization"] == f"Bearer {admin['token']}"


def test_each_jsonrpc_method_gets_its_own_span(client, span_exporter, admin, ivan):
    category_id = make_global_category(client, admin)
    payload = [
        {
            "jsonrpc": "2.0",
            "method": "create_record",
            "params": {"category_id": category_id, "amount": 10},
            "id": 1,
        },
        {"jsonrpc": "2.0", "method": "get_record", "params": {"record_id": 999}, "id": 2},
        {"jsonrpc": "2.0", "method": "nope", "id": 3},
    ]
    tracer = trace.get_tracer("test")
    with tracer.start_as_current_span("rpc-request") as root:
        response = client.post("/rpc", headers=ivan["headers"], json=payload)
    assert response.status_code == 200
    trace_id = root.get_span_context().trace_id
    spans = {
        span.name: span
        for span in span_exporter.get_finished_spans()
        if span.context.trace_id == trace_id and span.name.startswith("jsonrpc ")
    }
    assert set(spans) == {
        "jsonrpc create_record",
        "jsonrpc get_record",
        "jsonrpc unknown",
    }
    created = spans["jsonrpc create_record"].attributes
    assert created["rpc.system"] == "jsonrpc"
    assert created["rpc.method"] == "create_record"
    assert "rpc.jsonrpc.error_code" not in created
    assert spans["jsonrpc get_record"].attributes["rpc.jsonrpc.error_code"] == -32004
    unknown = spans["jsonrpc unknown"].attributes
    assert unknown["rpc.jsonrpc.error_code"] == -32601
    assert unknown["rpc.method"] == "nope"


def test_request_span_is_annotated_with_the_caller(client, span_exporter, ivan):
    tracer = trace.get_tracer("test")
    with tracer.start_as_current_span("request") as root:
        assert client.get("/category", headers=ivan["headers"]).status_code == 200
    (finished,) = [
        span
        for span in span_exporter.get_finished_spans()
        if span.context.span_id == root.get_span_context().span_id
    ]
    assert finished.attributes["enduser.id"] == str(ivan["id"])
    assert finished.attributes["enduser.role"] == "user"
