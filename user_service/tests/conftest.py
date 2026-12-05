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

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg2://users:users@localhost:5433/users_test",
)
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ.setdefault(
    "JWT_SECRET_KEY", "test-secret-key-0123456789abcdef0123456789"
)

MIGRATIONS_DIR = str(Path(__file__).resolve().parent.parent / "migrations")
PASSWORD = "StrongPass123"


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
def clean_tables(flask_app):
    from app.models import db

    with flask_app.app_context():
        db.session.execute(text("TRUNCATE users RESTART IDENTITY CASCADE"))
        db.session.commit()


@pytest.fixture
def client(flask_app):
    return flask_app.test_client()


@pytest.fixture(scope="session")
def password():
    return PASSWORD


@pytest.fixture(scope="session")
def password_hash():
    from app.auth import hash_password

    return hash_password(PASSWORD)


@pytest.fixture
def create_user(flask_app, password_hash):
    from flask_jwt_extended import create_access_token

    from app.models import UserModel, db

    def factory(name, role="user"):
        with flask_app.app_context():
            user = UserModel(name=name, password_hash=password_hash, role=role)
            db.session.add(user)
            db.session.commit()
            user_id = user.id
            token = create_access_token(
                identity=str(user_id), additional_claims={"roles": [role]}
            )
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


@pytest.fixture(scope="session")
def grpc_stub(flask_app, span_exporter):
    from opentelemetry.instrumentation.grpc import server_interceptor

    from app.grpc_gen import auth_pb2_grpc
    from app.grpc_server import METHOD_ROLES, AuthServicer, resolve_identity
    from app.interceptors import RBACServerInterceptor

    server = grpc.server(
        futures.ThreadPoolExecutor(max_workers=4),
        interceptors=[
            server_interceptor(),
            RBACServerInterceptor(METHOD_ROLES, resolve_identity),
        ],
    )
    auth_pb2_grpc.add_AuthServiceServicer_to_server(AuthServicer(), server)
    port = server.add_insecure_port("127.0.0.1:0")
    server.start()
    channel = grpc.insecure_channel(f"127.0.0.1:{port}")
    yield auth_pb2_grpc.AuthServiceStub(channel)
    channel.close()
    server.stop(None)
