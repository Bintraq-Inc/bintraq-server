import requests
from django.conf import settings
import uuid

def get_momo_access_token():
    if not settings.MTN_MOMO_PRIMARY_KEY:
        return None
    url = f"https://sandbox.momodeveloper.mtn.com/collection/token/" if settings.MTN_MOMO_ENVIRONMENT == 'sandbox' else f"https://momodeveloper.mtn.com/collection/token/"
    headers = {
        'Ocp-Apim-Subscription-Key': settings.MTN_MOMO_PRIMARY_KEY,
    }
    try:
        response = requests.post(url, headers=headers, timeout=(3, 10))
    except requests.RequestException:
        return None
    if response.status_code == 200:
        return response.json().get('access_token')
    return None

def initiate_momo_payment(phone_number, amount, external_id):
    access_token = get_momo_access_token()
    if not access_token:
        return None

    url = f"https://sandbox.momodeveloper.mtn.com/collection/v1_0/requesttopay/" if settings.MTN_MOMO_ENVIRONMENT == 'sandbox' else f"https://momodeveloper.mtn.com/collection/v1_0/requesttopay/"
    headers = {
        'Authorization': f'Bearer {access_token}',
        'X-Reference-Id': str(uuid.uuid4()),
        'X-Target-Environment': settings.MTN_MOMO_ENVIRONMENT,
        'Ocp-Apim-Subscription-Key': settings.MTN_MOMO_PRIMARY_KEY,
        'Content-Type': 'application/json'
    }
    payload = {
        'amount': str(amount),
        'currency': settings.MOMO_CURRENCY,
        'externalId': external_id,
        'payer': {
            'partyIdType': 'MSISDN',
            'partyId': phone_number
        },
        'payerMessage': 'Payment for waste pickup',
        'payeeNote': 'Thank you for using our service'
    }
    try:
        response = requests.post(url, headers=headers, json=payload, timeout=(3, 10))
    except requests.RequestException:
        return None
    if response.status_code == 202:
        return headers['X-Reference-Id']
    return None

def check_momo_payment_status(reference_id):
    access_token = get_momo_access_token()
    if not access_token:
        return None

    url = f"https://sandbox.momodeveloper.mtn.com/collection/v1_0/requesttopay/{reference_id}" if settings.MTN_MOMO_ENVIRONMENT == 'sandbox' else f"https://momodeveloper.mtn.com/collection/v1_0/requesttopay/{reference_id}"
    headers = {
        'Authorization': f'Bearer {access_token}',
        'X-Target-Environment': settings.MTN_MOMO_ENVIRONMENT,
        'Ocp-Apim-Subscription-Key': settings.MTN_MOMO_PRIMARY_KEY
    }
    try:
        response = requests.get(url, headers=headers, timeout=(3, 10))
    except requests.RequestException:
        return None
    if response.status_code == 200:
        return response.json().get('status')
    return None
