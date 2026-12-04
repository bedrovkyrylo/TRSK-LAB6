import logging
import time

from flask import g, request

logger = logging.getLogger("app.request")


def register_request_logging(app):
    @app.before_request
    def start_timer():
        g.request_started = time.perf_counter()

    @app.after_request
    def log_request(response):
        if request.path.startswith("/healthz"):
            return response
        started = g.get("request_started")
        duration_ms = None
        if started is not None:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
        status = response.status_code
        if status >= 500:
            level = logging.ERROR
        elif status >= 400:
            level = logging.WARNING
        else:
            level = logging.INFO
        logger.log(
            level,
            "request completed",
            extra={
                "http_method": request.method,
                "http_path": request.path,
                "http_route": request.url_rule.rule if request.url_rule else None,
                "http_status": status,
                "duration_ms": duration_ms,
            },
        )
        return response
