import json
import os
import subprocess
import sys
from pathlib import Path

SERVICE_DIR = Path(__file__).resolve().parent.parent

SCRIPT = """
import json
import logging
import logging.config
import runpy

from opentelemetry.sdk.trace import TracerProvider

logging.config.dictConfig(runpy.run_path("gunicorn.conf.py")["logconfig_dict"])
tracer = TracerProvider().get_tracer("test")
with tracer.start_as_current_span("work") as span:
    logging.getLogger("app.test").info("inside span", extra={"order_id": 7})
    context = span.get_span_context()
    print(json.dumps({
        "expected_trace_id": format(context.trace_id, "032x"),
        "expected_span_id": format(context.span_id, "016x"),
    }))
logging.getLogger("app.test").warning("outside span")
logging.getLogger("gunicorn.error").info("server message")
"""


def run_script():
    env = {**os.environ, "OTEL_SERVICE_NAME": "service-under-test"}
    result = subprocess.run(
        [sys.executable, "-c", SCRIPT],
        cwd=SERVICE_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    return [json.loads(line) for line in result.stdout.splitlines() if line.strip()]


def test_logging_config_writes_correlated_json_lines():
    inside, expected, outside, server = run_script()
    assert inside["message"] == "inside span"
    assert inside["level"] == "INFO"
    assert inside["service"] == "service-under-test"
    assert inside["order_id"] == 7
    assert inside["trace_id"] == expected["expected_trace_id"]
    assert inside["span_id"] == expected["expected_span_id"]
    assert outside["level"] == "WARNING"
    assert outside["trace_id"] == "0" * 32
    assert server["logger"] == "gunicorn.error"
    assert server["message"] == "server message"
