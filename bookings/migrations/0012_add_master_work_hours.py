# Generated manually

from datetime import time
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('bookings', '0011_add_master_day_off'),
    ]

    operations = [
        migrations.AddField(
            model_name='master',
            name='work_from',
            field=models.TimeField(default=time(9, 0), verbose_name='Работа с'),
        ),
        migrations.AddField(
            model_name='master',
            name='work_to',
            field=models.TimeField(default=time(18, 0), verbose_name='Работа до'),
        ),
    ]
