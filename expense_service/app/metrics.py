from opentelemetry import metrics as otel_metrics

meter = otel_metrics.get_meter("expense_service")

http_requests = meter.create_counter(
    "app.http.requests", description="Completed HTTP requests"
)
http_duration = meter.create_histogram(
    "app.http.request.duration", unit="s", description="HTTP request duration"
)
records_created = meter.create_counter(
    "expense.records.created", description="Created records by actor role"
)
records_deleted = meter.create_counter(
    "expense.records.deleted", description="Deleted records by actor role"
)
record_amount = meter.create_histogram(
    "expense.record.amount", description="Amounts of created records"
)
categories_created = meter.create_counter(
    "expense.categories.created", description="Created categories by scope"
)
jsonrpc_requests = meter.create_counter(
    "expense.jsonrpc.requests", description="JSON-RPC calls by method and outcome"
)
user_service_duration = meter.create_histogram(
    "expense.user_service.call.duration",
    unit="s",
    description="Duration of gRPC calls to user service",
)


def record_request(method, route, status, duration_seconds):
    attributes = {
        "method": method,
        "route": route or "unmatched",
        "status_code": str(status),
    }
    http_requests.add(1, attributes)
    if duration_seconds is not None:
        http_duration.record(duration_seconds, attributes)


def record_record_created(role, amount):
    records_created.add(1, {"role": role})
    record_amount.record(float(amount))


def record_record_deleted(role):
    records_deleted.add(1, {"role": role})


def record_category_created(scope):
    categories_created.add(1, {"scope": scope})


def record_jsonrpc(method, outcome):
    jsonrpc_requests.add(1, {"method": method, "outcome": outcome})


def record_user_service_call(grpc_method, outcome, duration_seconds):
    user_service_duration.record(
        duration_seconds, {"grpc_method": grpc_method, "outcome": outcome}
    )
