from django.db import close_old_connections, connections


class DatabaseConnectionCleanupMiddleware:
    """Prevent database connections from accumulating in long-lived WSGI workers."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        close_old_connections()
        try:
            return self.get_response(request)
        finally:
            connections.close_all()
