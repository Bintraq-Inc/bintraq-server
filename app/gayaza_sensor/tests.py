from unittest.mock import Mock, patch

from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase, override_settings

from .models import WeatherCache


class RefreshWeatherTests(TestCase):
    @override_settings(OPENWEATHERMAP_API_KEY='test-key')
    def test_refresh_stores_portal_weather_shape(self):
        current = {'main': {'temp': 30, 'humidity': 40}, 'weather': [{'description': 'clear sky'}]}
        pollution = {'list': [{'main': {'aqi': 2}, 'components': {'pm2_5': 5, 'pm10': 9}}]}
        forecast = {'list': [
            {'dt': 1767000000 + n * 10800, 'main': {'temp': 25 + n, 'humidity': 50}, 'rain': {'3h': 1}} for n in range(6)
        ]}
        replies = [Mock(status_code=200, **{'json.return_value': body}) for body in (current, pollution, forecast)]
        with patch('gayaza_sensor.management.commands.refresh_weather.requests.get', side_effect=replies):
            call_command('refresh_weather', verbosity=0, stdout=Mock())
        data = WeatherCache.objects.get().data
        self.assertEqual(set(data), {'current', 'pollution', 'hourly_forecast', 'daily_forecast'})
        self.assertEqual(data['pollution'], {'aqi': 2, 'pm25': 5, 'pm10': 9})
        self.assertEqual(len(data['hourly_forecast']), 4)
        self.assertEqual(sum(day['precipitation'] for day in data['daily_forecast']), 6)


class RefreshWeatherConfigTests(SimpleTestCase):
    @override_settings(OPENWEATHERMAP_API_KEY='')
    def test_missing_key_is_reported(self):
        with self.assertRaisesMessage(CommandError, 'OPENWEATHERMAP_API_KEY'):
            call_command('refresh_weather')
