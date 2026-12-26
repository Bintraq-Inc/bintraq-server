from django.http import JsonResponse
from rest_framework.views import exception_handler as drf_exception_handler


def _listify(value):
    return [value] if isinstance(value, str) else value


def exception_handler(exc, context):
    """Return validation errors consistently as {field: [messages]}."""
    response = drf_exception_handler(exc, context)
    if response is not None and response.status_code == 400 and isinstance(response.data, dict):
        response.data = {key: _listify(val) if key != 'detail' else val for key, val in response.data.items()}
    return response


def csrf_failure(request, reason=''):
    """JSON CSRF failure for API calls so the SPA can parse it; HTML elsewhere."""
    if request.path.startswith('/api/'):
        return JsonResponse({'detail': 'CSRF verification failed. Fetch /api/v1/auth/csrf/ and retry.', 'code': 'csrf_failed'}, status=403)
    from django.views.csrf import csrf_failure as default_failure
    return default_failure(request, reason=reason)
