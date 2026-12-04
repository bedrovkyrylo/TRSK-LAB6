from freezegun import freeze_time


def test_liveness_returns_alive(client):
    response = client.get("/healthz/live")
    assert response.status_code == 200
    assert response.json["status"] == "alive"


@freeze_time("2026-10-05 12:00:00")
def test_liveness_timestamp_is_current_utc_time(client):
    response = client.get("/healthz/live")
    assert response.json["timestamp"].startswith("2026-10-05T12:00:00")


def test_readiness_reports_database_connection(client):
    response = client.get("/healthz/ready")
    assert response.status_code == 200
    assert response.json["status"] == "ready"
    assert response.json["database"] == "connected"
