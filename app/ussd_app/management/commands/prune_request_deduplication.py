from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from dustbin_sensor.models import SensorIngestNonce
from ussd_app.models import UssdRequest, UssdSession


class Command(BaseCommand):
    help = 'Remove USSD response and sensor nonce records older than 24 hours.'

    def handle(self, *args, **options):
        cutoff = timezone.now() - timedelta(hours=24)
        session_cutoff = timezone.now() - timedelta(minutes=5)
        ussd_count, _ = UssdRequest.objects.filter(created_at__lt=cutoff).delete()
        nonce_count, _ = SensorIngestNonce.objects.filter(created_at__lt=cutoff).delete()
        session_count, _ = UssdSession.objects.filter(updated_at__lt=session_cutoff).delete()
        self.stdout.write(self.style.SUCCESS(f'Removed {ussd_count} USSD request rows, {nonce_count} sensor nonce rows, and {session_count} expired USSD sessions.'))
