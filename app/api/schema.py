from rest_framework import serializers


class CsrfTokenResponseSerializer(serializers.Serializer):
    csrfToken = serializers.CharField()


class LoginResponseSerializer(serializers.Serializer):
    user = serializers.DictField()


class MeResponseSerializer(serializers.Serializer):
    username = serializers.CharField()
    display_name = serializers.CharField()
    role = serializers.ChoiceField(choices=('admin', 'cashier', 'operator', 'viewer'))
    permissions = serializers.ListField(child=serializers.ChoiceField(choices=('records.edit', 'records.delete', 'monitoring.view', 'messages.mark_read')))


class AnalyticsOverviewResponseSerializer(serializers.Serializer):
    scheduled_pickups = serializers.IntegerField()
    open_missed_pickups = serializers.IntegerField()
    active_subscriptions = serializers.IntegerField()
    as_of = serializers.DateTimeField()
    waste_pickups_date_scope = serializers.CharField(required=False)


class AnalyticsCountRowSerializer(serializers.Serializer):
    sector = serializers.CharField(required=False)
    status = serializers.CharField(required=False)
    subscription_type = serializers.CharField(required=False)
    count = serializers.IntegerField()


class AnalyticsSeriesResponseSerializer(serializers.Serializer):
    start_date = serializers.DateField()
    end_date = serializers.DateField()
    pickups_by_sector = AnalyticsCountRowSerializer(many=True)
    pickups_date_scope = serializers.CharField()
    missed_pickups_by_status = AnalyticsCountRowSerializer(many=True)
    subscriptions_by_type = AnalyticsCountRowSerializer(many=True)


class AuditEventRowSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    actor = serializers.CharField(allow_null=True)
    model = serializers.CharField()
    object_id = serializers.CharField()
    action = serializers.CharField()
    before = serializers.JSONField()
    after = serializers.JSONField()
    reason = serializers.CharField(allow_blank=True)
    created_at = serializers.DateTimeField()


class AuditEventPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = AuditEventRowSerializer(many=True)


class WeatherCurrentResponseSerializer(serializers.Serializer):
    source = serializers.CharField()
    observed_at = serializers.DateTimeField()
    latitude = serializers.FloatField()
    longitude = serializers.FloatField()
    weather = serializers.JSONField()


class DeviceLastSeenRowSerializer(serializers.Serializer):
    device_id = serializers.CharField()
    last_seen = serializers.DateTimeField()
    stale = serializers.BooleanField()
    last_reading_status = serializers.CharField(allow_null=True)
    location = serializers.CharField(allow_null=True)


class DeviceLastSeenResponseSerializer(serializers.Serializer):
    stale_after_minutes = serializers.IntegerField()
    devices = DeviceLastSeenRowSerializer(many=True)
