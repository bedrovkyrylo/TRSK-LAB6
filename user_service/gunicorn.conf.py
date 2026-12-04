bind = "0.0.0.0:8081"
workers = 1


def post_fork(server, worker):
    from app.telemetry import init_telemetry
    from app.views import app

    init_telemetry(app, "user-service")

    from app.grpc_server import start_grpc_server

    start_grpc_server()
