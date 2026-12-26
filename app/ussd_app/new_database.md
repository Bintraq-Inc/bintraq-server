from django.db import models
from django.contrib.auth.models import User

# Choices for sector
SECTOR_CHOICES = [
    ('Residential', 'Residential'),
    ('Commercial', 'Commercial'),
    ('Industry', 'Industry'),
    ('Construction & Demolition', 'Construction & Demolition'),
    ('Healthcare', 'Healthcare'),
    ('Agriculture', 'Agriculture'),
]

# Choices for subscription status
SUBSCRIPTION_STATUS = [
    ('active', 'Active'),
    ('ended', 'Ended'),
]

# Choices for subscription type
SUBSCRIPTION_TYPE = [
    ('Weekly', 'Weekly'),
    ('Monthly', 'Monthly'),
]

class WastePickup(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True)
    phone_number = models.CharField(max_length=20)
    user_name = models.CharField(max_length=100)
    sector = models.CharField(max_length=100, choices=SECTOR_CHOICES)
    waste_type = models.CharField(max_length=100)  # Free-text input
    address = models.CharField(max_length=200)
    pickup_day = models.CharField(max_length=100)
    pickup_time = models.CharField(max_length=100)

    def __str__(self):
        return f"{self.user_name} ({self.phone_number})"

class MissedPickup(models.Model):
    pickup = models.ForeignKey(WastePickup, on_delete=models.CASCADE)
    report_time = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=100, default='pending')
    comments = models.CharField(max_length=500, null=True, blank=True)

    def __str__(self):
        return f"Missed Pickup for {self.pickup.phone_number}"

class Subscription(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True)
    phone_number = models.CharField(max_length=20)
    subscription_type = models.CharField(max_length=50, choices=SUBSCRIPTION_TYPE)
    sector = models.CharField(max_length=100, choices=SECTOR_CHOICES)
    start_date = models.DateTimeField(auto_now_add=True)
    end_date = models.DateTimeField()
    active = models.CharField(max_length=20, choices=SUBSCRIPTION_STATUS, default='active')

    def save(self, *args, **kwargs):
        # Set end_date based on subscription_type
        if not self.end_date:
            if self.subscription_type == 'Weekly':
                self.end_date = self.start_date + timezone.timedelta(weeks=1)
            elif self.subscription_type == 'Monthly':
                self.end_date = self.start_date + timezone.timedelta(days=30)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.subscription_type} subscription for {self.phone_number} (Active: {self.active})"

class Feedback(models.Model):
    confirm_number = models.CharField(max_length=20)
    write_feedback = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Feedback from {self.confirm_number}"