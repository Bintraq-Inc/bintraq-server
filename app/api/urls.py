from django.urls import include, path
from rest_framework.routers import DefaultRouter
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from .auth import CsrfView, LoginView, LogoutView, MeView
from django.urls import re_path
from .views import (
    WastePickupViewSet, MissedPickupViewSet, SubscriptionViewSet,
    DustbinApplicationViewSet, FeedbackViewSet, MessageViewSet,
    DustbinViewSet, BinStatusViewSet, AnalyticsView, AnalyticsSeriesView, AuditEventView, ReportExportView,
    EnvironmentCurrentView, EnvironmentHistoryView, DeviceLastSeenView,
)

router = DefaultRouter()
router.register('waste-pickups', WastePickupViewSet)
router.register('missed-pickups', MissedPickupViewSet)
router.register('subscriptions', SubscriptionViewSet)
router.register('dustbin-applications', DustbinApplicationViewSet)
router.register('feedback', FeedbackViewSet)
router.register('messages', MessageViewSet)
router.register('dustbins', DustbinViewSet)
router.register('bin-status', BinStatusViewSet)

urlpatterns = [
    path('auth/csrf/', CsrfView.as_view(), name='api-csrf'),
    path('auth/login/', LoginView.as_view(), name='api-login'),
    path('auth/logout/', LogoutView.as_view(), name='api-logout'),
    path('auth/me/', MeView.as_view(), name='api-me'),
    path('analytics/overview/', AnalyticsView.as_view(), name='analytics-overview'),
    path('analytics/series/', AnalyticsSeriesView.as_view(), name='analytics-series'),
    path('audit-events/', AuditEventView.as_view(), name='audit-events'),
    path('environment/current/', EnvironmentCurrentView.as_view(), name='environment-current'),
    path('environment/history/', EnvironmentHistoryView.as_view(), name='environment-history'),
    path('devices/last-seen/', DeviceLastSeenView.as_view(), name='device-last-seen'),
    re_path(r'^reports/(?P<resource>waste-pickups|missed-pickups|subscriptions|bin-status)/$', ReportExportView.as_view(), name='report-export'),
    path('schema/', SpectacularAPIView.as_view(), name='api-schema'),
    path('docs/', SpectacularSwaggerView.as_view(url_name='api-schema'), name='api-docs'),
    path('', include(router.urls)),
]
