from django.contrib.auth import get_user_model
from rest_framework import serializers
from django.conf import settings
import re

from ussd_app.models import WastePickup, MissedPickup, Subscription, DustbinApplication, Feedback, Message
from gayaza_sensor.models import Dustbin
from dustbin_sensor.models import BinStatus


PHONE_PATTERN = re.compile(r'^\+?\d{7,15}$')


def validate_phone_value(value):
    if not PHONE_PATTERN.match(re.sub(r'[\s-]', '', value or '')):
        raise serializers.ValidationError('Enter a valid phone number (7-15 digits, optional leading +).')


class PublicUserSerializer(serializers.ModelSerializer):
    groups = serializers.SerializerMethodField()
    def get_groups(self, obj):
        return list(obj.groups.values_list('name', flat=True))
    class Meta:
        model = get_user_model()
        fields = ('id', 'username', 'first_name', 'last_name', 'is_staff', 'is_superuser', 'groups')


class AuditFieldsMixin:
    """Mixin marker for viewsets; writable model fields remain validated by DRF."""


class WastePickupSerializer(serializers.ModelSerializer):
    name = serializers.CharField(source='user_name')
    phone = serializers.CharField(source='phone_number', validators=[validate_phone_value])
    currency = serializers.SerializerMethodField()
    def get_currency(self, obj) -> str:
        return settings.CURRENCY_CODE
    class Meta:
        model = WastePickup
        fields = ('id', 'name', 'phone', 'sector', 'waste_type', 'address', 'pickup_day', 'pickup_time', 'pickup_amount', 'currency')
        read_only_fields = ('pickup_amount', 'currency')


class MissedPickupSerializer(serializers.ModelSerializer):
    phone = serializers.CharField(source='pickup.phone_number', read_only=True)
    waste_pickup = serializers.PrimaryKeyRelatedField(source='pickup', queryset=WastePickup.objects.all())
    reported_at = serializers.DateTimeField(source='report_time', read_only=True)
    status = serializers.SerializerMethodField()
    status_display = serializers.SerializerMethodField()
    def get_status(self, obj) -> str:
        return 'resolved' if obj.status.lower() == 'resolved' else 'pending'
    def get_status_display(self, obj) -> str:
        return 'Resolved' if obj.status.lower() == 'resolved' else 'Pending'
    class Meta:
        model = MissedPickup
        fields = ('id', 'waste_pickup', 'phone', 'reported_at', 'status', 'status_display', 'comments')
        read_only_fields = ('phone', 'reported_at', 'status', 'status_display')


class SubscriptionSerializer(serializers.ModelSerializer):
    phone = serializers.CharField(source='phone_number', validators=[validate_phone_value])
    plan = serializers.CharField(source='subscription_type')
    currency = serializers.SerializerMethodField()
    def get_currency(self, obj) -> str:
        return settings.CURRENCY_CODE
    class Meta:
        model = Subscription
        fields = ('id', 'phone', 'plan', 'sector', 'start_date', 'end_date', 'active', 'amount', 'currency')
        read_only_fields = ('start_date', 'end_date', 'amount', 'active', 'currency')


class DustbinApplicationSerializer(serializers.ModelSerializer):
    phone = serializers.CharField(source='phone_number', validators=[validate_phone_value])
    class Meta:
        model = DustbinApplication
        fields = ('id', 'name', 'phone', 'location', 'business_type', 'waste_type_generation', 'status', 'created_at', 'updated_at')
        read_only_fields = ('status', 'created_at', 'updated_at')


class FeedbackSerializer(serializers.ModelSerializer):
    phone = serializers.CharField(source='confirm_number', read_only=True)
    message = serializers.CharField(source='write_feedback', read_only=True)
    class Meta:
        model = Feedback
        fields = ('id', 'phone', 'message', 'created_at')
        read_only_fields = ('id', 'phone', 'message', 'created_at')


class MessageSerializer(serializers.ModelSerializer):
    message_type = serializers.SerializerMethodField()
    phone = serializers.SerializerMethodField()
    def get_message_type(self, obj) -> str:
        return {'WastePickup': 'scheduled', 'MissedPickup': 'missed', 'Subscription': 'subscription'}.get(obj.message_type, obj.message_type.lower())
    def get_phone(self, obj) -> str | None:
        model = {'WastePickup': WastePickup, 'MissedPickup': MissedPickup, 'Subscription': Subscription}.get(obj.message_type)
        if model is None:
            return None
        record = model.objects.filter(pk=obj.related_id).select_related('pickup').first() if model is MissedPickup else model.objects.filter(pk=obj.related_id).first()
        if record is None:
            return None
        return record.pickup.phone_number if model is MissedPickup else record.phone_number
    class Meta:
        model = Message
        fields = ('id', 'message_type', 'related_id', 'phone', 'content', 'created_at', 'is_read')
        read_only_fields = fields


class DustbinSerializer(serializers.ModelSerializer):
    class Meta:
        model = Dustbin
        fields = '__all__'
        read_only_fields = ('id', 'name', 'location', 'latitude', 'longitude', 'fill_level', 'load_type', 'last_updated', 'uncollected_waste')


class BinStatusSerializer(serializers.ModelSerializer):
    class Meta:
        model = BinStatus
        fields = '__all__'
        read_only_fields = ('id', 'device_id', 'location', 'distance', 'status', 'timestamp')
