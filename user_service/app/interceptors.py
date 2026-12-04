import grpc


def bearer_token(metadata):
    value = dict(metadata).get("authorization", "")
    if value.lower().startswith("bearer "):
        return value[7:].strip()
    return None


class RBACServerInterceptor(grpc.ServerInterceptor):
    def __init__(self, method_roles_map, identity_resolver):
        self.method_roles_map = method_roles_map
        self.identity_resolver = identity_resolver

    def intercept_service(self, continuation, handler_call_details):
        required_roles = self.method_roles_map.get(handler_call_details.method)
        if not required_roles:
            return continuation(handler_call_details)

        token = bearer_token(handler_call_details.invocation_metadata)
        identity = self.identity_resolver(token) if token else None
        if identity is None:
            return self._deny(
                grpc.StatusCode.UNAUTHENTICATED,
                "Missing or invalid authorization token",
            )
        if identity["role"] not in required_roles:
            return self._deny(
                grpc.StatusCode.PERMISSION_DENIED,
                "Access denied by gRPC RBAC Interceptor",
            )
        return continuation(handler_call_details)

    @staticmethod
    def _deny(code, message):
        def terminate(request, context):
            context.abort(code, message)

        return grpc.unary_unary_rpc_method_handler(terminate)
