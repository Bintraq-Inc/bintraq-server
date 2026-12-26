from django.db import models

# Create your models here.


STATUS_CHOICES = [
    ('EMPTY', 'Empty'),
    ('HALF', 'Half Full'),
    ('FULL', 'Full'),
]
class BinStatus(models.Model):
    device_id = models.CharField(max_length=100, blank=True, default='', db_index=True)
    location = models.CharField(max_length=100)
    distance = models.FloatField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='EMPTY')
    timestamp = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.location} - {self.status} at {self.timestamp}"


class SensorIngestNonce(models.Model):
    nonce = models.CharField(max_length=128, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=['created_at'], name='ds_nonce_created_idx')]
