import os

bind = "0.0.0.0:8081"
workers = 1

logconfig_dict = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {
        "trace_context": {"()": "app.logging_config.OTelTraceContextFilter"}
    },
    "formatters": {
        "json": {
            "()": "app.logging_config.JsonFormatter",
            "service_name": os.environ.get("OTEL_SERVICE_NAME", "user-service"),
        }
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "stream": "ext://sys.stdout",
            "formatter": "json",
            "filters": ["trace_context"],
        }
    },
    "root": {"level": "INFO", "handlers": ["console"]},
    "loggers": {
        "gunicorn.error": {"level": "INFO", "handlers": [], "propagate": True},
        "gunicorn.access": {
            "level": "WARNING",
            "handlers": [],
            "propagate": True,
        },
    },
}


def post_fork(server, worker):
    from app.request_logging import register_request_logging
    from app.telemetry import init_telemetry
    from app.views import app

    init_telemetry(app, "user-service")
    register_request_logging(app)

    from app.grpc_server import start_grpc_server

    start_grpc_server()
