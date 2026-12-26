from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('dustbin_sensor', '0003_alter_binstatus_status')]

    operations = [migrations.CreateModel(
        name='SensorIngestNonce',
        fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('nonce', models.CharField(max_length=128, unique=True)),
            ('created_at', models.DateTimeField(auto_now_add=True)),
        ],
    ), migrations.AddIndex(
        model_name='sensoringestnonce',
        index=models.Index(fields=['created_at'], name='ds_nonce_created_idx'),
    )]
