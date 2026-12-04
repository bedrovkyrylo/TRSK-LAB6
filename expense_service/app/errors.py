class ServiceError(Exception):
    def __init__(self, status, error, message, errors=None):
        super().__init__(message)
        self.status = status
        self.error = error
        self.message = message
        self.errors = errors
