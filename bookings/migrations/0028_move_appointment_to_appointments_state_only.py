# Appointment перенесён в appointments; таблица не удаляется.

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('bookings', '0027_remove_service_state_only'),
        ('appointments', '0001_initial'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.AlterField(
                    model_name='review',
                    name='appointment',
                    field=models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='review', to='appointments.appointment', verbose_name='Запись'),
                ),
                migrations.DeleteModel(name='Appointment'),
            ],
            database_operations=[],
        ),
    ]
