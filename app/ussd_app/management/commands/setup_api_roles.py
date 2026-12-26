from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.core.management.base import BaseCommand

from dustbin_sensor.models import BinStatus
from gayaza_sensor.models import Dustbin
from ussd_app.models import AuditEvent, DustbinApplication, Feedback, Message, MissedPickup, Subscription, WastePickup


class Command(BaseCommand):
    help = 'Create Bintraq API role groups and assign their model permissions.'

    def handle(self, *args, **options):
        models = (WastePickup, MissedPickup, Subscription, DustbinApplication, Feedback, Message, Dustbin, BinStatus)
        # administrators = Super Admin, cashiers = Cashier (subscriptions/payments), operators = Normal staff
        for group_name in ('read_only', 'operators', 'cashiers', 'administrators'):
            group, _ = Group.objects.get_or_create(name=group_name)
            permissions = []
            for model in models:
                content_type = ContentType.objects.get_for_model(model)
                is_billing = model is Subscription
                if group_name == 'read_only':
                    actions = ('view',)
                elif group_name == 'operators':
                    actions = ('view', 'add', 'change')
                elif group_name == 'cashiers':
                    actions = ('view', 'add', 'change') if is_billing else ('view',)
                else:
                    actions = ('view', 'add', 'change', 'delete')
                codenames = [f'{action}_{model._meta.model_name}' for action in actions]
                permissions.extend(Permission.objects.filter(content_type=content_type, codename__in=codenames))
            if group_name == 'administrators':
                content_type = ContentType.objects.get_for_model(AuditEvent)
                permissions.extend(Permission.objects.filter(content_type=content_type, codename='view_auditevent'))
            group.permissions.set(permissions)
            self.stdout.write(self.style.SUCCESS(f'Configured {group_name}'))
