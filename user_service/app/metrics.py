from opentelemetry import metrics as otel_metrics

meter = otel_metrics.get_meter("user_service")

http_requests = meter.create_counter(
    "app.http.requests", description="Completed HTTP requests"
)
http_duration = meter.create_histogram(
    "app.http.request.duration", unit="s", description="HTTP request duration"
)
registrations = meter.create_counter(
    "user.registrations", description="Registration attempts by outcome"
)
logins = meter.create_counter(
    "user.logins", description="Login attempts by outcome"
)
token_validations = meter.create_counter(
    "user.token.validations", description="gRPC token validations by outcome"
)
role_changes = meter.create_counter(
    "user.role.changes", description="Role changes by new role"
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


def record_registration(outcome):
    registrations.add(1, {"outcome": outcome})


def record_login(outcome):
    logins.add(1, {"outcome": outcome})


def record_token_validation(outcome):
    token_validations.add(1, {"outcome": outcome})


def record_role_change(role):
    role_changes.add(1, {"role": role})
