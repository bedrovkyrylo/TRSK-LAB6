import time

from opentelemetry import trace
from opentelemetry.propagate import inject
from opentelemetry.trace import SpanKind

from app.grpc_gen import auth_pb2


def server_spans(span_exporter, trace_id, timeout=3.0):
    deadline = time.monotonic() + timeout
    while True:
        found = [
            span
            for span in span_exporter.get_finished_spans()
            if span.context.trace_id == trace_id and span.kind == SpanKind.SERVER
        ]
        if found or time.monotonic() > deadline:
            return found
        time.sleep(0.05)


def test_server_continues_the_trace_context_from_metadata(
    grpc_stub, span_exporter, ivan
):
    tracer = trace.get_tracer("test")
    with tracer.start_as_current_span("caller") as root:
        carrier = {}
        inject(carrier)
        grpc_stub.ValidateToken(
            auth_pb2.ValidateTokenRequest(token=ivan["token"]),
            metadata=list(carrier.items()),
        )
    root_context = root.get_span_context()

    (server_span,) = server_spans(span_exporter, root_context.trace_id)
    assert server_span.name.endswith("ValidateToken")
    assert server_span.parent.span_id == root_context.span_id


def test_calls_without_trace_context_start_a_new_trace(
    grpc_stub, span_exporter, ivan
):
    before = len(span_exporter.get_finished_spans())
    grpc_stub.ValidateToken(auth_pb2.ValidateTokenRequest(token=ivan["token"]))
    deadline = time.monotonic() + 3.0
    while len(span_exporter.get_finished_spans()) == before:
        assert time.monotonic() < deadline
        time.sleep(0.05)
    span = span_exporter.get_finished_spans()[before]
    assert span.kind == SpanKind.SERVER
    assert span.parent is None
