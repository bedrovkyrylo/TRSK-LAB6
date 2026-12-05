import json
import os
import subprocess
import sys
from pathlib import Path

SERVICE_DIR = Path(__file__).resolve().parent.parent

SCRIPT = """
import json
import os
import sys

from opentelemetry import trace
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
    InMemorySpanExporter,
)

from app.telemetry import init_telemetry
from app.views import app

init_telemetry(app, "default-name")
exporter = InMemorySpanExporter()
provider = trace.get_tracer_provider()
provider.add_span_processor(SimpleSpanProcessor(exporter))
client = app.test_client()
with client.get("/healthz/live") as response:
    response.get_data()
with client.get("/category") as response:
    response.get_data()
payload = {
    "service": provider.resource.attributes["service.name"],
    "spans": [span.name for span in exporter.get_finished_spans()],
}
print(json.dumps(payload))
sys.stdout.flush()
os._exit(0)
"""


def run_script(**env_overrides):
    env = {**os.environ, "OTEL_EXPORTER_OTLP_ENDPOINT": "http://127.0.0.1:1"}
    env.pop("OTEL_SERVICE_NAME", None)
    env.update(env_overrides)
    result = subprocess.run(
        [sys.executable, "-c", SCRIPT],
        cwd=SERVICE_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout.strip().splitlines()[-1])


def test_service_name_comes_from_environment():
    payload = run_script(OTEL_SERVICE_NAME="service-under-test")
    assert payload["service"] == "service-under-test"


def test_service_name_falls_back_to_default():
    assert run_script()["service"] == "default-name"


def test_flask_requests_are_traced_but_health_checks_are_not():
    payload = run_script()
    assert len(payload["spans"]) == 1
    assert all("healthz" not in name for name in payload["spans"])
