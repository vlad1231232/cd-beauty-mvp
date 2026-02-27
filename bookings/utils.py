"""
Утилиты для проверки доступности слотов, дат и ролей.
"""
from datetime import datetime, date, time, timedelta

from django.utils import timezone


def get_role(user):
    """
    Роль пользователя: 'anonymous' | 'client' | 'master' | 'owner'.
    owner = владелец хотя бы одного салона (Salon.owner).
    """
    if not user or not user.is_authenticated:
        return 'anonymous'
    from salons.models import Master, Salon
    if Salon.objects.filter(owner=user).exists():
        return 'owner'
    if Master.objects.filter(user=user).exists():
        return 'master'
    return 'client'


def is_salon_owner(user, salon):
    """Проверка: пользователь — владелец данного салона."""
    return user and user.is_authenticated and salon and getattr(salon, 'owner_id', None) == user.id


def get_request_master(request):
    """Получить мастера текущего пользователя (для кабинета)."""
    if not request.user.is_authenticated:
        return None
    from salons.models import Master
    return Master.objects.filter(user=request.user).first()


def safe_journal_redirect(next_url):
    """Редирект в журнал: next_url допустим только если путь /cabinet/journal/."""
    if next_url and next_url.startswith('/cabinet/journal'):
        return next_url
    return None


import re

PHONE_REGEX = re.compile(r'^[\d\s\-+()]{10,20}$')


def normalize_phone(value):
    """Оставить в номере только цифры (для проверки длины)."""
    if not value:
        return ''
    return re.sub(r'\D', '', value)


def validate_phone(value, required=True):
    """
    Валидация телефона (российский формат: 10–11 цифр).
    Возвращает (ok: bool, error: str).
    """
    if not value or not value.strip():
        return (False, 'Укажите телефон') if required else (True, '')
    cleaned = normalize_phone(value)
    if len(cleaned) < 10:
        return False, 'Телефон должен содержать не менее 10 цифр'
    if len(cleaned) > 11:
        return False, 'Слишком длинный номер'
    if len(cleaned) == 11 and cleaned[0] not in ('7', '8'):
        return False, 'Неверный формат номера'
    return True, ''


def format_phone_pretty(value: str) -> str:
    """
    Привести номер к красивому виду.
    Пример: 89940024032 -> +7 (994) 002 40 32.
    Работает для российских номеров 10–11 цифр (7/8XXXXXXXXXX).
    В остальных случаях возвращает исходное значение.
    """
    if not value:
        return value
    cleaned = normalize_phone(value)
    # Российский номер: 11 цифр, начинается с 7 или 8 → берём последние 10
    if len(cleaned) == 11 and cleaned[0] in ('7', '8'):
        core = cleaned[1:]
    elif len(cleaned) == 10:
        core = cleaned
    else:
        # Неизвестный формат — не трогаем
        return value
    if len(core) != 10:
        return value
    return f"+7 ({core[0:3]}) {core[3:6]} {core[6:8]} {core[8:10]}"


def get_appointment_duration_minutes(appointment):
    """Длительность записи в минутах (сумма длительностей услуг или 60)."""
    if appointment.services.exists():
        return sum(
            s.duration_minutes for s in appointment.services.all()
        ) or 60
    return 60


# Пороги для сегментов клиентов (дни с последнего визита)
CLIENT_PERMANENT_DAYS = 60   # постоянный: был визит за последние 60 дней
CLIENT_SLEEPING_DAYS = 180   # спящие: последний визит 60–180 дней назад; пропали: > 180


def get_master_client_segments(master):
    """
    Сегментация клиентов мастера по последнему визиту (только выполненные записи).
    Возвращает: {'permanent': [...], 'sleeping': [...], 'lost': [...]}
    Каждый элемент: {'client_name', 'client_phone', 'last_visit', 'visits_count'}.
    """
    from appointments.models import Appointment
    from django.db.models import Max, Count
    today = timezone.now().date()
    completed = Appointment.objects.filter(master=master, status='completed')
    agg = completed.values('client_phone').annotate(
        last_visit=Max('date'),
        visits_count=Count('id')
    ).order_by()
    by_phone = {}
    for row in agg:
        phone_norm = normalize_phone(row['client_phone'] or '')
        if not phone_norm or len(phone_norm) < 10:
            continue
        sample = completed.filter(client_phone=row['client_phone']).order_by('-date').first()
        name = sample.client_name if sample else row['client_phone']
        by_phone[phone_norm] = {
            'client_name': name,
            'client_phone': row['client_phone'],
            'last_visit': row['last_visit'],
            'visits_count': row['visits_count'],
        }
    permanent, sleeping, lost = [], [], []
    cutoff_sleeping = today - timedelta(days=CLIENT_PERMANENT_DAYS)
    cutoff_lost = today - timedelta(days=CLIENT_SLEEPING_DAYS)
    for rec in by_phone.values():
        last = rec['last_visit']
        if last >= cutoff_sleeping:
            permanent.append(rec)
        elif last >= cutoff_lost:
            sleeping.append(rec)
        else:
            lost.append(rec)
    for lst in (permanent, sleeping, lost):
        lst.sort(key=lambda x: (x['last_visit'], x['client_name']), reverse=True)
    return {'permanent': permanent, 'sleeping': sleeping, 'lost': lost}


def _get_busy_intervals_from_breaks(master, slot_date):
    """Интервалы перерывов мастера на дату: список (start_dt, end_dt)."""
    from salons.models import MasterBreak
    busy = []
    for br in MasterBreak.objects.filter(master=master, date=slot_date):
        start_dt = datetime.combine(slot_date, br.time_from)
        end_dt = datetime.combine(slot_date, br.time_to)
        if end_dt > start_dt:
            busy.append((start_dt, end_dt))
    return busy


def check_slot_available(master, slot_date, slot_time, duration_minutes, exclude_appointment_id=None):
    """
    Проверяет, свободен ли слот у мастера.
    Учитывает: выходные, рабочие часы, перерывы, пересечения с другими записями.
    Возвращает (ok: bool, error_message: str).
    """
    from salons.models import MasterDayOff
    from appointments.models import Appointment

    # Выходной
    if MasterDayOff.objects.filter(master=master, date=slot_date).exists():
        return False, 'На эту дату у мастера выходной'

    # Рабочие часы
    if slot_time < master.work_from:
        return False, 'Время раньше начала рабочего дня'
    slot_end = datetime.combine(slot_date, slot_time) + timedelta(minutes=duration_minutes)
    work_end = datetime.combine(slot_date, master.work_to)
    if slot_end.time() > master.work_to or slot_end > work_end:
        return False, 'Время выходит за конец рабочего дня'

    slot_start_dt = datetime.combine(slot_date, slot_time)
    slot_end_dt = slot_start_dt + timedelta(minutes=duration_minutes)

    # Перерывы (обед и т.п.)
    for start_b, end_b in _get_busy_intervals_from_breaks(master, slot_date):
        if slot_start_dt < end_b and slot_end_dt > start_b:
            return False, 'На это время у мастера перерыв'

    # Пересечения с другими записями (new, confirmed, completed, no_show)
    qs = Appointment.objects.filter(
        master=master,
        date=slot_date,
    ).exclude(status='cancelled')
    if exclude_appointment_id:
        qs = qs.exclude(id=exclude_appointment_id)

    for apt in qs.select_related():
        dur = get_appointment_duration_minutes(apt)
        apt_start = datetime.combine(apt.date, apt.time)
        apt_end = apt_start + timedelta(minutes=dur)
        if slot_start_dt < apt_end and slot_end_dt > apt_start:
            return False, 'Это время уже занято другой записью'

    return True, ''


def is_past_slot(slot_date, slot_time):
    """Проверка: слот в прошлом (нельзя записывать)."""
    now = timezone.now()
    today = now.date()
    if slot_date < today:
        return True
    if slot_date == today and slot_time <= now.time():
        return True
    return False


def get_slots_with_availability(master, slot_date, step_minutes=30, booking_duration_minutes=60):
    """
    Список слотов времени с шагом step_minutes от work_from до work_to.
    Слот считается свободным, только если бронь длительностью booking_duration_minutes,
    начатая в это время, не пересекается с записями, перерывами и укладывается в рабочие часы.
    Возвращает список {"time": "HH:MM", "free": bool}.
    """
    from salons.models import MasterDayOff
    from appointments.models import Appointment

    if MasterDayOff.objects.filter(master=master, date=slot_date).exists():
        return []

    slots = []
    dt = datetime.combine(slot_date, master.work_from)
    end_dt = datetime.combine(slot_date, master.work_to)
    appointments = list(
        Appointment.objects.filter(master=master, date=slot_date)
        .exclude(status='cancelled')
        .prefetch_related('services')
    )
    # Интервалы занятости: записи + перерывы
    busy = list(_get_busy_intervals_from_breaks(master, slot_date))
    for apt in appointments:
        dur = get_appointment_duration_minutes(apt)
        start_dt = datetime.combine(apt.date, apt.time)
        end_dt_apt = start_dt + timedelta(minutes=dur)
        busy.append((start_dt, end_dt_apt))

    now = timezone.now()
    today = now.date()
    # Окно брони при проверке занятости — по длительности услуги (по умолчанию 1 час)
    duration = max(step_minutes, booking_duration_minutes or 60)

    while dt.time() < master.work_to:
        # Конец слота для проверки пересечения = начало + длительность брони
        slot_end = dt + timedelta(minutes=duration)
        # Слот не должен выходить за рабочие часы
        if slot_end.time() > master.work_to and slot_end.time() != time(0, 0):
            dt = dt + timedelta(minutes=step_minutes)
            continue
        time_str = dt.time().strftime('%H:%M')
        is_past = slot_date < today or (slot_date == today and dt.time() <= now.time())
        occupied = False
        if not is_past:
            for start_apt, end_apt in busy:
                if dt < end_apt and slot_end > start_apt:
                    occupied = True
                    break
        slots.append({
            'time': time_str,
            'free': not is_past and not occupied,
        })
        dt = dt + timedelta(minutes=step_minutes)

    return slots
