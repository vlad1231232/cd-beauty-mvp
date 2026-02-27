# Перенос моделей салонов из bookings: используем существующие таблицы (state-only).

from datetime import time

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.utils import timezone


class Migration(migrations.Migration):

    initial = True
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('bookings', '0025_remove_userprofile_state_only'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.CreateModel(
                    name='SalonSphere',
                    fields=[
                        ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                        ('name', models.CharField(max_length=100, verbose_name='Название')),
                        ('slug', models.SlugField(max_length=50, unique=True, verbose_name='Ссылка')),
                        ('description', models.CharField(blank=True, max_length=255, verbose_name='Описание')),
                        ('icon', models.CharField(blank=True, max_length=50, verbose_name='Иконка/эмодзи')),
                        ('order', models.PositiveSmallIntegerField(default=0, verbose_name='Порядок')),
                    ],
                    options={'db_table': 'bookings_salonsphere', 'ordering': ['order', 'name'], 'verbose_name': 'Сфера деятельности', 'verbose_name_plural': 'Сферы деятельности'},
                ),
                migrations.CreateModel(
                    name='SalonSpecialization',
                    fields=[
                        ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                        ('name', models.CharField(max_length=150, verbose_name='Название')),
                        ('slug', models.SlugField(max_length=80, verbose_name='Ссылка')),
                        ('order', models.PositiveSmallIntegerField(default=0, verbose_name='Порядок')),
                        ('sphere', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='specializations', to='salons.salonsphere', verbose_name='Сфера')),
                    ],
                    options={'db_table': 'bookings_salonspecialization', 'ordering': ['sphere', 'order', 'name'], 'unique_together': {('sphere', 'slug')}, 'verbose_name': 'Специализация', 'verbose_name_plural': 'Специализации'},
                ),
                migrations.CreateModel(
                    name='Salon',
                    fields=[
                        ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                        ('name', models.CharField(max_length=150, verbose_name='Название')),
                        ('slug', models.SlugField(max_length=100, unique=True, verbose_name='Ссылка')),
                        ('description', models.TextField(blank=True, verbose_name='Описание')),
                        ('address', models.CharField(blank=True, max_length=255, verbose_name='Адрес')),
                        ('latitude', models.FloatField(blank=True, null=True, verbose_name='Широта (для карты)')),
                        ('longitude', models.FloatField(blank=True, null=True, verbose_name='Долгота (для карты)')),
                        ('telegram', models.CharField(blank=True, max_length=200, verbose_name='Telegram (username или ссылка)')),
                        ('image', models.ImageField(blank=True, null=True, upload_to='salons/', verbose_name='Фото салона')),
                        ('owner', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='owned_salons', to=settings.AUTH_USER_MODEL, verbose_name='Владелец')),
                        ('sphere', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='salons', to='salons.salonsphere', verbose_name='Сфера деятельности')),
                        ('specializations', models.ManyToManyField(blank=True, related_name='salons', to='salons.salonspecialization', verbose_name='Специализации')),
                    ],
                    options={'db_table': 'bookings_salon', 'verbose_name': 'Салон', 'verbose_name_plural': 'Салоны'},
                ),
                migrations.CreateModel(
                    name='SalonPhoto',
                    fields=[
                        ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                        ('image', models.ImageField(upload_to='salon_photos/', verbose_name='Фото')),
                        ('order', models.PositiveSmallIntegerField(default=0, verbose_name='Порядок')),
                        ('salon', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='photos', to='salons.salon')),
                    ],
                    options={'db_table': 'bookings_salonphoto', 'ordering': ['salon', 'order', 'id'], 'verbose_name': 'Фото салона', 'verbose_name_plural': 'Фото салона'},
                ),
                migrations.CreateModel(
                    name='SalonBlacklist',
                    fields=[
                        ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                        ('phone_normalized', models.CharField(max_length=20, verbose_name='Телефон (нормализованный)')),
                        ('comment', models.CharField(blank=True, max_length=255, verbose_name='Комментарий')),
                        ('created_at', models.DateTimeField(default=timezone.now)),
                        ('salon', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='blacklist', to='salons.salon', verbose_name='Салон')),
                    ],
                    options={'db_table': 'bookings_salonblacklist', 'ordering': ['-created_at'], 'unique_together': {('salon', 'phone_normalized')}, 'verbose_name': 'Чёрный список', 'verbose_name_plural': 'Чёрные списки'},
                ),
                migrations.CreateModel(
                    name='Master',
                    fields=[
                        ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                        ('name', models.CharField(max_length=100)),
                        ('slug', models.SlugField(blank=True, max_length=100, null=True, unique=True, verbose_name='Ссылка на профиль')),
                        ('specialty', models.CharField(blank=True, max_length=150)),
                        ('phone', models.CharField(blank=True, max_length=20)),
                        ('description', models.TextField(blank=True, verbose_name='О себе')),
                        ('experience_years', models.PositiveSmallIntegerField(blank=True, default=0)),
                        ('photo', models.ImageField(blank=True, null=True, upload_to='masters/')),
                        ('work_from', models.TimeField(default=time(9, 0), verbose_name='Работа с')),
                        ('work_to', models.TimeField(default=time(18, 0), verbose_name='Работа до')),
                        ('salon', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='masters', to='salons.salon', verbose_name='Салон')),
                        ('user', models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='master_profile', to=settings.AUTH_USER_MODEL, verbose_name='Аккаунт')),
                        ('services', models.ManyToManyField(blank=True, related_name='masters', through='salons.MasterServiceThrough', to='bookings.service', verbose_name='Оказываемые услуги')),
                    ],
                    options={'db_table': 'bookings_master', 'verbose_name': 'Мастер', 'verbose_name_plural': 'Мастера'},
                ),
                migrations.CreateModel(
                    name='MasterServiceThrough',
                    fields=[
                        ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                        ('master', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='salons.master', db_column='master_id')),
                        ('service', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='bookings.service', db_column='service_id')),
                    ],
                    options={'db_table': 'bookings_master_services', 'unique_together': {('master', 'service')}},
                ),
                migrations.CreateModel(
                    name='MasterWork',
                    fields=[
                        ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                        ('image', models.ImageField(upload_to='master_works/', verbose_name='Фото')),
                        ('title', models.CharField(blank=True, max_length=150, verbose_name='Подпись')),
                        ('order', models.PositiveSmallIntegerField(default=0, verbose_name='Порядок')),
                        ('master', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='works', to='salons.master', verbose_name='Мастер')),
                    ],
                    options={'db_table': 'bookings_masterwork', 'ordering': ['master', 'order', 'id'], 'verbose_name': 'Работа мастера', 'verbose_name_plural': 'Работы мастера'},
                ),
                migrations.CreateModel(
                    name='MasterDayOff',
                    fields=[
                        ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                        ('date', models.DateField(verbose_name='Дата')),
                        ('master', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='days_off', to='salons.master', verbose_name='Мастер')),
                    ],
                    options={'db_table': 'bookings_masterdayoff', 'ordering': ['date'], 'unique_together': {('master', 'date')}, 'verbose_name': 'Выходной день', 'verbose_name_plural': 'Выходные дни'},
                ),
                migrations.CreateModel(
                    name='MasterBreak',
                    fields=[
                        ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                        ('date', models.DateField(verbose_name='Дата')),
                        ('time_from', models.TimeField(verbose_name='Начало')),
                        ('time_to', models.TimeField(verbose_name='Конец')),
                        ('master', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='breaks', to='salons.master', verbose_name='Мастер')),
                    ],
                    options={'db_table': 'bookings_masterbreak', 'ordering': ['date', 'time_from'], 'verbose_name': 'Перерыв', 'verbose_name_plural': 'Перерывы'},
                ),
            ],
            database_operations=[],
        ),
    ]
