bind = "0.0.0.0:8080"


def post_fork(server, worker):
    from app.telemetry import init_telemetry
    from app.views import app

    init_telemetry(app, "expense-service")
