"""Create one inbox message per event, whichever channel (USSD, API, admin) caused it."""
from django.conf import settings
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from .models import Message, MissedPickup, Subscription, WastePickup

# raw=True means loaddata is restoring rows, whose messages are already in the fixture.


@receiver(post_save, sender=WastePickup)
def create_pickup_message(sender, instance, created, raw=False, **kwargs):
    if raw or not created:
        return
    Message.objects.create(
        message_type='WastePickup',
        related_id=instance.pk,
        content=(
            f"New Scheduled Waste Pickup:\n"
            f"Name: {instance.user_name}\n"
            f"Phone: {instance.phone_number}\n"
            f"Sector: {instance.sector}\n"
            f"Waste Type: {instance.waste_type}\n"
            f"Address: {instance.address}\n"
            f"Pickup Day: {instance.pickup_day}\n"
            f"Pickup Time: {instance.pickup_time}\n"
            f"Amount: {instance.pickup_amount} {settings.CURRENCY_CODE}"
        ),
    )


@receiver(post_save, sender=MissedPickup)
def create_missed_pickup_message(sender, instance, created, raw=False, **kwargs):
    if raw or not created:
        return
    pickup = instance.pickup
    content = (
        f"New Missed Pickup Report:\n"
        f"Phone: {pickup.phone_number}\n"
        f"Sector: {pickup.sector}\n"
        f"Waste Type: {pickup.waste_type}\n"
        f"Address: {pickup.address}\n"
        f"Pickup Day: {pickup.pickup_day}"
    )
    if instance.comments:
        content += f"\nComments: {instance.comments}"
    Message.objects.create(message_type='MissedPickup', related_id=instance.pk, content=content)


@receiver(pre_save, sender=Subscription)
def remember_subscription_status(sender, instance, raw=False, **kwargs):
    instance._previous_active = None
    if not raw and instance.pk:
        instance._previous_active = Subscription.objects.filter(pk=instance.pk).values_list('active', flat=True).first()


@receiver(post_save, sender=Subscription)
def create_subscription_message(sender, instance, created, raw=False, **kwargs):
    if raw:
        return
    if created:
        content = (
            f"New Subscription:\n"
            f"Phone: {instance.phone_number}\n"
            f"Type: {instance.subscription_type}\n"
            f"Sector: {instance.sector or 'Unknown'}\n"
            f"Amount: {instance.amount} {settings.CURRENCY_CODE}\n"
            f"End Date: {instance.end_date.strftime('%Y-%m-%d %H:%M:%S')}"
        )
    elif instance.active != instance._previous_active:
        content = f"{instance.subscription_type} subscription for {instance.phone_number} is now {instance.active}"
    else:
        return
    Message.objects.create(message_type='Subscription', related_id=instance.pk, content=content)
