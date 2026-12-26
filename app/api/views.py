import csv
import json
from io import BytesIO
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponse, StreamingHttpResponse
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError as APIValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.permissions import BasePermission
from drf_spectacular.utils import extend_schema, OpenApiParameter, OpenApiResponse, OpenApiTypes

from dustbin_sensor.models import BinStatus
from gayaza_sensor.models import Dustbin, WeatherCache
from ussd_app.models import WastePickup, MissedPickup, Subscription, DustbinApplication, Feedback, Message, AuditEvent
from ussd_app.audit import record_event, snapshot_instance
from .permissions import StaffRolePermission
from .serializers import (
    WastePickupSerializer, MissedPickupSerializer, SubscriptionSerializer,
    DustbinApplicationSerializer, FeedbackSerializer, MessageSerializer,
    DustbinSerializer, BinStatusSerializer,
)
from .services import validate_transition
from ussd_app.services import subscription_end_date_for_type
from .schema import (
    AnalyticsOverviewResponseSerializer, AnalyticsSeriesResponseSerializer,
    AuditEventPageSerializer, WeatherCurrentResponseSerializer,
    DeviceLastSeenResponseSerializer,
)


def record_audit(actor, instance, action, before=None, after=None, reason=''):
    return record_event(actor, instance, action, before, after, reason)


def snapshot(instance):
    return snapshot_instance(instance)


def query_date(params, name):
    alias = {'start_date': 'date_from', 'end_date': 'date_to'}.get(name)
    raw = params.get(name) or (params.get(alias) if alias else None)
    if not raw:
        return None
    value = parse_date(raw)
    if value is None:
        raise APIValidationError({name: 'Use ISO date format YYYY-MM-DD.'})
    return value


class AuditedModelViewSet(viewsets.ModelViewSet):
    permission_classes = [StaffRolePermission]
    audit_excluded = {'user'}

    @transaction.atomic
    def perform_create(self, serializer):
        instance = serializer.save()
        record_audit(self.request.user, instance, 'create', after=snapshot(instance))

    @transaction.atomic
    def perform_update(self, serializer):
        instance = self.get_object()
        before = snapshot(instance)
        updated = serializer.save()
        record_audit(self.request.user, updated, 'update', before=before, after=snapshot(updated))

    @transaction.atomic
    def perform_destroy(self, instance):
        before = snapshot(instance)
        record_audit(self.request.user, instance, 'delete', before=before)
        instance.delete()

    @transaction.atomic
    def apply_transition_patch(self, request, pk, field):
        instance = self.get_object()
        if field not in request.data:
            raise APIValidationError({field: 'This field is required for a status change.'})
        try:
            value = validate_transition(instance, field, request.data.get(field))
        except ValidationError as exc:
            raise APIValidationError(exc.message_dict if hasattr(exc, 'message_dict') else exc.messages)
        payload = request.data.copy()
        payload.pop(field, None)
        payload.pop('reason', None)
        serializer = self.get_serializer(instance, data=payload, partial=True)
        serializer.is_valid(raise_exception=True)
        before = snapshot(instance)
        instance = serializer.save()
        setattr(instance, field, value)
        update_fields = [field]
        if isinstance(instance, Subscription):
            now = timezone.now()
            next_end_date = now if value == 'ended' else subscription_end_date_for_type(instance.subscription_type, now)
            if next_end_date is not None and next_end_date != instance.end_date:
                instance.end_date = next_end_date
                update_fields.append('end_date')
        if isinstance(instance, DustbinApplication):
            update_fields.append('updated_at')
        instance.save(update_fields=update_fields)
        record_audit(request.user, instance, 'status_change', before, snapshot(instance), request.data.get('reason', ''))
        return Response(self.get_serializer(instance).data)

    def get_queryset(self):
        queryset = super().get_queryset()
        params = self.request.query_params
        phone = params.get('phone') or params.get('phone_number')
        if phone:
            if self.queryset.model is MissedPickup:
                queryset = queryset.filter(pickup__phone_number__icontains=phone)
            elif self.queryset.model is Feedback:
                queryset = queryset.filter(confirm_number__icontains=phone)
            elif hasattr(self.queryset.model, 'phone_number'):
                queryset = queryset.filter(phone_number__icontains=phone)
        start = query_date(params, 'start_date')
        end = query_date(params, 'end_date')
        if start or end:
            date_field = {'WastePickup': None, 'MissedPickup': 'report_time__date', 'Subscription': 'start_date__date', 'DustbinApplication': 'created_at__date', 'Feedback': 'created_at__date', 'Message': 'created_at__date'}.get(self.queryset.model.__name__)
            if not date_field:
                raise APIValidationError({'start_date': 'This resource does not store a date that can support date filtering.'})
            if start:
                queryset = queryset.filter(**{f'{date_field}__gte': start})
            if end:
                queryset = queryset.filter(**{f'{date_field}__lte': end})
        return queryset


class WastePickupViewSet(AuditedModelViewSet):
    queryset = WastePickup.objects.select_related('user').all().order_by('-id')
    serializer_class = WastePickupSerializer
    filterset_fields = ('sector', 'waste_type', 'pickup_day')
    search_fields = ('phone_number', 'user_name', 'sector', 'address')
    ordering_fields = ('id', 'pickup_day', 'pickup_amount')

    @transaction.atomic
    def perform_destroy(self, instance):
        for missed in instance.missedpickup_set.all():
            record_audit(self.request.user, missed, 'delete', before=snapshot(missed))
        super().perform_destroy(instance)


class MissedPickupViewSet(AuditedModelViewSet):
    queryset = MissedPickup.objects.select_related('pickup').all().order_by('-report_time')
    serializer_class = MissedPickupSerializer
    filterset_fields = ()
    search_fields = ('pickup__phone_number', 'pickup__user_name', 'comments')
    ordering_fields = ('report_time', 'status')

    def get_queryset(self):
        queryset = super().get_queryset()
        status_filter = self.request.query_params.get('status')
        if status_filter:
            value = status_filter.lower()
            if value == 'pending':
                queryset = queryset.filter(status__in=('pending', 'Pending'))
            elif value == 'resolved':
                queryset = queryset.filter(status__in=('resolved', 'Resolved'))
            else:
                raise APIValidationError({'status': ['Choose pending or resolved.']})
        return queryset

    def partial_update(self, request, *args, **kwargs):
        if 'status' in request.data:
            return self.apply_transition_patch(request, kwargs.get('pk'), 'status')
        return super().partial_update(request, *args, **kwargs)

    @action(detail=True, methods=['post'], url_path='transition')
    @transaction.atomic
    def transition(self, request, pk=None):
        return self.apply_transition_patch(request, pk, 'status')


class SubscriptionViewSet(AuditedModelViewSet):
    queryset = Subscription.objects.select_related('user', 'dustbin_application').all().order_by('-start_date')
    serializer_class = SubscriptionSerializer
    filterset_fields = ('active', 'sector')
    search_fields = ('phone_number',)
    ordering_fields = ('start_date', 'end_date', 'amount')

    def get_queryset(self):
        queryset = super().get_queryset()
        plan = self.request.query_params.get('plan') or self.request.query_params.get('subscription_type')
        if plan:
            queryset = queryset.filter(subscription_type=plan)
        return queryset

    def partial_update(self, request, *args, **kwargs):
        if 'active' in request.data:
            return self.apply_transition_patch(request, kwargs.get('pk'), 'active')
        return super().partial_update(request, *args, **kwargs)

    @action(detail=True, methods=['post'], url_path='transition')
    @transaction.atomic
    def transition(self, request, pk=None):
        return self.apply_transition_patch(request, pk, 'active')


class DustbinApplicationViewSet(AuditedModelViewSet):
    queryset = DustbinApplication.objects.all().order_by('-created_at')
    serializer_class = DustbinApplicationSerializer
    filterset_fields = ('status', 'business_type')
    search_fields = ('phone_number', 'name', 'location')
    ordering_fields = ('created_at', 'updated_at', 'status')
    http_method_names = ('get', 'post', 'patch', 'head', 'options')

    def partial_update(self, request, *args, **kwargs):
        if 'status' in request.data:
            return self.apply_transition_patch(request, kwargs.get('pk'), 'status')
        return super().partial_update(request, *args, **kwargs)

    @action(detail=True, methods=['post'], url_path='transition')
    @transaction.atomic
    def transition(self, request, pk=None):
        return self.apply_transition_patch(request, pk, 'status')


class FeedbackViewSet(AuditedModelViewSet):
    queryset = Feedback.objects.all().order_by('-created_at')
    serializer_class = FeedbackSerializer
    http_method_names = ('get', 'head', 'options')
    search_fields = ('confirm_number', 'write_feedback')
    ordering_fields = ('created_at',)


class MessageViewSet(AuditedModelViewSet):
    queryset = Message.objects.all().order_by('-created_at')
    serializer_class = MessageSerializer
    http_method_names = ('get', 'post', 'head', 'options')
    filterset_fields = ('is_read',)
    ordering_fields = ('created_at', 'is_read')

    def create(self, request, *args, **kwargs):
        return Response({'detail': 'Method "POST" not allowed.'}, status=status.HTTP_405_METHOD_NOT_ALLOWED)

    def get_queryset(self):
        queryset = super().get_queryset()
        type_map = {'scheduled': 'WastePickup', 'missed': 'MissedPickup', 'subscription': 'Subscription',
                    'dustbinapplication': 'DustbinApplication'}
        message_type = self.request.query_params.get('message_type')
        if message_type:
            queryset = queryset.filter(message_type=type_map.get(message_type.lower(), message_type))
        phone = self.request.query_params.get('phone')
        if phone:
            pickups = WastePickup.objects.filter(phone_number__icontains=phone).values('id')
            missed = MissedPickup.objects.filter(pickup__phone_number__icontains=phone).values('id')
            subscriptions = Subscription.objects.filter(phone_number__icontains=phone).values('id')
            queryset = queryset.filter(
                Q(message_type='WastePickup', related_id__in=pickups)
                | Q(message_type='MissedPickup', related_id__in=missed)
                | Q(message_type='Subscription', related_id__in=subscriptions)
            )
        return queryset

    @action(detail=True, methods=['post'], url_path='mark-read')
    @transaction.atomic
    def mark_read(self, request, pk=None):
        instance = self.get_object()
        before = snapshot(instance)
        instance.is_read = True
        instance.save(update_fields=['is_read'])
        record_audit(request.user, instance, 'mark_read', before, snapshot(instance))
        return Response(self.get_serializer(instance).data)


class DustbinViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Dustbin.objects.all().order_by('name')
    serializer_class = DustbinSerializer
    permission_classes = [StaffRolePermission]
    search_fields = ('name', 'location', 'load_type')
    filterset_fields = ('load_type',)
    ordering_fields = ('name', 'fill_level', 'last_updated')


class BinStatusViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = BinStatus.objects.all().order_by('-timestamp')
    serializer_class = BinStatusSerializer
    permission_classes = [StaffRolePermission]
    search_fields = ('location', 'status')
    filterset_fields = ('device_id', 'location', 'status')
    ordering_fields = ('timestamp', 'distance', 'status')

    def get_queryset(self):
        queryset = super().get_queryset()
        start = query_date(self.request.query_params, 'start_date')
        end = query_date(self.request.query_params, 'end_date')
        if start and end and start > end:
            raise APIValidationError({'start_date': 'Must be on or before end_date.'})
        if start:
            queryset = queryset.filter(timestamp__date__gte=start)
        if end:
            queryset = queryset.filter(timestamp__date__lte=end)
        return queryset


class ExportPermission(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.is_staff and (
            user.is_superuser or user.groups.filter(name__in=('operators', 'cashiers', 'administrators')).exists()
            or user.has_perm('ussd_app.view_auditevent')
        ))


class AuditPermission(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.is_staff and (
            user.is_superuser or user.groups.filter(name='administrators').exists()
            or user.has_perm('ussd_app.view_auditevent')
        ))


class AuditEventView(APIView):
    permission_classes = [AuditPermission]
    @extend_schema(responses=AuditEventPageSerializer, tags=['Audit'])
    def get(self, request):
        from ussd_app.models import AuditEvent
        queryset = AuditEvent.objects.select_related('actor').all()
        if request.query_params.get('model'):
            queryset = queryset.filter(model_label=request.query_params['model'])
        if request.query_params.get('object_id'):
            queryset = queryset.filter(object_id=request.query_params['object_id'])
        if request.query_params.get('action'):
            queryset = queryset.filter(action=request.query_params['action'])
        # Reuse the configured DRF paginator on this APIView.
        from rest_framework.pagination import PageNumberPagination
        paginator = PageNumberPagination()
        paginator.page_size = 25
        paginator.page_size_query_param = 'page_size'
        paginator.max_page_size = 100
        rows = paginator.paginate_queryset(queryset, request, view=self)
        data = [{'id': x.id, 'actor': x.actor.username if x.actor else None, 'model': x.model_label,
                 'object_id': x.object_id, 'action': x.action, 'before': x.before, 'after': x.after,
                 'reason': x.reason, 'created_at': x.created_at} for x in rows]
        return paginator.get_paginated_response(data)


class EnvironmentCurrentView(APIView):
    permission_classes = [StaffRolePermission]
    @extend_schema(responses=WeatherCurrentResponseSerializer, tags=['Environment'])
    def get(self, request):
        cache = WeatherCache.objects.order_by('-last_updated').first()
        if cache is None:
            return Response({'detail': 'No cached weather observation is available.'}, status=status.HTTP_404_NOT_FOUND)
        return Response({'source': 'WeatherCache', 'observed_at': cache.last_updated,
                         'latitude': cache.latitude, 'longitude': cache.longitude,
                         'weather': cache.data})


class EnvironmentHistoryView(APIView):
    permission_classes = [StaffRolePermission]
    @extend_schema(responses=OpenApiResponse(response=OpenApiTypes.OBJECT, description='History is unavailable because no historical AQI/weather model exists.'), tags=['Environment'])
    def get(self, request):
        return Response({'detail': 'Historical AQI and weather readings are not stored by the current data model.'}, status=status.HTTP_501_NOT_IMPLEMENTED)


class DeviceLastSeenView(APIView):
    permission_classes = [StaffRolePermission]
    @extend_schema(responses=DeviceLastSeenResponseSerializer, tags=['Devices'])
    def get(self, request):
        from django.conf import settings
        from django.db.models import Max
        minutes = settings.SENSOR_STALE_AFTER_MINUTES
        cutoff = timezone.now() - timedelta(minutes=minutes)
        latest = BinStatus.objects.exclude(device_id='').values('device_id').annotate(last_seen=Max('timestamp')).order_by('device_id')
        results = []
        for item in latest:
            row = BinStatus.objects.filter(device_id=item['device_id'], timestamp=item['last_seen']).first()
            results.append({'device_id': item['device_id'], 'last_seen': item['last_seen'],
                            'stale': item['last_seen'] < cutoff,
                            'last_reading_status': row.status if row else None,
                            'location': row.location if row else None})
        return Response({'stale_after_minutes': minutes, 'devices': results})


class ReportExportView(APIView):
    permission_classes = [ExportPermission]
    resources = {
        'waste-pickups': (WastePickup, ('id', 'phone_number', 'user_name', 'sector', 'waste_type', 'address', 'pickup_day', 'pickup_time', 'pickup_amount')),
        'missed-pickups': (MissedPickup, ('id', 'pickup__phone_number', 'pickup__user_name', 'status', 'comments', 'report_time')),
        'subscriptions': (Subscription, ('id', 'phone_number', 'subscription_type', 'sector', 'start_date', 'end_date', 'active', 'amount')),
        'bin-status': (BinStatus, ('id', 'device_id', 'location', 'distance', 'status', 'timestamp')),
    }
    @extend_schema(
        parameters=[OpenApiParameter('format', str, enum=('csv', 'pdf'), description='Export format.')],
        responses={200: OpenApiResponse(response=OpenApiTypes.BINARY, description='CSV or PDF report download.')},
        tags=['Reports'],
    )
    def get(self, request, resource):
        if resource not in self.resources:
            raise APIValidationError({'resource': 'Unknown report resource.'})
        fmt = request.query_params.get('format', 'csv').lower()
        if fmt not in ('csv', 'pdf'):
            raise APIValidationError({'format': 'Choose csv or pdf.'})
        model, columns = self.resources[resource]
        queryset = model.objects.all().order_by('-pk')
        phone = request.query_params.get('phone') or request.query_params.get('phone_number')
        if phone:
            queryset = queryset.filter(pickup__phone_number__icontains=phone) if model is MissedPickup else queryset.filter(phone_number__icontains=phone)
        if request.query_params.get('status') and model in (MissedPickup, Subscription):
            value = request.query_params['status']
            valid = ('pending', 'resolved') if model is MissedPickup else ('active', 'ended')
            if value.lower() not in valid:
                raise APIValidationError({'status': [f"Choose one of: {', '.join(valid)}."]})
            if model is MissedPickup:
                queryset = queryset.filter(status__in=('pending', 'Pending') if value.lower() == 'pending' else ('resolved', 'Resolved'))
            else:
                queryset = queryset.filter(active=value.lower())
        if model is WastePickup and request.query_params.get('sector'):
            queryset = queryset.filter(sector=request.query_params['sector'])
        if model is MissedPickup:
            queryset = queryset.select_related('pickup')
        if model is Subscription and request.query_params.get('subscription_type'):
            queryset = queryset.filter(subscription_type=request.query_params['subscription_type'])
        start = query_date(request.query_params, 'start_date')
        end = query_date(request.query_params, 'end_date')
        if start or end:
            date_field = {MissedPickup: 'report_time__date', Subscription: 'start_date__date', BinStatus: 'timestamp__date'}.get(model)
            if not date_field:
                raise APIValidationError({'start_date': 'This report does not store a date that can support date filtering.'})
            if start:
                queryset = queryset.filter(**{f'{date_field}__gte': start})
            if end:
                queryset = queryset.filter(**{f'{date_field}__lte': end})
        if start and end and start > end:
            raise APIValidationError({'start_date': 'Must be on or before end_date.'})
        if fmt == 'pdf' and queryset.count() > 5000:
            raise APIValidationError({'format': 'PDF exports are limited to 5,000 rows; use CSV for larger reports.'})
        def values(row):
            parts = []
            for name in columns:
                value = row
                for bit in name.split('__'):
                    value = getattr(value, bit)
                parts.append(str(value) if value is not None else '')
            return parts
        if fmt == 'csv':
            class Echo:
                def write(self, value):
                    return value
            writer = csv.writer(Echo())
            def rows():
                headers = list(columns)
                from django.conf import settings
                if resource == 'waste-pickups':
                    headers[-1] = f'pickup_amount ({settings.CURRENCY_CODE})'
                elif resource == 'subscriptions':
                    headers[-1] = f'amount ({settings.CURRENCY_CODE})'
                yield writer.writerow(headers)
                for row in queryset.iterator(chunk_size=500):
                    yield writer.writerow(values(row))
            response = StreamingHttpResponse(rows(), content_type='text/csv; charset=utf-8')
            response['Content-Disposition'] = f'attachment; filename="{resource}.csv"'
            return response
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import landscape, letter
        from reportlab.platypus import SimpleDocTemplate, Table, TableStyle
        output = BytesIO()
        headers = list(columns)
        from django.conf import settings
        if resource == 'waste-pickups':
            headers[-1] = f'pickup_amount ({settings.CURRENCY_CODE})'
        elif resource == 'subscriptions':
            headers[-1] = f'amount ({settings.CURRENCY_CODE})'
        table = Table([headers] + [values(row) for row in queryset.iterator(chunk_size=500)], repeatRows=1)
        table.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#183153')),
                                   ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
                                   ('GRID', (0, 0), (-1, -1), 0.25, colors.grey),
                                   ('FONTSIZE', (0, 0), (-1, -1), 7)]))
        SimpleDocTemplate(output, pagesize=landscape(letter)).build([table])
        response = HttpResponse(output.getvalue(), content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="{resource}.pdf"'
        return response


class AnalyticsView(APIView):
    permission_classes = [StaffRolePermission]
    series = False

    @extend_schema(responses=AnalyticsOverviewResponseSerializer, tags=['Analytics'])
    def get(self, request):
        end = query_date(request.query_params, 'end_date') or timezone.localdate()
        start = query_date(request.query_params, 'start_date') or end - timedelta(days=29)
        if start > end:
            raise APIValidationError({'start_date': 'Must be on or before end_date.'})
        pickups = WastePickup.objects.all()
        subscriptions = Subscription.objects.filter(start_date__date__gte=start, start_date__date__lte=end)
        misses = MissedPickup.objects.filter(report_time__date__gte=start, report_time__date__lte=end)
        if request.query_params.get('phone'):
            phone = request.query_params['phone']
            pickups = pickups.filter(phone_number__icontains=phone)
            subscriptions = subscriptions.filter(phone_number__icontains=phone)
            misses = misses.filter(pickup__phone_number__icontains=phone)
        if self.series:
            return Response({
                'start_date': start, 'end_date': end,
                'pickups_by_sector': list(pickups.values('sector').annotate(count=Count('id')).order_by('sector')),
                'pickups_date_scope': 'all_time_no_pickup_timestamp',
                'missed_pickups_by_status': list(misses.values('status').annotate(count=Count('id')).order_by('status')),
                'subscriptions_by_type': list(subscriptions.values('subscription_type').annotate(count=Count('id')).order_by('subscription_type')),
            })
        return Response({'scheduled_pickups': pickups.count(),
                         'open_missed_pickups': MissedPickup.objects.filter(status__in=('pending', 'Pending')).count(),
                         'active_subscriptions': Subscription.objects.filter(active='active').count(),
                         'as_of': timezone.now(),
                         'waste_pickups_date_scope': 'all_time_no_pickup_timestamp'})


class AnalyticsSeriesView(AnalyticsView):
    series = True

    @extend_schema(responses=AnalyticsSeriesResponseSerializer, tags=['Analytics'])
    def get(self, request):
        return super().get(request)
