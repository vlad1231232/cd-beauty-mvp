# Модели салонов перенесены в salons; таблицы не удаляем (управляются salons).

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('bookings', '0025_remove_userprofile_state_only'),
        ('salons', '0001_initial'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                # Сначала перенаправляем FK на salons, иначе после DeleteModel ссылки сломаются
                migrations.AlterField(
                    model_name='appointment',
                    name='master',
                    field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='appointments', to='salons.master'),
                ),
                migrations.AlterField(
                    model_name='service',
                    name='salon',
                    field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='services', to='salons.salon', verbose_name='Салон'),
                ),
                migrations.DeleteModel(name='MasterBreak'),
                migrations.DeleteModel(name='MasterDayOff'),
                migrations.DeleteModel(name='MasterWork'),
                migrations.DeleteModel(name='Master'),
                migrations.DeleteModel(name='SalonBlacklist'),
                migrations.DeleteModel(name='SalonPhoto'),
                migrations.DeleteModel(name='Salon'),
                migrations.DeleteModel(name='SalonSpecialization'),
                migrations.DeleteModel(name='SalonSphere'),
            ],
            database_operations=[],
        ),
    ]
