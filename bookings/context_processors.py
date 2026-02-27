def pending_review(request):
    """Первая выполненная запись без отзыва — для всплывающего окна (только для посетителей, не для мастеров)"""
    pending = None
    if request.user.is_authenticated:
        from salons.models import Master
        from appointments.models import Appointment
        from reviews.models import Review
        if Master.objects.filter(user=request.user).exists():
            return {'pending_review_appointment': None}
        apt = Appointment.objects.filter(
            user=request.user,
            status='completed'
        ).exclude(
            id__in=Review.objects.values_list('appointment_id', flat=True)
        ).select_related('master').order_by('-date', '-time').first()
        if apt:
            pending = apt
    return {'pending_review_appointment': pending}


def telegram_login(request):
    """Доступность входа через Telegram и URL для виджета."""
    from django.conf import settings
    from django.urls import reverse
    bot_username = getattr(settings, 'TELEGRAM_BOT_USERNAME', '') or ''
    if not bot_username:
        return {'telegram_login_available': False, 'telegram_auth_url': ''}
    auth_url = request.build_absolute_uri(reverse('auth_telegram_callback'))
    return {'telegram_login_available': True, 'telegram_bot_username': bot_username, 'telegram_auth_url': auth_url}
