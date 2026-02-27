# Перенаправление M2M и through FK на services.Service (модель перенесена в services).

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('salons', '0001_initial'),
        ('services', '0001_initial'),
    ]

    operations = [
        migrations.AlterField(
            model_name='masterservicethrough',
            name='service',
            field=models.ForeignKey(db_column='service_id', on_delete=django.db.models.deletion.CASCADE, to='services.service'),
        ),
        migrations.AlterField(
            model_name='master',
            name='services',
            field=models.ManyToManyField(blank=True, related_name='masters', through='salons.MasterServiceThrough', to='services.service', verbose_name='Оказываемые услуги'),
        ),
    ]
