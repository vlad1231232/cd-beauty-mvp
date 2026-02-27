# Модель Service перенесена в services; таблица bookings_service не удаляется.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('bookings', '0026_remove_salons_models_state_only'),
        ('services', '0001_initial'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                # Сначала перенаправляем M2M на services.Service, иначе после DeleteModel ссылка сломается
                migrations.AlterField(
                    model_name='appointment',
                    name='services',
                    field=models.ManyToManyField(blank=True, related_name='appointments', to='services.service'),
                ),
                migrations.DeleteModel(name='Service'),
            ],
            database_operations=[],
        ),
    ]
