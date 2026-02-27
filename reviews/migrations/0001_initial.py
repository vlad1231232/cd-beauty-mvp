# Review перенесён из bookings; таблица bookings_review уже существует.

import django.db.models.deletion
from django.db import migrations, models
from django.utils import timezone


class Migration(migrations.Migration):

    initial = True
    dependencies = [
        ('appointments', '0001_initial'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.CreateModel(
                    name='Review',
                    fields=[
                        ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                        ('rating', models.PositiveSmallIntegerField(choices=[(1, '1'), (2, '2'), (3, '3'), (4, '4'), (5, '5')], verbose_name='Оценка')),
                        ('text', models.TextField(blank=True, verbose_name='Текст отзыва')),
                        ('created_at', models.DateTimeField(default=timezone.now)),
                        ('appointment', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='review', to='appointments.appointment', verbose_name='Запись')),
                    ],
                    options={
                        'verbose_name': 'Отзыв',
                        'verbose_name_plural': 'Отзывы',
                        'ordering': ['-created_at'],
                        'db_table': 'bookings_review',
                    },
                ),
            ],
            database_operations=[],
        ),
    ]
