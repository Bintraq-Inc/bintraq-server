from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('dustbin_sensor', '0004_sensoringestnonce')]

    operations = [migrations.AddField(
        model_name='binstatus',
        name='device_id',
        field=models.CharField(blank=True, db_index=True, default='', max_length=100),
    )]
