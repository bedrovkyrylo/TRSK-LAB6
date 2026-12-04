import collections
import contextvars

import grpc
from opentelemetry import trace
from opentelemetry.propagate import inject
from opentelemetry.trace import SpanKind, Status, StatusCode

current_token = contextvars.ContextVar("current_token", default=None)
tracer = trace.get_tracer(__name__)


class _ClientCallDetails(
    collections.namedtuple(
        "_ClientCallDetails",
        (
            "method",
            "timeout",
            "metadata",
            "credentials",
            "wait_for_ready",
            "compression",
        ),
    ),
    grpc.ClientCallDetails,
):
    pass


def _with_metadata(details, extra):
    return _ClientCallDetails(
        details.method,
        details.timeout,
        list(details.metadata or []) + list(extra),
        details.credentials,
        details.wait_for_ready,
        details.compression,
    )


class AuthMetadataClientInterceptor(grpc.UnaryUnaryClientInterceptor):
    def intercept_unary_unary(self, continuation, client_call_details, request):
        token = current_token.get()
        extra = [("authorization", f"Bearer {token}")] if token else []
        return continuation(_with_metadata(client_call_details, extra), request)


class TracingClientInterceptor(grpc.UnaryUnaryClientInterceptor):
    def intercept_unary_unary(self, continuation, client_call_details, request):
        full_name = client_call_details.method.lstrip("/")
        service, _, method = full_name.rpartition("/")
        with tracer.start_as_current_span(
            full_name,
            kind=SpanKind.CLIENT,
            attributes={
                "rpc.system": "grpc",
                "rpc.service": service,
                "rpc.method": method,
            },
        ) as span:
            carrier = {}
            inject(carrier)
            outcome = continuation(
                _with_metadata(client_call_details, carrier.items()), request
            )
            code = outcome.code()
            span.set_attribute("rpc.grpc.status_code", code.value[0])
            if code != grpc.StatusCode.OK:
                span.set_status(Status(StatusCode.ERROR))
            return outcome
