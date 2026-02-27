# Модель Review перенесена в reviews; таблица bookings_review не удаляется.

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('bookings', '0028_move_appointment_to_appointments_state_only'),
        ('reviews', '0001_initial'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.DeleteModel(name='Review'),
            ],
            database_operations=[],
        ),
    ]
