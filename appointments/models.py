from django.db import models
from django.conf import settings
from django.utils import timezone


class Appointment(models.Model):
    master = models.ForeignKey(
        'salons.Master',
        on_delete=models.CASCADE,
        related_name='appointments',
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='appointments',
        verbose_name='Клиент',
    )
    client_name = models.CharField(max_length=100)
    client_phone = models.CharField(max_length=20)
    date = models.DateField()
    time = models.TimeField()
    services = models.ManyToManyField('services.Service', related_name='appointments', blank=True)
    total_price = models.DecimalField(max_digits=10, decimal_places=0, default=0)
    comment = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    status = models.CharField(
        max_length=20,
        choices=[
            ('new', 'Новая'),
            ('confirmed', 'Подтверждена'),
            ('completed', 'Выполнена'),
            ('cancelled', 'Отменена'),
            ('no_show', 'Не явился'),
        ],
        default='new',
    )

    class Meta:
        db_table = 'bookings_appointment'

    def __str__(self):
        return f"{self.client_name} → {self.master} {self.date} {self.time}"
