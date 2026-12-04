bind = "0.0.0.0:8081"
workers = 1


def post_fork(server, worker):
    from app.grpc_server import start_grpc_server

    start_grpc_server()
