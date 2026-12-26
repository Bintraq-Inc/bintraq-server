from datetime import datetime

import requests
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from gayaza_sensor.models import WeatherCache

BASE_URL = 'https://api.openweathermap.org/data/2.5'


class Command(BaseCommand):
    help = 'Refresh the weather and air quality cache served by /api/v1/environment/current/.'

    def add_arguments(self, parser):
        # Defaults are the coordinates used by the retired HTML dashboard.
        parser.add_argument('--lat', type=float, default=0.4528368)
        parser.add_argument('--lon', type=float, default=32.6136146)

    def fetch(self, path, lat, lon):
        try:
            response = requests.get(
                f'{BASE_URL}/{path}',
                params={'lat': lat, 'lon': lon, 'units': 'metric', 'appid': settings.OPENWEATHERMAP_API_KEY},
                timeout=(3, 10),
            )
        except requests.RequestException as exc:
            # The exception text contains the URL, which includes the API key.
            raise CommandError(f'Weather request failed ({path}): {type(exc).__name__}') from None
        if response.status_code != 200:
            raise CommandError(f'Weather request failed ({path}): HTTP {response.status_code}')
        return response.json()

    def handle(self, *args, lat, lon, **options):
        if not settings.OPENWEATHERMAP_API_KEY:
            raise CommandError('OPENWEATHERMAP_API_KEY is not set.')
        current = self.fetch('weather', lat, lon)
        pollution = self.fetch('air_pollution', lat, lon)['list'][0]
        entries = self.fetch('forecast', lat, lon)['list']

        days = {}
        for entry in entries:
            moment = datetime.fromtimestamp(entry['dt'], tz=timezone.get_default_timezone())
            entry['local'] = moment
            days.setdefault(moment.strftime('%Y-%m-%d'), []).append(entry)

        def rain(entry):
            return entry.get('rain', {}).get('3h', 0)

        data = {
            'current': {
                'temp': current['main']['temp'],
                'humidity': current['main']['humidity'],
                'description': current['weather'][0]['description'],
            },
            'pollution': {
                'aqi': pollution['main']['aqi'],
                'pm25': pollution['components']['pm2_5'],
                'pm10': pollution['components']['pm10'],
            },
            'hourly_forecast': [
                {'time': e['local'].strftime('%H:%M'), 'temp': e['main']['temp'],
                 'humidity': e['main']['humidity'], 'precipitation': rain(e)}
                for e in entries[:4]
            ],
            'daily_forecast': [
                {'date': day, 'temp_max': max(e['main']['temp'] for e in rows),
                 'temp_min': min(e['main']['temp'] for e in rows), 'precipitation': sum(rain(e) for e in rows)}
                for day, rows in list(days.items())[:5]
            ],
        }
        WeatherCache.objects.update_or_create(latitude=lat, longitude=lon, defaults={'data': data})
        self.stdout.write(self.style.SUCCESS(f'Weather cache refreshed for {lat}, {lon}.'))
