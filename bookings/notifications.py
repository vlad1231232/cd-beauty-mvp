"""
Уведомления о записях: email клиенту и мастеру, Telegram мастеру.
"""
import logging
import urllib.request
import urllib.error
import urllib.parse
import json

from django.conf import settings
from django.core.mail import send_mail

logger = logging.getLogger(__name__)

SITE_NAME = 'Ваш Запись'


def _send_email(to_email, subject, body):
    """Отправить письмо. При ошибке логировать, не падать."""
    if not to_email or not to_email.strip():
        return False
    try:
        send_mail(
            subject,
            body,
            getattr(settings, 'DEFAULT_FROM_EMAIL', 'noreply@vash-zapis.local'),
            [to_email.strip()],
            fail_silently=False,
        )
        return True
    except Exception as e:
        logger.warning('Не удалось отправить письмо на %s: %s', to_email, e)
        return False


def _send_telegram(chat_id, text):
    """Отправить сообщение в Telegram. chat_id — telegram_id пользователя."""
    token = getattr(settings, 'TELEGRAM_BOT_TOKEN', None)
    if not token or not chat_id:
        return False
    url = f'https://api.telegram.org/bot{token}/sendMessage'
    try:
        data = json.dumps({'chat_id': chat_id, 'text': text, 'parse_mode': 'HTML'}).encode('utf-8')
        req = urllib.request.Request(url, data=data, method='POST', headers={'Content-Type': 'application/json'})
        with urllib.request.urlopen(req, timeout=10) as resp:
            if resp.status == 200:
                return True
    except Exception as e:
        logger.warning('Не удалось отправить Telegram мастеру (chat_id=%s): %s', chat_id, e)
    return False


def _format_services(appointment):
    """Список услуг записи одной строкой."""
    names = list(appointment.services.values_list('name', flat=True))
    return ', '.join(names) if names else '—'


def notify_appointment_created(appointment):
    """
    После создания записи: подтверждение клиенту (если есть email),
    уведомление мастеру (email + Telegram при наличии telegram_id).
    """
    apt = appointment
    master = apt.master
    date_str = apt.date.strftime('%d.%m.%Y')
    time_str = apt.time.strftime('%H:%M')
    services_str = _format_services(apt)

    # Клиенту — подтверждение (только если записался авторизованный пользователь с email)
    if apt.user and getattr(apt.user, 'email', None):
        client_subject = f'{SITE_NAME} — подтверждение записи'
        client_body = (
            f'Здравствуйте!\n\n'
            f'Ваша запись подтверждена.\n\n'
            f'Мастер: {master.name}\n'
            f'Дата и время: {date_str} в {time_str}\n'
            f'Услуги: {services_str}\n'
            f'Телефон мастера/салона: {master.phone or "уточняйте на сайте"}\n\n'
            f'— {SITE_NAME}'
        )
        _send_email(apt.user.email, client_subject, client_body)

    # Мастеру — новая запись (email)
    master_email = getattr(master.user, 'email', None) if master.user else None
    if master_email:
        master_subject = f'{SITE_NAME} — новая запись'
        master_body = (
            f'Новая запись к вам.\n\n'
            f'Клиент: {apt.client_name}\n'
            f'Телефон: {apt.client_phone}\n'
            f'Дата и время: {date_str} в {time_str}\n'
            f'Услуги: {services_str}\n'
            + (f'Комментарий: {apt.comment}\n' if apt.comment else '')
            + f'\n— {SITE_NAME}'
        )
        _send_email(master_email, master_subject, master_body)

    # Мастеру — Telegram (если привязан аккаунт)
    if master.user:
        try:
            from accounts.models import UserProfile
            profile = UserProfile.objects.filter(user=master.user).first()
            if profile and profile.telegram_id:
                msg = (
                    f'<b>Новая запись</b>\n\n'
                    f'Клиент: {apt.client_name}\n'
                    f'Тел: {apt.client_phone}\n'
                    f'Дата: {date_str} {time_str}\n'
                    f'Услуги: {services_str}'
                )
                _send_telegram(profile.telegram_id, msg)
        except Exception:
            pass


def notify_appointment_cancelled(appointment, cancelled_by_client=True):
    """
    При отмене записи: уведомить клиента (если есть email) и мастера.
    cancelled_by_client: True — отменил клиент (уведомляем мастера и клиента);
    False — отменил мастер (уведомляем клиента).
    """
    apt = appointment
    master = apt.master
    date_str = apt.date.strftime('%d.%m.%Y')
    time_str = apt.time.strftime('%H:%M')
    services_str = _format_services(apt)

    # Клиенту — об отмене (если есть email)
    if apt.user and getattr(apt.user, 'email', None):
        client_subject = f'{SITE_NAME} — запись отменена'
        client_body = (
            f'Здравствуйте!\n\n'
            f'Ваша запись отменена.\n\n'
            f'Мастер: {master.name}\n'
            f'Было: {date_str} в {time_str}\n'
            f'Услуги: {services_str}\n\n'
            f'— {SITE_NAME}'
        )
        _send_email(apt.user.email, client_subject, client_body)

    # Мастеру — только если отменил клиент
    if cancelled_by_client:
        master_email = getattr(master.user, 'email', None) if master.user else None
        if master_email:
            master_subject = f'{SITE_NAME} — запись отменена клиентом'
            master_body = (
                f'Клиент отменил запись.\n\n'
                f'Клиент: {apt.client_name}\n'
                f'Телефон: {apt.client_phone}\n'
                f'Было: {date_str} в {time_str}\n'
                f'Услуги: {services_str}\n\n'
                f'— {SITE_NAME}'
            )
            _send_email(master_email, master_subject, master_body)

        if master.user:
            try:
                from accounts.models import UserProfile
                profile = UserProfile.objects.filter(user=master.user).first()
                if profile and profile.telegram_id:
                    msg = (
                        f'<b>Запись отменена клиентом</b>\n\n'
                        f'{apt.client_name}, {date_str} {time_str}\n'
                        f'Услуги: {services_str}'
                    )
                    _send_telegram(profile.telegram_id, msg)
            except Exception:
                pass


def notify_appointment_reminder(appointment, date_label='завтра'):
    """Напоминание клиенту о предстоящей записи (вызывается из management command)."""
    if not appointment.user or not getattr(appointment.user, 'email', None):
        return False
    master = appointment.master
    date_str = appointment.date.strftime('%d.%m.%Y')
    time_str = appointment.time.strftime('%H:%M')
    services_str = _format_services(appointment)
    subject = f'{SITE_NAME} — напоминание о записи'
    body = (
        f'Здравствуйте!\n\n'
        f'Напоминаем о вашей записи {date_label}.\n\n'
        f'Мастер: {master.name}\n'
        f'Дата и время: {date_str} в {time_str}\n'
        f'Услуги: {services_str}\n'
        f'Телефон: {master.phone or "уточняйте на сайте"}\n\n'
        f'— {SITE_NAME}'
    )
    return _send_email(appointment.user.email, subject, body)
