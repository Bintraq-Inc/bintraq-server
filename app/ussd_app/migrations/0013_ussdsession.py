from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('ussd_app', '0012_ussdrequest')]

    operations = [migrations.CreateModel(
        name='UssdSession',
        fields=[
            ('session_id', models.CharField(max_length=128, primary_key=True, serialize=False)),
            ('data', models.JSONField(default=dict)),
            ('updated_at', models.DateTimeField(auto_now=True, db_index=True)),
        ],
    )]
