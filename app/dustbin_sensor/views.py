from django.shortcuts import render

# Create your views here.
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.conf import settings
from django.db import transaction, IntegrityError
from django.utils import timezone
from datetime import datetime as datetime_class, timedelta, timezone as datetime_timezone
import hmac
from .models import BinStatus
from .models import SensorIngestNonce
import json

@csrf_exempt
def receive_bin_status(request):
    if request.method == 'POST':
        try:
            if len(request.body) > 8192:
                return JsonResponse({'error': 'Sensor payload exceeds 8 KB'}, status=413)
            data = json.loads(request.body)
            if not isinstance(data, dict):
                return JsonResponse({'error': 'Sensor payload must be a JSON object'}, status=400)
            device_id = request.headers.get('X-Device-ID', '').strip()
            if not device_id or len(device_id) > 100:
                return JsonResponse({'error': 'A valid X-Device-ID header is required'}, status=400)
            token = request.headers.get('X-Device-Token', '')
            configured_token = settings.SENSOR_DEVICE_TOKENS.get(device_id)
            if not settings.SENSOR_DEVICE_TOKENS:
                return JsonResponse({'error': 'Sensor ingestion is not configured'}, status=503)
            if not configured_token:
                return JsonResponse({'error': 'Unknown device'}, status=401)
            if not isinstance(configured_token, str) or not configured_token or not hmac.compare_digest(token, configured_token):
                return JsonResponse({'error': 'Invalid device credential'}, status=401)
            sent_at = data.get('timestamp')
            nonce = request.headers.get('X-Device-Nonce', '')
            if not nonce or len(nonce) > 128:
                return JsonResponse({'error': 'A valid X-Device-Nonce header is required'}, status=400)
            try:
                parsed_at = datetime_class.fromisoformat(sent_at.replace('Z', '+00:00'))
                if timezone.is_naive(parsed_at):
                    parsed_at = timezone.make_aware(parsed_at, timezone=datetime_timezone.utc)
            except (AttributeError, TypeError, ValueError):
                return JsonResponse({'error': 'A valid ISO-8601 timestamp is required'}, status=400)
            if abs(timezone.now() - parsed_at) > timedelta(minutes=5):
                return JsonResponse({'error': 'Timestamp outside the allowed window'}, status=400)
            location = data.get('location')
            distance = data.get('distance')
            status = data.get('status')
            if not isinstance(location, str) or not location.strip() or len(location) > 100:
                return JsonResponse({'error': 'Location must be a non-empty string of at most 100 characters'}, status=400)
            if isinstance(distance, bool) or not isinstance(distance, (int, float)) or not 0 <= distance <= 100000:
                return JsonResponse({'error': 'Distance must be a number between 0 and 100000'}, status=400)
            if status not in ['EMPTY', 'HALF', 'FULL']:
                return JsonResponse({'error': 'Invalid status'}, status=400)
            if BinStatus.objects.filter(device_id=device_id, timestamp__gte=timezone.now() - timedelta(minutes=1)).count() >= settings.SENSOR_RATE_PER_MINUTE:
                return JsonResponse({'error': 'Device request rate exceeded'}, status=429)
            with transaction.atomic():
                SensorIngestNonce.objects.create(nonce=nonce)
                BinStatus.objects.create(device_id=device_id, location=location.strip(), distance=distance, status=status)
            return JsonResponse({'message': 'Bin status received successfully'})
        except IntegrityError:
            return JsonResponse({'error': 'Duplicate sensor request'}, status=409)
        except Exception as e:
            return JsonResponse({'error': 'Invalid sensor payload'}, status=400)
    return JsonResponse({'error': 'Invalid request method'}, status=405)
