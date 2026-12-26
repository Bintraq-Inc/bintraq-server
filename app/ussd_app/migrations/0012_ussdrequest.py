from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('ussd_app', '0011_auditevent')]

    operations = [migrations.CreateModel(
        name='UssdRequest',
        fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('request_key', models.CharField(max_length=64, unique=True)),
            ('response_text', models.TextField(blank=True)),
            ('completed', models.BooleanField(default=False)),
            ('created_at', models.DateTimeField(auto_now_add=True, db_index=True)),
        ],
        options={'ordering': ('-created_at',)},
    )]
