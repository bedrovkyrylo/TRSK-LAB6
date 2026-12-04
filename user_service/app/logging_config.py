import json
import logging
from datetime import datetime, timezone

from opentelemetry import trace

NO_TRACE_ID = "0" * 32
NO_SPAN_ID = "0" * 16

STANDARD_ATTRIBUTES = frozenset(
    logging.LogRecord("", 0, "", 0, "", (), None).__dict__
) | {"message", "asctime", "trace_id", "span_id"}


class OTelTraceContextFilter(logging.Filter):
    def filter(self, record):
        context = trace.get_current_span().get_span_context()
        if context.is_valid:
            record.trace_id = f"{context.trace_id:032x}"
            record.span_id = f"{context.span_id:016x}"
        else:
            record.trace_id = NO_TRACE_ID
            record.span_id = NO_SPAN_ID
        return True


class JsonFormatter(logging.Formatter):
    def __init__(self, service_name=""):
        super().__init__()
        self.service_name = service_name

    def format(self, record):
        payload = {
            "timestamp": datetime.fromtimestamp(
                record.created, timezone.utc
            ).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "service": self.service_name,
            "logger": record.name,
            "message": record.getMessage(),
            "trace_id": getattr(record, "trace_id", NO_TRACE_ID),
            "span_id": getattr(record, "span_id", NO_SPAN_ID),
        }
        for key, value in record.__dict__.items():
            if key not in STANDARD_ATTRIBUTES:
                payload[key] = value
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)
