import logging
import uuid
from contextvars import ContextVar

current_request_id = ContextVar('current_request_id', default='-')


class RequestIdFilter(logging.Filter):
    """Add the current request ID to log records so X-Request-ID can be traced."""
    def filter(self, record):
        record.request_id = current_request_id.get()
        return True


class RequestIdMiddleware:
    """Expose a server-generated request ID on the request, response and logs."""
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.request_id = str(uuid.uuid4())
        token = current_request_id.set(request.request_id)
        try:
            response = self.get_response(request)
        finally:
            current_request_id.reset(token)
        response['X-Request-ID'] = request.request_id
        return response
