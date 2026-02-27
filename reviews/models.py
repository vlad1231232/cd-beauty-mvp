from django.db import models
from django.utils import timezone


class Review(models.Model):
    appointment = models.OneToOneField(
        'appointments.Appointment',
        on_delete=models.CASCADE,
        related_name='review',
        verbose_name='Запись',
    )
    rating = models.PositiveSmallIntegerField(
        verbose_name='Оценка',
        choices=[(i, str(i)) for i in range(1, 6)],
    )
    text = models.TextField(blank=True, verbose_name='Текст отзыва')
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'bookings_review'
        verbose_name = 'Отзыв'
        verbose_name_plural = 'Отзывы'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.appointment.client_name} — {self.rating}★'
