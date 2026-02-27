"""
Отправка напоминаний клиентам о записи на завтра.
Запуск: python manage.py send_appointment_reminders
Рекомендуется настроить cron/планировщик на ежедневный запуск (например в 18:00).
"""
from django.core.management.base import BaseCommand
from django.utils import timezone
from datetime import timedelta

from appointments.models import Appointment
from bookings import notifications


class Command(BaseCommand):
    help = 'Отправить напоминания о записях на завтра (email клиентам с аккаунтом).'

    def add_arguments(self, parser):
        parser.add_argument(
            '--days',
            type=int,
            default=1,
            help='За сколько дней до визита напоминать (по умолчанию 1 = завтра)',
        )

    def handle(self, *args, **options):
        days = options['days']
        target_date = timezone.now().date() + timedelta(days=days)
        if days == 1:
            date_label = 'завтра'
        elif days == 0:
            date_label = 'сегодня'
        else:
            date_label = target_date.strftime('%d.%m.%Y')

        qs = Appointment.objects.filter(
            date=target_date,
            status__in=('new', 'confirmed'),
        ).select_related('master', 'user')

        sent = 0
        for apt in qs:
            if notifications.notify_appointment_reminder(apt, date_label=date_label):
                sent += 1
                self.stdout.write(f'Напоминание отправлено: {apt.client_name} — {apt.date} {apt.time}')

        self.stdout.write(self.style.SUCCESS(f'Готово: {sent} из {qs.count()} напоминаний отправлено.'))
