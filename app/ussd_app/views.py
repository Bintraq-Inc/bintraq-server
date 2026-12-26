from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from django.shortcuts import render
from django.db import transaction
from functools import wraps
import hashlib
from .models import DustbinApplication, WastePickup, MissedPickup, Subscription, Feedback, Message, UssdRequest, UssdSession
from .services import PICKUP_AMOUNTS, pickup_amount_for_sector, subscription_amount_for_type
from .audit import record_event
from .sms_service import SMS
from .utils import initiate_momo_payment, check_momo_payment_status
from django.utils import timezone
import datetime
from django.conf import settings

username = settings.AFRICASTALKING_USERNAME
api_key = settings.AFRICASTALKING_API_KEY

sms_service = SMS(username, api_key)

SESSION_TIMEOUT_MINUTES = 5


class PersistentSessionStore:
    """Small mapping compatible with the USSD flow, persisted across worker restarts."""
    def __init__(self):
        self.local = {}

    @staticmethod
    def decode(data):
        value = dict(data)
        timestamp = value.get('timestamp')
        if isinstance(timestamp, str):
            value['timestamp'] = datetime.datetime.fromisoformat(timestamp)
        return value

    @staticmethod
    def encode(data):
        value = dict(data)
        timestamp = value.get('timestamp')
        if hasattr(timestamp, 'isoformat'):
            value['timestamp'] = timestamp.isoformat()
        return value

    def __contains__(self, key):
        return key in self.local or UssdSession.objects.filter(session_id=key).exists()

    def __getitem__(self, key):
        if key not in self.local:
            self.local[key] = self.decode(UssdSession.objects.select_for_update().get(session_id=key).data)
        return self.local[key]

    def __setitem__(self, key, value):
        self.local[key] = value
        UssdSession.objects.update_or_create(session_id=key, defaults={'data': self.encode(value)})

    def get(self, key, default=None):
        try:
            return self[key]
        except UssdSession.DoesNotExist:
            return default

    def items(self):
        rows = {row.session_id: self.decode(row.data) for row in UssdSession.objects.all()}
        rows.update(self.local)
        return list(rows.items())

    def __delitem__(self, key):
        self.local.pop(key, None)
        UssdSession.objects.filter(session_id=key).delete()

    def pop(self, key, default=None):
        value = self.local.pop(key, None)
        if value is None:
            row = UssdSession.objects.filter(session_id=key).first()
            if row is None:
                return default
            value = self.decode(row.data)
        UssdSession.objects.filter(session_id=key).delete()
        return value

    def persist(self, key):
        if key in self.local:
            UssdSession.objects.update_or_create(session_id=key, defaults={'data': self.encode(self.local[key])})
            self.local.pop(key, None)


user_sessions = PersistentSessionStore()


def idempotent_ussd(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        session_id = request.POST.get('sessionId')
        if not session_id:
            return view(request, *args, **kwargs)
        fingerprint = '\x1f'.join((session_id, request.POST.get('phoneNumber', ''),
                                   request.POST.get('serviceCode', ''), request.POST.get('text', '').strip()))
        key = hashlib.sha256(fingerprint.encode('utf-8')).hexdigest()
        with transaction.atomic():
            record, created = UssdRequest.objects.get_or_create(request_key=key)
            if not created:
                if record.completed:
                    return HttpResponse(record.response_text, content_type='text/plain')
                return HttpResponse('END Request is being processed. Please retry.', content_type='text/plain', status=409)
            try:
                response = view(request, *args, **kwargs)
            except Exception:
                user_sessions.local.pop(session_id, None)
                raise
            user_sessions.persist(session_id)
            record.response_text = response.content.decode(response.charset or 'utf-8')
            record.completed = True
            record.save(update_fields=('response_text', 'completed'))
            return response
    return wrapped


@csrf_exempt
@require_POST
@idempotent_ussd
def ussd(request):
    session_id = request.POST.get("sessionId", None)
    service_code = request.POST.get("serviceCode", None)
    phone_number = request.POST.get("phoneNumber", None)
    text = request.POST.get("text", "").strip()
    if not session_id or len(session_id) > 128 or not phone_number or len(phone_number) > 20:
        return HttpResponse('END Invalid session or phone number.', content_type='text/plain', status=400)

    current_time = timezone.now()

    existing_session = user_sessions.get(session_id)
    if existing_session and current_time - existing_session.get('timestamp', current_time) > datetime.timedelta(minutes=SESSION_TIMEOUT_MINUTES):
        user_sessions.pop(session_id, None)

    if session_id not in user_sessions:
        user_sessions[session_id] = {'step': 0, 'phone_number': phone_number, 'timestamp': current_time}
    else:
        user_sessions[session_id]['timestamp'] = current_time

    if text == '':
        expired_sessions = [
            sid for sid, data in user_sessions.items()
            if current_time - data.get('timestamp', current_time) > datetime.timedelta(minutes=SESSION_TIMEOUT_MINUTES)
        ]
        for sid in expired_sessions:
            del user_sessions[sid]

    session = user_sessions[session_id]
    response = ""
    latest_input = text.split('*')[-1] if text else ""

    if text == '':
        response = "CON Welcome to Bintraq:\n"
        response += "1) Schedule Waste Pickup\n"
        response += "2) Report Missed Pickup\n"
        response += "3) Subscriptions\n"
        response += "4) Submit Feedback\n"
        response += "5) Apply for Dustbin\n"
        session['step'] = 1
    elif session['step'] == 1:
        options = {
            '1': 'Schedule Waste Pickup',
            '2': 'Report Missed Pickup',
            '3': 'Subscriptions',
            '4': 'Submit Feedback',
            '5': 'Apply for Dustbin'
        }
        if latest_input in options:
            if latest_input == '1':
                response = "CON Enter your name:\n"
                session['step'] = 3
            elif latest_input == '2':
                response = "CON Confirm your phone number to report a missed pickup:\n"
                response += f"{session['phone_number']}\n1) Confirm\n2) Enter a different number\n"
                session['step'] = 11
            elif latest_input == '3':
                has_approved_application = DustbinApplication.objects.filter(
                    phone_number=phone_number, status='Approved'
                ).exists()
                if has_approved_application:
                    response = "CON Choose Subscription Type:\n"
                    response += "1) Weekly @ 10,000 Ugx\n"
                    response += "2) Monthly @ 38,000 Ugx\n"
                    session['step'] = 24
                else:
                    response = "END You need an approved dustbin application to subscribe. Please apply for a dustbin first."
                    session['step'] = 0
                    user_sessions.pop(session_id, None)
            elif latest_input == '4':
                response = "CON Enter your phone number for feedback:\n"
                session['step'] = 9
            elif latest_input == '5':
                response = "CON Confirm your phone number for dustbin application:\n"
                response += f"{session['phone_number']}\n1) Confirm\n2) Enter a different number\n"
                session['step'] = 27
        else:
            response = "END Invalid option. Please try again."
            session['step'] = 0
            return HttpResponse(response, content_type="text/plain")

    elif session['step'] == 3:
        session['user_name'] = latest_input
        response = "CON Choose Sector:\n"
        for index, (sector, amount) in enumerate(PICKUP_AMOUNTS.items(), start=1):
            response += f"{index}) {sector} @ {amount:.0f}k\n"
        session['step'] = 4
    elif session['step'] == 4:
        sectors = {
            '1': 'Residential',
            '2': 'Commercial',
            '3': 'Industry',
            '4': 'Construction & Demolition',
            '5': 'Healthcare',
            '6': 'Agriculture'
        }
        if latest_input in sectors:
            session['sector'] = sectors[latest_input]
            session['pickup_amount'] = pickup_amount_for_sector(session['sector'])
            response = "CON Enter Waste Type (e.g., plastic, organic, paper):\n"
            session['step'] = 5
        else:
            response = "CON Invalid option. Please select a sector:\n"
            response += "1) Residential\n"
            response += "2) Commercial\n"
            response += "3) Industry\n"
            response += "4) Construction & Demolition\n"
            response += "5) Healthcare\n"
            response += "6) Agriculture\n"
    elif session['step'] == 5:
        session['waste_type'] = latest_input
        response = "CON Enter Address to Pick the Waste:\n"
        session['step'] = 6
    elif session['step'] == 6:
        session['address'] = latest_input
        response = "CON Select Pickup Day:\n"
        response += "1) Monday\n"
        response += "2) Tuesday\n"
        response += "3) Wednesday\n"
        response += "4) Thursday\n"
        response += "5) Friday\n"
        response += "6) Sunday\n"
        session['step'] = 7
    elif session['step'] == 7:
        days = {
            '1': 'Monday',
            '2': 'Tuesday',
            '3': 'Wednesday',
            '4': 'Thursday',
            '5': 'Friday',
            '6': 'Sunday'
        }
        if latest_input in days:
            session['pickup_day'] = days[latest_input]
            response = f"CON Pickup day set: {session['pickup_day']}\n"
            response += "Select Pickup Time:\n"
            response += "1) 8:00 AM - 10:00 AM\n"
            response += "2) 10:00 AM - 12:00 PM\n"
            response += "3) 12:00 PM - 2:00 PM\n"
            response += "4) 2:00 PM - 4:00 PM\n"
            response += "5) 4:00 PM - 6:00 PM\n"
            session['step'] = 8
        else:
            response = "CON Invalid option. Please select a pickup day:\n"
            response += "1) Monday\n"
            response += "2) Tuesday\n"
            response += "3) Wednesday\n"
            response += "4) Thursday\n"
            response += "5) Friday\n"
            response += "6) Sunday\n"
    elif session['step'] == 8:
        times = {
            '1': '8:00 AM - 10:00 AM',
            '2': '10:00 AM - 12:00 PM',
            '3': '12:00 PM - 2:00 PM',
            '4': '2:00 PM - 4:00 PM',
            '5': '4:00 PM - 6:00 PM'
        }
        if latest_input in times:
            session['pickup_time'] = times[latest_input]
            waste_pickup = WastePickup.objects.create(
                phone_number=session['phone_number'],
                user_name=session['user_name'],
                sector=session['sector'],
                waste_type=session['waste_type'],
                address=session['address'],
                pickup_day=session['pickup_day'],
                pickup_time=session['pickup_time'],
                pickup_amount=session['pickup_amount']
            )
            record_event(None, waste_pickup, 'create')
            detailed_message = (
                f"Your waste pickup request was sent successfully.\n"
                f"Details are as follows:\n"
                f"Name: {session['user_name']}\n"
                f"Sector: {session['sector'] or 'Unknown'}\n"
                f"Waste Type: {session['waste_type']}\n"
                f"Address: {session['address']}\n"
                f"Pickup day: {session['pickup_day']}\n"
                f"Pickup time: {session['pickup_time']}\n"
                f"Amount: {session['pickup_amount']} UGX\n"
                f"Thank you for using our services! Customer Care: +256787927092, +211925413115\n"
                f"Bintraq. Empowering Communities for a Cleaner Tomorrow"
            )
            sms_service.send(detailed_message, [session['phone_number']])
            response = "END Your Waste Pickup request has been submitted. Thank you for using our services!"
            user_sessions.pop(session_id, None)
        else:
            response = "CON Invalid option. Please select a pickup time:\n"
            response += "1) 8:00 AM - 10:00 AM\n"
            response += "2) 10:00 AM - 12:00 PM\n"
            response += "3) 12:00 PM - 2:00 PM\n"
            response += "4) 2:00 PM - 4:00 PM\n"
            response += "5) 4:00 PM - 6:00 PM\n"

    elif session['step'] == 9:
        session['confirm_number'] = latest_input
        response = "CON Enter your feedback (e.g., suggestions or issues):\n"
        session['step'] = 10
    elif session['step'] == 10:
        Feedback.objects.create(
            confirm_number=session['confirm_number'],
            write_feedback=latest_input
        )
        sms_message = (
            f"Thank you for your feedback!\n"
            f"We value your input and will use it to improve our services.\n"
            f"Thank you for using our services! Customer Care: +256787927092, +211925413115\n"
            f"Bintraq. Empowering Communities for a Cleaner Tomorrow"
        )
        sms_service.send(sms_message, [session['confirm_number']])
        response = "END Thank you for your feedback!"
        user_sessions.pop(session_id, None)

    elif session['step'] == 11:
        if latest_input == '1':
            session['report_phone_number'] = session['phone_number']
        elif latest_input == '2':
            response = "CON Enter the phone number associated with the pickup:\n"
            session['step'] = 12
            return HttpResponse(response, content_type="text/plain")
        else:
            response = "END Invalid option. Please try again."
            session['step'] = 0
            return HttpResponse(response, content_type="text/plain")

        response = "CON Choose Sector for Missed Pickup:\n"
        response += "1) Residential\n"
        response += "2) Commercial\n"
        response += "3) Industry\n"
        response += "4) Construction & Demolition\n"
        response += "5) Healthcare\n"
        response += "6) Agriculture\n"
        session['step'] = 13
        return HttpResponse(response, content_type="text/plain")

    elif session['step'] == 12:
        session['report_phone_number'] = latest_input
        response = "CON Choose Sector for Missed Pickup:\n"
        response += "1) Residential\n"
        response += "2) Commercial\n"
        response += "3) Industry\n"
        response += "4) Construction & Demolition\n"
        response += "5) Healthcare\n"
        response += "6) Agriculture\n"
        session['step'] = 13
        return HttpResponse(response, content_type="text/plain")

    elif session['step'] == 13:
        sectors = {
            '1': 'Residential',
            '2': 'Commercial',
            '3': 'Industry',
            '4': 'Construction & Demolition',
            '5': 'Healthcare',
            '6': 'Agriculture'
        }
        if latest_input in sectors:
            session['report_sector'] = sectors[latest_input]
            phone_number = session['report_phone_number']
            pickups = WastePickup.objects.filter(phone_number=phone_number, sector=session['report_sector']).order_by('-id')
            if pickups.exists():
                response = "CON Select a scheduled pickup to report:\n"
                for idx, pickup in enumerate(pickups[:5], 1):
                    response += f"{idx}) {pickup.waste_type} at {pickup.address} on {pickup.pickup_day}\n"
                session['step'] = 14
            else:
                response = "END No scheduled pickups found for this sector."
                session['step'] = 0
                user_sessions.pop(session_id, None)
        else:
            response = "CON Invalid option. Please select a sector:\n"
            response += "1) Residential\n"
            response += "2) Commercial\n"
            response += "3) Industry\n"
            response += "4) Construction & Demolition\n"
            response += "5) Healthcare\n"
            response += "6) Agriculture\n"
        return HttpResponse(response, content_type="text/plain")

    elif session['step'] == 14:
        try:
            pickup_idx = int(latest_input) - 1
            phone_number = session['report_phone_number']
            pickups = WastePickup.objects.filter(phone_number=phone_number, sector=session['report_sector']).order_by('-id')
            if 0 <= pickup_idx < len(pickups):
                pickup = pickups[pickup_idx]
                session['selected_pickup_id'] = pickup.id
                response = "CON Would you like to add comments? (yes/no)\n"
                session['step'] = 15
            else:
                response = "END Invalid selection. Please try again."
                session['step'] = 0
                user_sessions.pop(session_id, None)
        except ValueError:
            response = "END Invalid input. Please select a number."
            session['step'] = 0
            user_sessions.pop(session_id, None)
        return HttpResponse(response, content_type="text/plain")

    elif session['step'] == 15:
        if latest_input.lower() == 'yes':
            response = "CON Enter your comments:\n"
            session['step'] = 16
        else:
            pickup = WastePickup.objects.get(id=session['selected_pickup_id'])
            missed_report = MissedPickup(pickup=pickup, comments="", status='Pending')
            missed_report.save()
            record_event(None, missed_report, 'create')
            sms_message = (
                f"Your missed pickup report has been received.\n"
                f"We will look into it and get back to you shortly.\n"
                f"Thank you for using our services! Customer Care: +256787927092, +211925413115\n"
                f"Bintraq. Empowering Communities for a Cleaner Tomorrow"
            )
            sms_service.send(sms_message, [session['report_phone_number']])
            response = "END Thank you for reporting the missed pickup."
            user_sessions.pop(session_id, None)
        return HttpResponse(response, content_type="text/plain")

    elif session['step'] == 16:
        comments = latest_input
        pickup = WastePickup.objects.get(id=session['selected_pickup_id'])
        missed_report = MissedPickup(pickup=pickup, comments=comments, status='Pending')
        missed_report.save()
        record_event(None, missed_report, 'create')
        sms_message = (
            f"Your missed pickup report has been received.\n"
            f"Comments: {comments}\n"
            f"We will look into it and get back to you shortly.\n"
            f"Thank you for using our services! Customer Care: +256787927092, +211925413115\n"
            f"Bintraq. Empowering Communities for a Cleaner Tomorrow"
        )
        sms_service.send(sms_message, [session['report_phone_number']])
        response = "END Thank you for your comments. We will look into the missed pickup."
        user_sessions.pop(session_id, None)
        return HttpResponse(response, content_type="text/plain")

    elif session['step'] == 24:
        subscription_types = {
            '1': 'Weekly',
            '2': 'Monthly'
        }
        if latest_input in subscription_types:
            session['subscription_type'] = subscription_types[latest_input]
            session['subscription_amount'] = subscription_amount_for_type(session['subscription_type'])
            response = f"CON You selected {session['subscription_type']} subscription costing {session['subscription_amount']} UGX.\n"
            response += "1) Confirm\n"
            response += "2) Cancel\n"
            session['step'] = 25
        else:
            response = "CON Invalid option. Please select a subscription type:\n"
            response += "1) Weekly\n"
            response += "2) Monthly\n"

    elif session['step'] == 25:
        if latest_input == '1':
            response = "CON Choose Sector for Subscription:\n"
            response += "1) Residential\n"
            response += "2) Commercial\n"
            response += "3) Industry\n"
            response += "4) Construction & Demolition\n"
            response += "5) Healthcare\n"
            response += "6) Agriculture\n"
            session['step'] = 26
        else:
            response = "END Subscription cancelled."
            user_sessions.pop(session_id, None)

    elif session['step'] == 26:
        sectors = {
            '1': 'Residential',
            '2': 'Commercial',
            '3': 'Industry',
            '4': 'Construction & Demolition',
            '5': 'Healthcare',
            '6': 'Agriculture'
        }
        if latest_input in sectors:
            session['sector'] = sectors[latest_input]
            approved_application = DustbinApplication.objects.filter(
                phone_number=session['phone_number'], status='Approved'
            ).first()
            if not approved_application:
                response = "END No approved dustbin application found. Please apply and get approval first."
                session['step'] = 0
                user_sessions.pop(session_id, None)
            else:
                subscription = Subscription.objects.create(
                    phone_number=session['phone_number'],
                    subscription_type=session['subscription_type'],
                    sector=session['sector'],
                    start_date=timezone.now(),
                    amount=session['subscription_amount'],
                    dustbin_application=approved_application
                )
                record_event(None, subscription, 'create')
                detailed_message = (
                    f"You have successfully subscribed for {session['subscription_type']} plan.\n"
                    f"Sector: {session['sector'] or 'Unknown'}\n"
                    f"Amount: {session['subscription_amount']} UGX\n"
                    f"Your subscription will end on {subscription.end_date.strftime('%Y-%m-%d %H:%M:%S')}.\n"
                    f"Thank you for using our services! Customer Care: +256787927092, +211925413115\n"
                    f"Bintraq. Empowering Communities for a Cleaner Tomorrow"
                )
                sms_service.send(detailed_message, [session['phone_number']])
                response = f"END You have successfully subscribed for the {session['subscription_type']} plan. Thank you!"
                session['step'] = 0
                user_sessions.pop(session_id, None)
        else:
            response = "CON Invalid option. Please select a sector:\n"
            response += "1) Residential\n"
            response += "2) Commercial\n"
            response += "3) Industry\n"
            response += "4) Construction & Demolition\n"
            response += "5) Healthcare\n"
            response += "6) Agriculture\n"

    elif session['step'] == 27:
        if latest_input == '1':
            session['application_phone_number'] = session['phone_number']
            response = "CON Enter your name:\n"
            session['step'] = 28
        elif latest_input == '2':
            response = "CON Enter the phone number for the application:\n"
            session['step'] = 29
        else:
            response = "CON Invalid option. Please select:\n"
            response += f"{session['phone_number']}\n1) Confirm\n2) Enter a different number\n"

    elif session['step'] == 29:
        session['application_phone_number'] = latest_input
        response = "CON Enter your name:\n"
        session['step'] = 28

    elif session['step'] == 28:
        session['application_name'] = latest_input
        response = "CON Enter your location (address):\n"
        session['step'] = 30

    elif session['step'] == 30:
        session['application_location'] = latest_input
        response = "CON Choose Business Type:\n"
        response += "1) Residential\n"
        response += "2) Commercial\n"
        response += "3) Industry\n"
        response += "4) Construction & Demolition\n"
        response += "5) Healthcare\n"
        response += "6) Agriculture\n"
        session['step'] = 31

    elif session['step'] == 31:
        sectors = {
            '1': 'Residential',
            '2': 'Commercial',
            '3': 'Industry',
            '4': 'Construction & Demolition',
            '5': 'Healthcare',
            '6': 'Agriculture'
        }
        if latest_input in sectors:
            session['application_business_type'] = sectors[latest_input]
            response = "CON Enter Waste Type Generated (e.g., plastic, organic, paper):\n"
            session['step'] = 32
        else:
            response = "CON Invalid option. Please select a business type:\n"
            response += "1) Residential\n"
            response += "2) Commercial\n"
            response += "3) Industry\n"
            response += "4) Construction & Demolition\n"
            response += "5) Healthcare\n"
            response += "6) Agriculture\n"

    elif session['step'] == 32:
        session['application_waste_type'] = latest_input
        dustbin_application = DustbinApplication.objects.create(
            phone_number=session['application_phone_number'],
            name=session['application_name'],
            location=session['application_location'],
            business_type=session['application_business_type'],
            waste_type_generation=session['application_waste_type'],
            status='Pending'
        )
        record_event(None, dustbin_application, 'create')
        message_content = (
            f"New Dustbin Application:\n"
            f"Phone: {session['application_phone_number']}\n"
            f"Name: {session['application_name']}\n"
            f"Location: {session['application_location']}\n"
            f"Business Type: {session['application_business_type']}\n"
            f"Waste Type: {session['application_waste_type']}"
        )
        Message.objects.create(
            message_type='DustbinApplication',
            related_id=dustbin_application.id,
            content=message_content
        )
        sms_message = (
            f"Your dustbin installation application has been submitted.\n"
            f"Please wait 30 minutes for approval via SMS.\n"
            f"Details:\n"
            f"Name: {session['application_name']}\n"
            f"Location: {session['application_location']}\n"
            f"Business Type: {session['application_business_type']}\n"
            f"Waste Type: {session['application_waste_type']}\n"
            f"Thank you for using our services! Customer Care: +256787927092, +211925413115\n"
            f"Bintraq. Empowering Communities for a Cleaner Tomorrow"
        )
        sms_service.send(sms_message, [session['application_phone_number']])
        response = "END Your application has been submitted. Please wait 30 minutes for approval."
        user_sessions.pop(session_id, None)

    else:
        response = "END Invalid input. Please try again."
        session['step'] = 0
        user_sessions.pop(session_id, None)

    return HttpResponse(response, content_type="text/plain")
