import os
from concurrent import futures
from pathlib import Path

import grpc
import pytest
from opentelemetry import metrics as otel_metrics
from opentelemetry import trace
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
    InMemorySpanExporter,
)
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.grpc_gen import auth_pb2, auth_pb2_grpc

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg2://expense:expense@localhost:5434/expense_test",
)
os.environ["DATABASE_URL"] = TEST_DATABASE_URL

MIGRATIONS_DIR = str(Path(__file__).resolve().parent.parent / "migrations")


class FakeAuthService(auth_pb2_grpc.AuthServiceServicer):
    def __init__(self):
        self.reset()

    def reset(self):
        self.users = {}
        self.tokens = {}
        self.calls = []
        self._next_id = 1

    def add_user(self, name, role):
        user_id = self._next_id
        self._next_id += 1
        token = f"token-{user_id}"
        self.users[user_id] = {"name": name, "role": role}
        self.tokens[token] = user_id
        return user_id, token

    def remove_user(self, user_id):
        self.users.pop(user_id, None)

    def set_role(self, user_id, role):
        self.users[user_id]["role"] = role

    def calls_to(self, method):
        return [metadata for name, metadata in self.calls if name == method]

    def _identity(self, token):
        user_id = self.tokens.get(token)
        user = self.users.get(user_id)
        return (user_id, user) if user else (None, None)

    def ValidateToken(self, request, context):
        self.calls.append(("ValidateToken", dict(context.invocation_metadata())))
        user_id, user = self._identity(request.token)
        if user is None:
            return auth_pb2.ValidateTokenResponse(is_valid=False)
        return auth_pb2.ValidateTokenResponse(
            is_valid=True, user_id=str(user_id), roles=[user["role"]]
        )

    def GetUser(self, request, context):
        metadata = dict(context.invocation_metadata())
        self.calls.append(("GetUser", metadata))
        value = metadata.get("authorization", "")
        _, caller = self._identity(value.removeprefix("Bearer ").strip())
        if caller is None:
            context.abort(
                grpc.StatusCode.UNAUTHENTICATED,
                "Missing or invalid authorization token",
            )
        if caller["role"] not in ("admin", "auditor"):
            context.abort(grpc.StatusCode.PERMISSION_DENIED, "Access denied")
        user = self.users.get(request.user_id)
        if user is None:
            return auth_pb2.GetUserResponse(exists=False)
        return auth_pb2.GetUserResponse(
            exists=True,
            user_id=request.user_id,
            name=user["name"],
            role=user["role"],
        )


def ensure_database(url):
    target = make_url(url)
    engine = create_engine(
        target.set(database="postgres"), isolation_level="AUTOCOMMIT"
    )
    with engine.connect() as connection:
        exists = connection.execute(
            text("SELECT 1 FROM pg_database WHERE datname = :name"),
            {"name": target.database},
        ).scalar()
        if not exists:
            connection.execute(text(f'CREATE DATABASE "{target.database}"'))
    engine.dispose()


def _data_points(reader, name):
    data = reader.get_metrics_data()
    if data is None:
        return []
    return [
        point
        for resource_metrics in data.resource_metrics
        for scope_metrics in resource_metrics.scope_metrics
        for metric in scope_metrics.metrics
        if metric.name == name
        for point in metric.data.data_points
    ]


@pytest.fixture(scope="session")
def auth_server():
    servicer = FakeAuthService()
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=4))
    auth_pb2_grpc.add_AuthServiceServicer_to_server(servicer, server)
    port = server.add_insecure_port("127.0.0.1:0")
    server.start()
    os.environ["USER_SERVICE_GRPC_ADDR"] = f"127.0.0.1:{port}"
    yield servicer
    server.stop(None)


@pytest.fixture(scope="session")
def flask_app():
    from flask_migrate import upgrade

    from app.models import db
    from app.views import app as application

    ensure_database(TEST_DATABASE_URL)
    application.config["TESTING"] = True
    with application.app_context():
        db.drop_all()
        db.session.execute(text("DROP TABLE IF EXISTS alembic_version"))
        db.session.commit()
        upgrade(directory=MIGRATIONS_DIR)
    return application


@pytest.fixture(autouse=True)
def clean_state(flask_app, auth_server):
    from app.models import db

    with flask_app.app_context():
        db.session.execute(
            text("TRUNCATE categories, records RESTART IDENTITY CASCADE")
        )
        db.session.commit()
    auth_server.reset()


@pytest.fixture
def client(flask_app, auth_server):
    return flask_app.test_client()


@pytest.fixture
def create_user(auth_server):
    def factory(name, role="user"):
        user_id, token = auth_server.add_user(name, role)
        return {
            "id": user_id,
            "name": name,
            "token": token,
            "headers": {"Authorization": f"Bearer {token}"},
        }

    return factory


@pytest.fixture
def admin(create_user):
    return create_user("admin", "admin")


@pytest.fixture
def auditor(create_user):
    return create_user("boris", "auditor")


@pytest.fixture
def ivan(create_user):
    return create_user("ivan")


@pytest.fixture
def olena(create_user):
    return create_user("olena")


@pytest.fixture(scope="session")
def span_exporter():
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    trace.set_tracer_provider(provider)
    return exporter


@pytest.fixture(scope="session")
def metric_reader():
    from app.telemetry import metric_views

    reader = InMemoryMetricReader()
    otel_metrics.set_meter_provider(
        MeterProvider(metric_readers=[reader], views=metric_views())
    )
    return reader


@pytest.fixture
def counter_value(metric_reader):
    def read(name, **attributes):
        return sum(
            point.value
            for point in _data_points(metric_reader, name)
            if dict(point.attributes or {}) == attributes
        )

    return read


@pytest.fixture
def histogram_stats(metric_reader):
    def read(name, **attributes):
        points = [
            point
            for point in _data_points(metric_reader, name)
            if dict(point.attributes or {}) == attributes
        ]
        return {
            "count": sum(point.count for point in points),
            "sum": sum(point.sum for point in points),
        }

    return read


@pytest.fixture
def histogram_bounds(metric_reader):
    def read(name):
        points = _data_points(metric_reader, name)
        return tuple(points[0].explicit_bounds) if points else None

    return read
