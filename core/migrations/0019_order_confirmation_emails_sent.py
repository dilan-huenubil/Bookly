from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('core', '0018_order_tracking_status_choices'),
    ]

    operations = [
        migrations.AddField(
            model_name='order',
            name='confirmation_emails_sent',
            field=models.BooleanField(default=False, verbose_name='Correos de confirmación enviados'),
        ),
    ]
