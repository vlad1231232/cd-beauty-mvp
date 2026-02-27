# Service перенесён из bookings; таблица bookings_service уже существует.

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    initial = True
    dependencies = [
        ('salons', '0001_initial'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.CreateModel(
                    name='Service',
                    fields=[
                        ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                        ('name', models.CharField(max_length=150)),
                        ('price', models.DecimalField(decimal_places=0, default=0, max_digits=8)),
                        ('duration_minutes', models.PositiveIntegerField(default=60)),
                        ('image', models.ImageField(blank=True, null=True, upload_to='services/')),
                        ('salon', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='services', to='salons.salon', verbose_name='Салон')),
                    ],
                    options={'db_table': 'bookings_service'},
                ),
            ],
            database_operations=[],
        ),
    ]
