
from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone
from .services import pickup_amount_for_sector, subscription_amount_for_type, subscription_end_date_for_type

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

# Choices for missed pickup status
MISSED_PICKUP_STATUS = [
    ('Pending', 'Pending'),
    ('Resolved', 'Resolved'),
]

class WastePickup(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True)
    phone_number = models.CharField(max_length=20)
    user_name = models.CharField(max_length=100,)
    sector = models.CharField(max_length=100, choices=SECTOR_CHOICES)
    waste_type = models.CharField(max_length=100)  # Free-text input
    address = models.CharField(max_length=200)
    pickup_day = models.CharField(max_length=100)
    pickup_time = models.CharField(max_length=100)
    pickup_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)  # New field

    def save(self, *args, **kwargs):
        # Set pickup_amount based on sector if not already set
        if not self.pk:  # Only for new instances
            self.pickup_amount = pickup_amount_for_sector(self.sector)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.user_name} ({self.phone_number})"
    
    
class MissedPickup(models.Model):
    pickup = models.ForeignKey(WastePickup, on_delete=models.CASCADE)
    report_time = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=50, default='pending', choices=MISSED_PICKUP_STATUS)
    comments = models.CharField(max_length=500, null=True, blank=True)

    def __str__(self):
        return f"Missed Pickup for {self.pickup.phone_number}"
    
    
    
# Choices for dustbin application status
DUSTBIN_APPLICATION_STATUS = [
    ('Pending', 'Pending'),
    ('Approved', 'Approved'),
    ('Rejected', 'Rejected'),
]

class DustbinApplication(models.Model):
    phone_number = models.CharField(max_length=20)
    name = models.CharField(max_length=100)
    location = models.CharField(max_length=200)  # Same as address
    business_type = models.CharField(max_length=100, choices=SECTOR_CHOICES)
    waste_type_generation = models.CharField(max_length=100)  # Free-text input
    status = models.CharField(max_length=20, choices=DUSTBIN_APPLICATION_STATUS, default='Pending')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Dustbin Application for {self.name} ({self.phone_number}) - {self.status}"
    
    
    
class Subscription(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True)
    phone_number = models.CharField(max_length=20)
    subscription_type = models.CharField(max_length=50, choices=SUBSCRIPTION_TYPE)
    sector = models.CharField(max_length=100, choices=SECTOR_CHOICES, null=True, blank=True)
    start_date = models.DateTimeField(auto_now_add=True)
    end_date = models.DateTimeField()
    active = models.CharField(max_length=20, choices=SUBSCRIPTION_STATUS, default='active')
    amount = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)  # New field
    dustbin_application = models.ForeignKey(DustbinApplication, on_delete=models.SET_NULL, null=True, blank=True)

    def save(self, *args, **kwargs):
        # Ensure start_date is set
        if not self.start_date:
            self.start_date = timezone.now()
        # Set end_date and amount based on subscription_type if not already set
        if not self.pk:  # Only set for new instances
            amount = subscription_amount_for_type(self.subscription_type)
            end_date = subscription_end_date_for_type(self.subscription_type, self.start_date)
            if end_date is not None:
                self.end_date = end_date
            if amount is not None:
                self.amount = amount
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.subscription_type} subscription for {self.phone_number} (Active: {self.active})"

class Feedback(models.Model):
    confirm_number = models.CharField(max_length=20)
    write_feedback = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Feedback from {self.confirm_number}"

class Message(models.Model):
    MESSAGE_TYPES = [
        ('WastePickup', 'Scheduled Waste Pickup'),
        ('MissedPickup', 'Missed Pickup Report'),
        ('Subscription', 'Subscription'),
    ]
    message_type = models.CharField(max_length=50, choices=MESSAGE_TYPES)
    related_id = models.PositiveIntegerField()  # ID of related WastePickup, MissedPickup, or Subscription
    content = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    is_read = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.message_type} message at {self.created_at}"


class AuditEvent(models.Model):
    ACTIONS = [(value, value.replace('_', ' ').title()) for value in
               ('create', 'update', 'delete', 'status_change', 'mark_read')]
    actor = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='bintraq_audit_events')
    model_label = models.CharField(max_length=100)
    object_id = models.CharField(max_length=64)
    action = models.CharField(max_length=32, choices=ACTIONS)
    before = models.JSONField(default=dict, blank=True)
    after = models.JSONField(default=dict, blank=True)
    reason = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ('-created_at',)

    def __str__(self):
        return f'{self.action} {self.model_label}#{self.object_id}'


class UssdRequest(models.Model):
    request_key = models.CharField(max_length=64, unique=True)
    response_text = models.TextField(blank=True)
    completed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ('-created_at',)


class UssdSession(models.Model):
    session_id = models.CharField(max_length=128, primary_key=True)
    data = models.JSONField(default=dict)
    updated_at = models.DateTimeField(auto_now=True, db_index=True)
    
    


""" To be implemented 



class DustbinDevice(models.Model):
    application = models.OneToOneField(DustbinApplication, on_delete=models.CASCADE)
    device_id = models.CharField(max_length=100, unique=True)
    sim_number = models.CharField(max_length=20)
    sensor_status = models.CharField(max_length=50, default="active")
    waste_level = models.IntegerField(default=0)  # In percentage (0-100)
    last_reported = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Device for {self.application.name} - {self.device_id}"



"""
