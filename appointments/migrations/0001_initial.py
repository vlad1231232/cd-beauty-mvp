# Appointment перенесён из bookings; таблица bookings_appointment уже существует.

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.utils import timezone


class Migration(migrations.Migration):

    initial = True
    dependencies = [
        ('salons', '0001_initial'),
        ('services', '0001_initial'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.CreateModel(
                    name='Appointment',
                    fields=[
                        ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                        ('client_name', models.CharField(max_length=100)),
                        ('client_phone', models.CharField(max_length=20)),
                        ('date', models.DateField()),
                        ('time', models.TimeField()),
                        ('total_price', models.DecimalField(decimal_places=0, default=0, max_digits=10)),
                        ('comment', models.TextField(blank=True)),
                        ('created_at', models.DateTimeField(default=timezone.now)),
                        ('status', models.CharField(
                            choices=[
                                ('new', 'Новая'),
                                ('confirmed', 'Подтверждена'),
                                ('completed', 'Выполнена'),
                                ('cancelled', 'Отменена'),
                                ('no_show', 'Не явился'),
                            ],
                            default='new',
                            max_length=20,
                        )),
                        ('master', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='appointments', to='salons.master')),
                        ('user', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='appointments', to=settings.AUTH_USER_MODEL, verbose_name='Клиент')),
                        ('services', models.ManyToManyField(blank=True, related_name='appointments', to='services.service')),
                    ],
                    options={'db_table': 'bookings_appointment'},
                ),
            ],
            database_operations=[],
        ),
    ]
