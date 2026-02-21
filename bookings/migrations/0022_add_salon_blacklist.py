# Generated manually

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('bookings', '0021_add_master_break'),
    ]

    operations = [
        migrations.CreateModel(
            name='SalonBlacklist',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('phone_normalized', models.CharField(max_length=20, verbose_name='Телефон (нормализованный)')),
                ('comment', models.CharField(blank=True, max_length=255, verbose_name='Комментарий')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('salon', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='blacklist', to='bookings.salon', verbose_name='Салон')),
            ],
            options={
                'verbose_name': 'Чёрный список',
                'verbose_name_plural': 'Чёрные списки',
                'ordering': ['-created_at'],
                'unique_together': {('salon', 'phone_normalized')},
            },
        ),
    ]
