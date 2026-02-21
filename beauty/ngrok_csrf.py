"""
В режиме DEBUG добавляет текущий ngrok-хост в CSRF_TRUSTED_ORIGINS,
чтобы формы работали при доступе через ngrok без ручной настройки.
Учитывает X-Forwarded-Proto (ngrok отдаёт клиенту HTTPS, к Django приходит HTTP).
"""
from django.conf import settings


class NgrokCSRFMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if getattr(settings, 'DEBUG', False) and request.get_host():
            host = request.get_host().split(':')[0]
            if host.endswith('.ngrok-free.dev') or host.endswith('.ngrok-free.app') or host.endswith('.ngrok.io'):
                # За прокси браузер шлёт Origin: https://... — добавляем оба варианта
                scheme_secure = 'https' if request.is_secure() else request.META.get('HTTP_X_FORWARDED_PROTO') == 'https'
                origins_to_add = []
                for scheme in ('https', 'http'):
                    origin = f'{scheme}://{request.get_host()}'
                    if origin not in settings.CSRF_TRUSTED_ORIGINS:
                        origins_to_add.append(origin)
                if origins_to_add:
                    settings.CSRF_TRUSTED_ORIGINS = list(settings.CSRF_TRUSTED_ORIGINS) + origins_to_add
        return self.get_response(request)
