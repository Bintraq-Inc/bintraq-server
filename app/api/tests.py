import json
from django.contrib.auth.models import Group, User
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from dustbin_sensor.models import BinStatus
from ussd_app.models import AuditEvent, DustbinApplication, Message, MissedPickup, UssdRequest, UssdSession, WastePickup
from ussd_app.views import PersistentSessionStore


class StaffApiTests(TestCase):
    def setUp(self):
        self.operator = User.objects.create_user('operator', password='test-password', is_staff=True)
        operators, _ = Group.objects.get_or_create(name='operators')
        self.operator.groups.add(operators)
        self.client = APIClient()
        self.client.force_authenticate(self.operator)

    def test_pickup_api_create_uses_existing_pricing_and_audits(self):
        response = self.client.post('/api/v1/waste-pickups/', {
            'phone': '+211912345678',
            'name': 'Test Resident',
            'sector': 'Residential',
            'waste_type': 'General',
            'address': 'Juba',
            'pickup_day': 'Monday',
            'pickup_time': 'Morning',
        }, format='json')

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data['pickup_amount'], '13000.00')
        self.assertEqual(response.data['currency'], 'UGX')
        self.assertEqual(response.data['phone'], '+211912345678')
        self.assertTrue(AuditEvent.objects.filter(action='create', model_label='ussd_app.wastepickup').exists())

    def test_missed_pickup_transition_records_actor_and_previous_value(self):
        pickup = WastePickup.objects.create(
            phone_number='+211912345678', user_name='Resident', sector='Residential',
            waste_type='General', address='Juba', pickup_day='Monday', pickup_time='Morning',
        )
        missed = MissedPickup.objects.create(pickup=pickup, status='Pending')

        response = self.client.post(f'/api/v1/missed-pickups/{missed.pk}/transition/', {
            'status': 'Resolved', 'reason': 'Collected by crew',
        }, format='json')

        self.assertEqual(response.status_code, 200)
        missed.refresh_from_db()
        event = AuditEvent.objects.get(model_label='ussd_app.missedpickup', object_id=str(missed.pk))
        self.assertEqual(missed.status, 'Resolved')
        self.assertEqual(event.actor, self.operator)
        self.assertEqual(event.before['status'], 'Pending')
        self.assertEqual(event.after['status'], 'Resolved')
        self.assertEqual(event.reason, 'Collected by crew')

    def test_portal_contract_for_lists_and_status_patch(self):
        pickup = WastePickup.objects.create(
            phone_number='+211912345678', user_name='Resident', sector='Residential',
            waste_type='General', address='Juba', pickup_day='Monday', pickup_time='Morning',
        )
        missed = MissedPickup.objects.create(pickup=pickup, status='pending')
        response = self.client.get('/api/v1/missed-pickups/?status=pending')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['results'][0]['phone'], '+211912345678')
        self.assertEqual(response.data['results'][0]['status'], 'pending')
        patched = self.client.patch(f'/api/v1/missed-pickups/{missed.pk}/', {'status': 'resolved'}, format='json')
        self.assertEqual(patched.status_code, 200)
        self.assertEqual(patched.data['status_display'], 'Resolved')

        overview = self.client.get('/api/v1/analytics/overview/')
        self.assertEqual(overview.status_code, 200)
        self.assertEqual(overview.data['scheduled_pickups'], 1)
        self.assertIn('as_of', overview.data)

    def test_subscription_can_be_reactivated_through_portal_patch(self):
        from ussd_app.models import Subscription
        from django.utils import timezone
        from datetime import timedelta
        sub = Subscription.objects.create(
            phone_number='+211912345678', subscription_type='Weekly',
            end_date=timezone.now() + timedelta(days=7), active='ended', amount='10000.00',
        )
        response = self.client.patch(f'/api/v1/subscriptions/{sub.pk}/', {'active': 'active'}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['phone'], '+211912345678')
        sub.refresh_from_db()
        self.assertEqual(sub.active, 'active')
        self.assertGreater(sub.end_date, timezone.now())

    def test_auth_me_returns_portal_role_contract(self):
        response = self.client.get('/api/v1/auth/me/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['role'], 'operator')
        self.assertIn('records.edit', response.data['permissions'])

    def test_operator_cannot_delete_records(self):
        pickup = WastePickup.objects.create(
            phone_number='+211912345678', user_name='Resident', sector='Residential',
            waste_type='General', address='Juba', pickup_day='Monday', pickup_time='Morning',
        )
        response = self.client.delete(f'/api/v1/waste-pickups/{pickup.pk}/')
        self.assertEqual(response.status_code, 403)
        self.assertTrue(WastePickup.objects.filter(pk=pickup.pk).exists())

    def test_application_transition_and_message_inbox_contract(self):
        application = DustbinApplication.objects.create(
            phone_number='+211912345678', name='Resident', location='Juba',
            business_type='Residential', waste_type_generation='General',
        )
        transition = self.client.patch(
            f'/api/v1/dustbin-applications/{application.pk}/',
            {'status': 'Approved'}, format='json',
        )
        self.assertEqual(transition.status_code, 200)
        self.assertEqual(transition.data['phone'], '+211912345678')
        self.assertEqual(transition.data['status'], 'Approved')

        pickup = WastePickup.objects.create(
            phone_number='+211912345678', user_name='Resident', sector='Residential',
            waste_type='General', address='Juba', pickup_day='Monday', pickup_time='Morning',
        )
        Message.objects.create(message_type='WastePickup', related_id=pickup.pk, content='Scheduled')
        inbox = self.client.get('/api/v1/messages/?message_type=scheduled&phone=%2B211912345678')
        self.assertEqual(inbox.status_code, 200)
        self.assertEqual(inbox.data['results'][0]['message_type'], 'scheduled')
        self.assertEqual(inbox.data['results'][0]['phone'], '+211912345678')

    def test_bin_status_csv_report_matches_portal_route(self):
        BinStatus.objects.create(device_id='sensor-01', location='Juba Central', distance=10, status='HALF')
        response = self.client.get('/api/v1/reports/bin-status/?format=csv')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.streaming)
        self.assertEqual(response['Content-Type'], 'text/csv; charset=utf-8')
        report = ''.join(chunk.decode() if isinstance(chunk, bytes) else chunk for chunk in response.streaming_content)
        self.assertIn('Juba Central', report)

    def test_staff_list_is_paginated_and_date_filter_is_validated(self):
        response = self.client.get('/api/v1/waste-pickups/')
        self.assertEqual(response.status_code, 200)
        self.assertIn('results', response.data)
        invalid_date = self.client.get('/api/v1/missed-pickups/?start_date=not-a-date')
        self.assertEqual(invalid_date.status_code, 400)
        self.assertEqual(invalid_date.json(), {'start_date': ['Use ISO date format YYYY-MM-DD.']})

    def test_invalid_status_filter_and_phone_are_rejected(self):
        self.assertEqual(self.client.get('/api/v1/missed-pickups/?status=bogus').status_code, 400)
        self.assertEqual(self.client.get('/api/v1/reports/subscriptions/?status=bogus').status_code, 400)
        response = self.client.post('/api/v1/waste-pickups/', {
            'phone': 'abc', 'name': 'X', 'sector': 'Residential', 'waste_type': 'General',
            'address': 'Juba', 'pickup_day': 'Monday', 'pickup_time': 'Morning',
        }, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('phone', response.json())
    def test_login_requires_csrf_token(self):
        client = APIClient(enforce_csrf_checks=True)
        csrf = client.get('/api/v1/auth/csrf/')
        token = csrf.data['csrfToken']
        denied = client.post('/api/v1/auth/login/', {'username': 'operator', 'password': 'test-password'}, format='json')
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(denied.json()['code'], 'csrf_failed')
        accepted = client.post('/api/v1/auth/login/', {'username': 'operator', 'password': 'test-password'}, format='json', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(accepted.status_code, 200)


class IntegrationProtectionTests(TestCase):
    @override_settings(SENSOR_DEVICE_TOKENS={'sensor-01': 'secret-token'}, SENSOR_RATE_PER_MINUTE=60)
    def test_sensor_ingest_rejects_replay(self):
        client = APIClient()
        body = {
            'location': 'Juba Central',
            'distance': 12.5,
            'status': 'HALF',
            'timestamp': timezone.now().isoformat(),
        }
        headers = {
            'HTTP_X_DEVICE_ID': 'sensor-01',
            'HTTP_X_DEVICE_TOKEN': 'secret-token',
            'HTTP_X_DEVICE_NONCE': 'nonce-0001',
        }
        first = client.post('/devices/bin-status/', json.dumps(body), content_type='application/json', **headers)
        replay = client.post('/devices/bin-status/', json.dumps(body), content_type='application/json', **headers)

        self.assertEqual(first.status_code, 200)
        self.assertEqual(replay.status_code, 409)
        self.assertEqual(BinStatus.objects.filter(device_id='sensor-01').count(), 1)

    def test_ussd_retry_returns_cached_result_and_persists_flow_state(self):
        client = APIClient()
        payload = {'sessionId': 'gateway-session-1', 'serviceCode': '*123#', 'phoneNumber': '+211912345678', 'text': ''}
        first = client.post('/ussd', payload)
        retry = client.post('/ussd', payload)

        self.assertEqual(first.status_code, 200)
        self.assertEqual(retry.content, first.content)
        self.assertEqual(UssdRequest.objects.count(), 1)
        self.assertTrue(UssdSession.objects.filter(session_id='gateway-session-1').exists())
        persisted = PersistentSessionStore()['gateway-session-1']
        self.assertEqual(persisted['step'], 1)
