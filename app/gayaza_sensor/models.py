from django.db import models

# Create your models here.

class Dustbin(models.Model):
    name = models.CharField(max_length=100, unique=True)
    location = models.CharField(max_length=200)  # e.g., "Gayaza Town"
    latitude = models.DecimalField(max_digits=9, decimal_places=6)  # Approx coordinates
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    fill_level = models.DecimalField(max_digits=5, decimal_places=2, default=0.00)  # Percentage (0-100)
    load_type = models.CharField(max_length=50, choices=[
        ('Medical Waste', 'Medical Waste'),
        ('Hot Food Waste', 'Hot Food Waste'),
        ('General Waste', 'General Waste'),
        ('Organic Waste', 'Organic Waste'),
        ('Hazardous Waste', 'Hazardous Waste'),
    ])
    last_updated = models.DateTimeField(auto_now=True)
    uncollected_waste = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)  # In kilo tonnes

    def __str__(self):
        return self.name
    
    
class WeatherCache(models.Model):
    latitude = models.FloatField()
    longitude = models.FloatField()
    data = models.JSONField()  # Stores the weather_data dictionary
    last_updated = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('latitude', 'longitude')