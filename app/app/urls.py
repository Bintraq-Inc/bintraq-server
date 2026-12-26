"""
URL configuration for app project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.conf import settings
from django.contrib import admin
from django.urls import path, include
from django.http import JsonResponse
from django.db import connections
from ussd_app import views as ussd_views


def health(request):
    return JsonResponse({'status': 'ok'})


def readiness(request):
    try:
        connections['default'].ensure_connection()
    except Exception:
        return JsonResponse({'status': 'not_ready'}, status=503)
    return JsonResponse({'status': 'ready'})



urlpatterns = [
    path('api/v1/', include('api.urls')),
    path('health/', health, name='health'),
    path('ready/', readiness, name='readiness'),
    path('ussd', ussd_views.ussd, name='legacy-ussd-callback'),
    path('ussd/', include('ussd_app.urls')),
    path('devices/', include('dustbin_sensor.urls')),
    path('admin/', admin.site.urls),
    path('', include('gayaza_sensor.urls')),
    path('', include('dustbin_sensor.urls')),
]

if settings.DEBUG:
    urlpatterns.append(path('schema-viewer/', include('schema_viewer.urls')))
