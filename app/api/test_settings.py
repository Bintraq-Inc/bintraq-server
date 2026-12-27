"""Production settings are read at import time, so each case uses a fresh process."""
import json
import os
import subprocess
import sys
from pathlib import Path

from django.test import SimpleTestCase

SCRIPT = """
import json, django
django.setup()
from django.conf import settings
from django.test import Client
from django.urls import resolve, Resolver404
def routed(path):
    try:
        resolve(path)
        return True
    except Resolver404:
        return False
print(json.dumps({
    'engine': settings.DATABASES['default']['ENGINE'],
    'options': settings.DATABASES['default']['OPTIONS'],
    'no_cursors': settings.DATABASES['default']['DISABLE_SERVER_SIDE_CURSORS'],
    'secure': settings.SESSION_COOKIE_SECURE,
    'docs': Client().get('/api/v1/docs/', secure=True, headers={'host': 'api.example.com'}).status_code,
    'proxied': Client().get('/health/', headers={'host': 'api.example.com', 'x-forwarded-proto': 'https'}).status_code,
    'plain': Client().get('/health/', headers={'host': 'api.example.com'}).status_code,
    'viewer': routed('/schema-viewer/'),
}))
"""
PRODUCTION = {
    'DJANGO_SETTINGS_MODULE': 'app.settings', 'DJANGO_DEBUG': 'False',
    'DJANGO_SECRET_KEY': 'test-only-key', 'DJANGO_ALLOWED_HOSTS': 'api.example.com',
    'DATABASE_URL': 'postgresql://user:pass@db.invalid/bintraq', 'POSTGRES_SSLMODE': 'verify-full',
    'DJANGO_SECURE_COOKIES': 'True', 'DJANGO_SECURE_SSL_REDIRECT': 'True', 'DJANGO_BEHIND_TLS_PROXY': 'True',
}


def run(**overrides):
    return subprocess.run(
        [sys.executable, '-c', SCRIPT], cwd=Path(__file__).resolve().parent.parent, capture_output=True, text=True,
        env={**os.environ, **PRODUCTION, **overrides}, timeout=60,
    )


class ProductionSettingsTests(SimpleTestCase):
    def test_valid_production_configuration(self):
        result = run()
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout.splitlines()[-1])
        self.assertEqual(data, {
            'engine': 'django.db.backends.postgresql', 'options': {'sslmode': 'verify-full'},
            'no_cursors': False, 'secure': True, 'docs': 403, 'proxied': 200, 'plain': 301, 'viewer': False,
        })

    def test_transaction_pooler_disables_server_side_cursors(self):
        result = run(DATABASE_TRANSACTION_POOLER='True')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(json.loads(result.stdout.splitlines()[-1])['no_cursors'])

    def test_unsafe_configuration_is_refused(self):
        for name, value in (('DJANGO_SECRET_KEY', ''), ('DATABASE_URL', ''),
                            ('DATABASE_URL', 'mysql://x'), ('POSTGRES_SSLMODE', 'typo')):
            with self.subTest(name=name, value=value):
                result = run(**{name: value})
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(f'ImproperlyConfigured: {name}', result.stderr)
