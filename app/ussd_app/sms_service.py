from __future__ import print_function
import logging

import africastalking

logger = logging.getLogger(__name__)

class SMS:
    def __init__(self, username, api_key):
        self.username = username
        self.api_key = api_key
        africastalking.initialize(self.username, self.api_key)
        self.sms = africastalking.SMS

    def send(self, message, recipients):
        if not self.api_key:
            return None
        try:
            response = self.sms.send(message, recipients)
            return response
        except Exception as exc:
            # Type only: provider errors can contain phone numbers.
            logger.error('SMS send failed: %s', type(exc).__name__)
            return None
