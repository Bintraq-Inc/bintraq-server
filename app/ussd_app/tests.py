import json
import tempfile
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth.models import Group, Permission, User
from django.core.management import call_command
from django.test import TestCase
from rest_framework.test import APIClient

from .models import DustbinApplication, Message, MissedPickup, Subscription, WastePickup

PHONE = '+211912345678'


def make_pickup():
    return WastePickup.objects.create(
        phone_number=PHONE, user_name='Resident', sector='Residential',
        waste_type='General', address='Juba', pickup_day='Monday', pickup_time='Morning',
    )


@patch('ussd_app.views.sms_service')
class UssdMessageTests(TestCase):
    """Walk complete USSD flows; each must leave exactly one inbox message."""

    def dial(self, *inputs):
        for step in range(len(inputs) + 1):
            response = self.client.post('/ussd', {
                'sessionId': 'flow', 'serviceCode': '*123#', 'phoneNumber': PHONE, 'text': '*'.join(inputs[:step]),
            })
            self.assertEqual(response.status_code, 200)
        self.assertTrue(response.content.startswith(b'END'), response.content)

    def finish(self, step, answer, **data):
        from .views import user_sessions
        from django.utils import timezone
        user_sessions['flow'] = {'step': step, 'phone_number': PHONE, 'timestamp': timezone.now(), **data}
        user_sessions.persist('flow')
        response = self.client.post('/ussd', {
            'sessionId': 'flow', 'serviceCode': '*123#', 'phoneNumber': PHONE, 'text': answer,
        })
        self.assertTrue(response.content.startswith(b'END'), response.content)

    def test_pickup(self, sms):
        self.finish(8, '1', user_name='Resident', sector='Residential', waste_type='General',
                    address='Juba', pickup_day='Monday', pickup_amount='13000.00')
        message = Message.objects.get()
        self.assertEqual(message.related_id, WastePickup.objects.get().pk)
        self.assertIn('Address: Juba', message.content)
        sms.send.assert_called_once()

    def test_missed_pickup_without_comments(self, sms):
        pickup = make_pickup()
        Message.objects.all().delete()
        self.finish(15, 'no', selected_pickup_id=pickup.pk, report_phone_number=PHONE)
        self.assertNotIn('Comments', Message.objects.get().content)

    def test_missed_pickup_with_comments(self, sms):
        pickup = make_pickup()
        Message.objects.all().delete()
        self.finish(16, 'Truck never came', selected_pickup_id=pickup.pk, report_phone_number=PHONE)
        self.assertIn('Comments: Truck never came', Message.objects.get().content)

    def test_subscription(self, sms):
        DustbinApplication.objects.create(
            phone_number=PHONE, name='Resident', location='Juba', business_type='Residential',
            waste_type_generation='General', status='Approved',
        )
        self.finish(26, '1', subscription_type='Weekly', subscription_amount='10000.00')
        self.assertIn('New Subscription', Message.objects.get().content)

    def test_dustbin_application(self, sms):
        self.dial('5', '1', 'Resident', 'Juba', '1', 'General')
        self.assertEqual(Message.objects.get().message_type, 'DustbinApplication')


class MessageSignalTests(TestCase):
    def setUp(self):
        self.api = APIClient()
        self.api.force_authenticate(User.objects.create_superuser('admin', password='test-password'))

    def test_api_pickup_creates_one_message(self):
        response = self.api.post('/api/v1/waste-pickups/', {
            'phone': PHONE, 'name': 'Resident', 'sector': 'Residential', 'waste_type': 'General',
            'address': 'Juba', 'pickup_day': 'Monday', 'pickup_time': 'Morning',
        }, format='json')
        self.assertEqual(response.status_code, 201)
        self.assertEqual(Message.objects.count(), 1)

    def test_subscription_messages_follow_status_changes_only(self):
        subscription = Subscription.objects.create(phone_number=PHONE, subscription_type='Weekly')
        Message.objects.all().delete()
        subscription.save()
        self.assertFalse(Message.objects.exists())
        for status in ('ended', 'active'):
            Message.objects.all().delete()
            response = self.api.patch(f'/api/v1/subscriptions/{subscription.pk}/', {'active': status}, format='json')
            self.assertEqual(response.status_code, 200)
            self.assertTrue(Message.objects.get().content.endswith(f'is now {status}'))

    def test_loaddata_does_not_create_messages(self):
        MissedPickup.objects.create(pickup=make_pickup())
        Subscription.objects.create(phone_number=PHONE, subscription_type='Weekly')
        before = Message.objects.count()
        with tempfile.TemporaryDirectory() as folder:
            fixture = str(Path(folder) / 'data.json')
            call_command('dumpdata', 'ussd_app', output=fixture, verbosity=0)
            self.assertTrue(json.loads(Path(fixture).read_text(encoding='utf-8')))
            for model in (Message, MissedPickup, Subscription, WastePickup):
                model.objects.all().delete()
            call_command('loaddata', fixture, verbosity=0)
        self.assertEqual(Message.objects.count(), before)


class PortalMessageContractTests(TestCase):
    def test_me_permission_matches_mark_read_access(self):
        call_command('setup_api_roles', stdout=StringIO())
        message = Message.objects.create(message_type='WastePickup', related_id=1, content='Test')
        cases = {'read_only': False, 'cashiers': False, 'operators': True, 'administrators': True,
                 'direct permission': True, 'superuser': True}
        for role, allowed in cases.items():
            with self.subTest(role=role):
                user = User.objects.create_user(role, is_staff=True, is_superuser=role == 'superuser')
                if role == 'direct permission':
                    user.user_permissions.add(Permission.objects.get(codename='change_message'))
                elif role != 'superuser':
                    user.groups.add(Group.objects.get(name=role))
                client = APIClient()
                client.force_authenticate(user)
                permissions = client.get('/api/v1/auth/me/').data['permissions']
                self.assertEqual('messages.mark_read' in permissions, allowed)
                response = client.post(f'/api/v1/messages/{message.pk}/mark-read/')
                self.assertEqual(response.status_code, 200 if allowed else 403)
                if role == 'cashiers':
                    self.assertIn('records.edit', permissions)

    def test_dustbin_application_filter_accepts_response_value(self):
        Message.objects.create(message_type='DustbinApplication', related_id=1, content='Test')
        client = APIClient()
        client.force_authenticate(User.objects.create_user('reader', is_staff=True))
        for value in ('dustbinapplication', 'DustbinApplication'):
            response = client.get('/api/v1/messages/', {'message_type': value})
            self.assertEqual([row['message_type'] for row in response.data['results']], ['dustbinapplication'])

    def test_csrf_token_from_response_body_works_and_rotates_on_login(self):
        User.objects.create_user('operator', password='test-password', is_superuser=True, is_staff=True)
        message = Message.objects.create(message_type='WastePickup', related_id=1, content='Test')
        client = APIClient(enforce_csrf_checks=True)

        def token():
            return client.get('/api/v1/auth/csrf/').data['csrfToken']

        before = token()
        self.assertFalse(client.cookies['csrftoken']['httponly'])
        login = client.post('/api/v1/auth/login/', {'username': 'operator', 'password': 'test-password'},
                            format='json', HTTP_X_CSRFTOKEN=before)
        self.assertEqual(login.status_code, 200)
        url = f'/api/v1/messages/{message.pk}/mark-read/'
        self.assertEqual(client.post(url, HTTP_X_CSRFTOKEN=before).status_code, 403)
        self.assertEqual(client.post(url, HTTP_X_CSRFTOKEN=token()).status_code, 200)

    def test_phone_filter_matches_text_as_stored(self):
        make_pickup()
        client = APIClient()
        client.force_authenticate(User.objects.create_user('reader', is_staff=True))
        for phone, count in ((PHONE, 1), ('912345', 1), ('+211 912 345 678', 0)):
            self.assertEqual(client.get('/api/v1/messages/', {'phone': phone}).data['count'], count)
        self.assertEqual(client.get(f'/api/v1/messages/?phone={PHONE}').data['count'], 0)
