# Generated migration for SalonPhoto

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('bookings', '0023_salon_latitude_salon_longitude_and_more'),
    ]

    operations = [
        migrations.CreateModel(
            name='SalonPhoto',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('image', models.ImageField(upload_to='salon_photos/', verbose_name='Фото')),
                ('order', models.PositiveSmallIntegerField(default=0, verbose_name='Порядок')),
                ('salon', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='photos', to='bookings.salon')),
            ],
            options={
                'verbose_name': 'Фото салона',
                'verbose_name_plural': 'Фото салона',
                'ordering': ['salon', 'order', 'id'],
            },
        ),
    ]
