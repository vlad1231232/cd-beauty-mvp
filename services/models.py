from django.db import models


class Service(models.Model):
    salon = models.ForeignKey(
        'salons.Salon',
        on_delete=models.CASCADE,
        related_name='services',
        null=True,
        blank=True,
        verbose_name='Салон',
    )
    name = models.CharField(max_length=150)
    price = models.DecimalField(max_digits=8, decimal_places=0, default=0)
    duration_minutes = models.PositiveIntegerField(default=60)
    image = models.ImageField(upload_to='services/', blank=True, null=True)

    class Meta:
        db_table = 'bookings_service'

    def __str__(self):
        return f"{self.name} — {self.price} ₽"
