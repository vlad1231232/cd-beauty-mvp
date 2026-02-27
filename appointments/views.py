"""
Вьюхи записей: онлайн-запись, создание/редактирование/отмена, журнал, слоты API.
"""
import calendar
import json
from datetime import datetime, date, timedelta
from urllib.parse import urlencode

from django.http import JsonResponse
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib import messages
from django.views.decorators.http import require_GET, require_POST, require_http_methods
from django.views.decorators.csrf import csrf_exempt
from django.utils import timezone

from accounts.models import UserProfile
from salons.models import (
    Master, MasterBreak, MasterDayOff, MasterWork, Salon, SalonBlacklist,
    SalonPhoto, SalonSphere, SalonSpecialization,
)
from services.models import Service
from .models import Appointment
from bookings.forms import AppointmentEditForm, MasterWorkingHoursForm
from bookings.utils import (
    check_slot_available,
    format_phone_pretty,
    get_request_master,
    is_past_slot,
    normalize_phone,
    validate_phone,
)
from bookings import notifications


def _time_slots(work_from, work_to, step_minutes=30):
    """Слоты времени с шагом от work_from до work_to."""
    slots = []
    dt = datetime.combine(date.today(), work_from)
    end_dt = datetime.combine(date.today(), work_to)
    while dt < end_dt:
        slots.append(dt.time().strftime('%H:%M'))
        dt += timedelta(minutes=step_minutes)
    return slots


def _safe_journal_redirect(next_url):
    """Редирект в журнал: next_url допустим только если путь /cabinet/journal/."""
    if next_url and next_url.startswith('/cabinet/journal'):
        return next_url
    return None


def book_online_start(request):
    """Старт брони из блока «Онлайн-запись» на главной."""
    from django.urls import reverse
    service_id = request.GET.get('service_id', '').strip()
    if not service_id:
        messages.error(request, 'Сначала выберите услугу')
        return redirect('home')
    try:
        sid = int(service_id)
    except ValueError:
        messages.error(request, 'Неверная услуга')
        return redirect('home')
    service = get_object_or_404(Service, id=sid, salon__isnull=False)
    master_id = request.GET.get('master_id', '').strip()
    master = None
    if master_id:
        try:
            mid = int(master_id)
            master = Master.objects.filter(id=mid, salon=service.salon).first()
        except ValueError:
            master = None
    if not master:
        master = Master.objects.filter(services=service, salon=service.salon).first()
    if not master:
        master = Master.objects.filter(salon=service.salon).first()
    if not master:
        messages.error(request, 'Для этой услуги пока нет доступных мастеров')
        return redirect('home')
    if master.services.exists() and not master.services.filter(id=service.id).exists():
        messages.error(request, 'Этот мастер не оказывает выбранную услугу')
        return redirect('home')
    url = reverse('book', args=[master.id])
    params = {}
    date_str = request.GET.get('date', '').strip()
    time_str = request.GET.get('time', '').strip()
    if date_str:
        params['date'] = date_str
    if time_str:
        params['time'] = time_str
    if params:
        url = f"{url}?{urlencode(params)}"
    return redirect(url)


@require_http_methods(["GET", "POST"])
def book(request, master_id):
    """Запись к мастеру."""
    if not request.user.is_authenticated:
        messages.error(request, 'Для записи необходимо войти или зарегистрироваться.')
        from django.urls import reverse
        login_url = reverse('master_login')
        return redirect(f'{login_url}?next={request.get_full_path()}')
    master = get_object_or_404(Master, id=master_id)
    services = master.services.all() if master.services.exists() else Service.objects.filter(masters=master)
    if not services.exists() and master.salon:
        services = Service.objects.filter(salon=master.salon)
    today = date.today().isoformat()
    error = None
    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        phone = request.POST.get('phone', '').strip()
        date_str = request.POST.get('date', '')
        time_str = request.POST.get('time', '')
        comment = request.POST.get('comment', '').strip()
        service_ids = request.POST.getlist('services')
        if not all([name, phone, date_str, time_str]):
            error = 'Заполните все обязательные поля'
        else:
            ok_phone, err_phone = validate_phone(phone, required=True)
            if not ok_phone:
                error = err_phone
            elif master.salon and SalonBlacklist.objects.filter(salon=master.salon, phone_normalized=normalize_phone(phone)).exists():
                error = 'Запись с этого номера недоступна'
            else:
                try:
                    date_obj = datetime.strptime(date_str, '%Y-%m-%d').date()
                    time_obj = datetime.strptime(time_str, '%H:%M').time()
                    if is_past_slot(date_obj, time_obj):
                        error = 'Нельзя записаться на прошедшее время'
                    else:
                        duration = 60
                        if service_ids:
                            svc_qs = Service.objects.filter(id__in=service_ids)
                            duration = sum(s.duration_minutes for s in svc_qs) or 60
                        ok, msg = check_slot_available(master, date_obj, time_obj, duration)
                        if not ok:
                            error = msg
                        else:
                            pretty_phone = format_phone_pretty(phone)
                            apt = Appointment.objects.create(
                                master=master,
                                client_name=name,
                                client_phone=pretty_phone,
                                date=date_obj,
                                time=time_obj,
                                comment=comment,
                                user=request.user if request.user.is_authenticated else None,
                            )
                            if service_ids:
                                svc = Service.objects.filter(id__in=service_ids)
                                apt.services.set(svc)
                                apt.total_price = sum(s.price for s in svc)
                                apt.save()
                            notifications.notify_appointment_created(apt)
                            messages.success(request, 'Запись успешно создана!')
                            return redirect('home')
                except (ValueError, TypeError):
                    error = 'Неверный формат даты или времени'
                except Exception as e:
                    error = str(e)
    preset_name = ''
    preset_phone = ''
    if request.user.is_authenticated:
        preset_name = request.user.get_full_name() or request.user.email or ''
        profile = UserProfile.objects.filter(user=request.user).first()
        preset_phone = (profile.phone or '') if profile else ''
    raw_date = request.GET.get('date', '').strip()
    preset_date = ''
    if raw_date:
        for fmt in ('%Y-%m-%d', '%d.%m.%Y'):
            try:
                preset_date = datetime.strptime(raw_date, fmt).date().isoformat()
                break
            except (TypeError, ValueError):
                continue
    preset_time = request.GET.get('time', '').strip()
    return render(request, 'book.html', {
        'master': master,
        'services': services,
        'error': error,
        'preset_name': preset_name,
        'preset_phone': preset_phone,
        'preset_date': preset_date,
        'preset_time': preset_time,
        'today': today,
    })


@require_POST
@csrf_exempt
def create_appointment(request):
    """API: создание записи (для AJAX)."""
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Только авторизованные пользователи могут создавать записи'}, status=401)
    try:
        data = json.loads(request.body)
        master_id = data.get('master_id')
        if not master_id:
            return JsonResponse({'error': 'Не указан мастер'}, status=400)
        master = Master.objects.get(id=master_id)
        date_str = data.get('date')
        time_str = data.get('time')
        client_name = data.get('name')
        client_phone = data.get('phone')
        services_ids = data.get('services', [])
        comment = data.get('comment', '')
        if not all([date_str, time_str, client_name, client_phone]):
            return JsonResponse({'error': 'Заполните все обязательные поля'}, status=400)
        ok_phone, err_phone = validate_phone(client_phone, required=True)
        if not ok_phone:
            return JsonResponse({'error': err_phone}, status=400)
        if master.salon and SalonBlacklist.objects.filter(
            salon=master.salon,
            phone_normalized=normalize_phone(client_phone),
        ).exists():
            return JsonResponse({'error': 'Запись с этого номера недоступна'}, status=400)
        date_obj = datetime.strptime(date_str, '%Y-%m-%d').date()
        time_obj = datetime.strptime(time_str, '%H:%M').time()
        if is_past_slot(date_obj, time_obj):
            return JsonResponse({'error': 'Нельзя записаться на прошедшее время'}, status=400)
        duration = 60
        if services_ids:
            svc_qs = Service.objects.filter(id__in=services_ids)
            duration = sum(s.duration_minutes for s in svc_qs) or 60
        ok, msg = check_slot_available(master, date_obj, time_obj, duration)
        if not ok:
            return JsonResponse({'error': msg}, status=400)
        pretty_phone = format_phone_pretty(client_phone)
        apt = Appointment.objects.create(
            master=master,
            client_name=client_name,
            client_phone=pretty_phone,
            date=date_obj,
            time=time_obj,
            comment=comment,
            user=request.user if request.user.is_authenticated else None,
        )
        if services_ids:
            svc = Service.objects.filter(id__in=services_ids)
            apt.services.set(svc)
            apt.total_price = sum(s.price for s in svc)
            apt.save()
        notifications.notify_appointment_created(apt)
        return JsonResponse({'success': True, 'appointment_id': apt.id, 'message': 'Запись успешно создана'})
    except Master.DoesNotExist:
        return JsonResponse({'error': 'Мастер не найден'}, status=404)
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)


def api_master_slots(request, master_id):
    """API: свободные и занятые слоты мастера на дату."""
    from bookings.utils import get_slots_with_availability
    if request.method != 'GET':
        return JsonResponse({'error': 'Метод не поддерживается'}, status=405)
    master = get_object_or_404(Master, id=master_id)
    date_str = request.GET.get('date', '').strip()
    if not date_str:
        return JsonResponse({'error': 'Укажите дату (date=YYYY-MM-DD)'}, status=400)
    try:
        slot_date = datetime.strptime(date_str, '%Y-%m-%d').date()
    except ValueError:
        return JsonResponse({'error': 'Неверный формат даты'}, status=400)
    booking_duration = 60
    duration_param = request.GET.get('duration', '').strip()
    if duration_param.isdigit():
        booking_duration = max(15, min(480, int(duration_param)))
    else:
        service_ids_param = request.GET.get('service_ids', '').strip()
        if service_ids_param:
            try:
                ids = [int(x) for x in service_ids_param.split(',') if x.strip().isdigit()]
                if ids:
                    svc_qs = Service.objects.filter(id__in=ids, masters=master)
                    total = sum(s.duration_minutes for s in svc_qs)
                    if total:
                        booking_duration = max(15, min(480, total))
            except (ValueError, TypeError):
                pass
    slots = get_slots_with_availability(
        master, slot_date, step_minutes=30, booking_duration_minutes=booking_duration
    )
    return JsonResponse({
        'work_from': master.work_from.strftime('%H:%M'),
        'work_to': master.work_to.strftime('%H:%M'),
        'slots': slots,
    })


@require_POST
def user_cancel_appointment(request, appointment_id):
    """Клиент отменяет свою запись."""
    apt = get_object_or_404(Appointment, id=appointment_id, user=request.user)
    if apt.status in ('completed', 'cancelled'):
        messages.warning(request, 'Эту запись нельзя отменить.')
        return redirect('cabinet')
    today = timezone.now().date()
    if apt.date < today:
        messages.warning(request, 'Нельзя отменить прошедшую запись.')
        return redirect('cabinet')
    apt.status = 'cancelled'
    apt.save()
    notifications.notify_appointment_cancelled(apt, cancelled_by_client=True)
    messages.success(request, 'Запись отменена.')
    return redirect('cabinet')


@require_http_methods(["GET", "POST"])
def cabinet_journal(request):
    """Журнал записей — календарь по мастеру (месяц/неделя)."""
    my_master = get_request_master(request)
    if not my_master:
        return redirect('register_master')
    if not my_master.salon:
        return redirect('cabinet')
    salon_masters = list(Master.objects.filter(salon=my_master.salon).order_by('name'))
    master_id_param = request.GET.get('master_id', '').strip()
    master = my_master
    if master_id_param:
        try:
            mid = int(master_id_param)
            for m in salon_masters:
                if m.id == mid:
                    master = m
                    break
        except ValueError:
            pass
    can_edit_hours = (master.id == my_master.id)
    today = date.today()
    view_mode = request.GET.get('view', 'month').strip().lower()
    if view_mode not in ('month', 'week'):
        view_mode = 'month'
    week_start = today
    week_dates_data = []
    appointments_week = []
    week_appointments_by_date = {}
    days_off_week = set()
    if view_mode == 'week':
        week_param = request.GET.get('week', '').strip()
        if week_param:
            try:
                week_start = datetime.strptime(week_param, '%Y-%m-%d').date()
            except ValueError:
                pass
        week_start = week_start - timedelta(days=week_start.weekday())
        week_dates = [week_start + timedelta(days=i) for i in range(7)]
        weekday_names = ['Понедельник', 'Вторник', 'Среда', 'Четверг', 'Пятница', 'Суббота', 'Воскресенье']
        month_names_short = ['', 'Янв', 'Фев', 'Мар', 'Апр', 'Май', 'Июн', 'Июл', 'Авг', 'Сен', 'Окт', 'Ноя', 'Дек']
        for i, d in enumerate(week_dates):
            week_dates_data.append({
                'date_str': d.isoformat(),
                'day_num': d.day,
                'weekday_name': weekday_names[i],
                'month_name': month_names_short[d.month],
            })
        time_slots = _time_slots(master.work_from, master.work_to)
        week_end = week_dates[-1]
        week_label = '%d - %d %s' % (week_start.day, week_end.day, month_names_short[week_start.month])
        if week_start.month != week_end.month:
            week_label = '%d %s - %d %s' % (week_start.day, month_names_short[week_start.month], week_end.day, month_names_short[week_end.month])
        apts_week = Appointment.objects.filter(
            master=master,
            date__gte=week_start,
            date__lte=week_end,
        ).exclude(status='cancelled').order_by('date', 'time')
        for a in apts_week:
            date_str = a.date.isoformat()
            apt_dict = {
                'id': a.id,
                'date_str': date_str,
                'time_str': a.time.strftime('%H:%M'),
                'client_name': a.client_name,
                'client_phone': a.client_phone,
                'services': list(a.services.values_list('name', flat=True)),
                'comment': a.comment or '',
                'status': a.status,
            }
            appointments_week.append(apt_dict)
            if date_str not in week_appointments_by_date:
                week_appointments_by_date[date_str] = []
            week_appointments_by_date[date_str].append({
                'id': a.id, 'time': apt_dict['time_str'], 'client_name': a.client_name,
                'client_phone': a.client_phone, 'services': apt_dict['services'],
                'comment': apt_dict['comment'], 'status': a.status,
            })
        days_off_week = set(
            MasterDayOff.objects.filter(
                master=master,
                date__gte=week_start,
                date__lte=week_end,
            ).values_list('date', flat=True)
        )
        days_off_week = set(d.isoformat() for d in days_off_week)
    year = int(request.GET.get('year', request.POST.get('year', today.year)))
    month = int(request.GET.get('month', request.POST.get('month', today.month)))
    month = max(1, min(12, month))
    year = max(2020, min(2100, year))
    if request.method == 'POST' and request.POST.get('form_type') == 'working_hours':
        if can_edit_hours:
            form = MasterWorkingHoursForm(request.POST)
            if form.is_valid():
                master.work_from = form.cleaned_data['work_from']
                master.work_to = form.cleaned_data['work_to']
                master.save()
                messages.success(request, 'Расписание обновлено')
        from django.urls import reverse
        url = reverse('cabinet_journal')
        params = []
        if master.id != my_master.id:
            params.append('master_id=%s' % master.id)
        if view_mode == 'week':
            params.append('view=week')
            params.append('week=%s' % week_start.isoformat())
        else:
            if (year, month) != (today.year, today.month):
                params.append('year=%s&month=%s' % (year, month))
        if params:
            url += '?' + '&'.join(params)
        return redirect(url)
    cal = calendar.monthcalendar(year, month)
    month_names = ['', 'Январь', 'Февраль', 'Март', 'Апрель', 'Май', 'Июнь', 'Июль', 'Август', 'Сентябрь', 'Октябрь', 'Ноябрь', 'Декабрь']
    apts = Appointment.objects.filter(master=master).exclude(status='cancelled').order_by('date', 'time')
    by_date = {}
    for a in apts:
        key = a.date.isoformat()
        if key not in by_date:
            by_date[key] = []
        by_date[key].append({
            'id': a.id, 'time': a.time.strftime('%H:%M'), 'client_name': a.client_name,
            'client_phone': a.client_phone, 'services': list(a.services.values_list('name', flat=True)),
            'comment': a.comment or '', 'status': a.status,
        })
    days_off = set(
        MasterDayOff.objects.filter(master=master, date__year=year, date__month=month).values_list('date', flat=True)
    )
    days_off_json = json.dumps([d.isoformat() for d in days_off])
    date_from = date(year, month, 1)
    date_to = date(year, month, calendar.monthrange(year, month)[1])
    breaks_qs = MasterBreak.objects.filter(master=master, date__gte=date_from, date__lte=date_to).order_by('date', 'time_from')
    breaks_by_date = {}
    for br in breaks_qs:
        key = br.date.isoformat()
        if key not in breaks_by_date:
            breaks_by_date[key] = []
        breaks_by_date[key].append({
            'id': br.id,
            'time_from': br.time_from.strftime('%H:%M'),
            'time_to': br.time_to.strftime('%H:%M'),
        })
    breaks_by_date_json = json.dumps(breaks_by_date)
    prev_month = month - 1 if month > 1 else 12
    prev_year = year if month > 1 else year - 1
    next_month = month + 1 if month < 12 else 1
    next_year = year if month < 12 else year + 1
    work_form = MasterWorkingHoursForm(initial={'work_from': master.work_from, 'work_to': master.work_to})
    from django.urls import reverse
    journal_return_params = []
    if master.id != my_master.id:
        journal_return_params.append('master_id=%s' % master.id)
    if view_mode == 'week':
        journal_return_params.append('view=week')
        journal_return_params.append('week=%s' % week_start.isoformat())
    else:
        if (year, month) != (today.year, today.month):
            journal_return_params.append('year=%s' % year)
            journal_return_params.append('month=%s' % month)
    journal_return_url = reverse('cabinet_journal')
    if journal_return_params:
        journal_return_url += '?' + '&'.join(journal_return_params)
    context = {
        'master': master,
        'salon_masters': salon_masters,
        'can_edit_hours': can_edit_hours,
        'current_master_id': master.id,
        'calendar': cal,
        'year': year,
        'month': month,
        'month_name': month_names[month],
        'appointments_by_date': by_date,
        'appointments_json': json.dumps(by_date),
        'days_off': days_off,
        'days_off_json': days_off_json,
        'breaks_by_date': breaks_by_date,
        'breaks_by_date_json': breaks_by_date_json,
        'work_form': work_form,
        'prev_year': prev_year,
        'prev_month': prev_month,
        'next_year': next_year,
        'next_month': next_month,
        'today': today.isoformat(),
        'view_mode': view_mode,
        'journal_return_url': journal_return_url,
    }
    if view_mode == 'week':
        breaks_week = MasterBreak.objects.filter(master=master, date__gte=week_start, date__lte=week_end).order_by('date', 'time_from')
        breaks_by_date_week = {}
        break_cells_week = {}
        time_slots = _time_slots(master.work_from, master.work_to)
        for br in breaks_week:
            key = br.date.isoformat()
            if key not in breaks_by_date_week:
                breaks_by_date_week[key] = []
            breaks_by_date_week[key].append({
                'id': br.id, 'time_from': br.time_from.strftime('%H:%M'), 'time_to': br.time_to.strftime('%H:%M'),
            })
            for slot in time_slots:
                t_slot = datetime.strptime(slot, '%H:%M').time()
                if br.time_from <= t_slot < br.time_to:
                    break_cells_week.setdefault(key, {})[slot] = True
        break_cells_list = [d + '|' + t for d, slots in break_cells_week.items() for t in slots]
        context.update({
            'week_dates': week_dates_data,
            'time_slots': time_slots,
            'week_label': week_label,
            'week_start': week_start.isoformat(),
            'prev_week': (week_start - timedelta(days=7)).isoformat(),
            'next_week': (week_start + timedelta(days=7)).isoformat(),
            'appointments_week': appointments_week,
            'appointments_week_json': json.dumps(appointments_week),
            'week_appointments_by_date': week_appointments_by_date,
            'week_appointments_by_date_json': json.dumps(week_appointments_by_date),
            'days_off_week': days_off_week,
            'days_off_week_json': json.dumps(list(days_off_week)),
            'breaks_by_date': breaks_by_date_week,
            'breaks_by_date_json': json.dumps(breaks_by_date_week),
            'break_cells_week': break_cells_week,
            'break_cells_list': break_cells_list,
        })
    return render(request, 'cabinet_journal.html', context)


@require_POST
def cabinet_add_appointment(request):
    """Мастер создаёт новую запись из журнала."""
    master = get_request_master(request)
    if not master:
        return redirect('register_master')
    date_str = request.POST.get('date', '').strip()
    time_str = request.POST.get('time', '').strip()
    client_name = request.POST.get('client_name', '').strip()
    client_phone = request.POST.get('client_phone', '').strip()
    comment = request.POST.get('comment', '').strip()
    next_url = (request.POST.get('next', '') or '').strip()
    if not all([date_str, time_str, client_name, client_phone]):
        messages.error(request, 'Укажите дату, время, имя и телефон клиента')
        return redirect(next_url or 'cabinet_journal')
    ok_phone, err_phone = validate_phone(client_phone, required=True)
    if not ok_phone:
        messages.error(request, err_phone)
        return redirect(next_url or 'cabinet_journal')
    if master.salon and SalonBlacklist.objects.filter(
        salon=master.salon,
        phone_normalized=normalize_phone(client_phone),
    ).exists():
        messages.error(request, 'Запись с этого номера недоступна (номер в чёрном списке)')
        return redirect(next_url or 'cabinet_journal')
    try:
        date_obj = datetime.strptime(date_str, '%Y-%m-%d').date()
        time_obj = datetime.strptime(time_str, '%H:%M').time()
    except (ValueError, TypeError):
        messages.error(request, 'Неверный формат даты или времени')
        return redirect(next_url or 'cabinet_journal')
    if is_past_slot(date_obj, time_obj):
        messages.error(request, 'Нельзя создать запись на прошедшее время')
        return redirect(next_url or 'cabinet_journal')
    duration = 60
    ok, msg = check_slot_available(master, date_obj, time_obj, duration)
    if not ok:
        messages.error(request, msg)
        return redirect(next_url or 'cabinet_journal')
    pretty_phone = format_phone_pretty(client_phone)
    apt = Appointment.objects.create(
        master=master,
        client_name=client_name,
        client_phone=pretty_phone,
        date=date_obj,
        time=time_obj,
        comment=comment,
    )
    notifications.notify_appointment_created(apt)
    messages.success(request, 'Запись создана')
    return redirect(next_url or 'cabinet_journal')


@require_http_methods(["GET", "POST"])
def cabinet_edit_appointment(request, appointment_id):
    """Редактирование записи мастером."""
    master = get_request_master(request)
    if not master:
        return redirect('register_master')
    apt = get_object_or_404(Appointment, id=appointment_id, master=master)
    if request.method == 'POST':
        form = AppointmentEditForm(request.POST, master=master, appointment=apt)
        if form.is_valid():
            new_date = form.cleaned_data['date']
            new_time = form.cleaned_data['time']
            if is_past_slot(new_date, new_time):
                messages.error(request, 'Нельзя перенести запись на прошедшее время')
            else:
                duration = 60
                if 'services' in form.cleaned_data and form.cleaned_data['services']:
                    svc_qs = Service.objects.filter(id__in=form.cleaned_data['services'])
                    duration = sum(s.duration_minutes for s in svc_qs) or 60
                ok, msg = check_slot_available(
                    master, new_date, new_time, duration, exclude_appointment_id=apt.id
                )
                if not ok:
                    messages.error(request, msg)
                    next_val = request.POST.get('next', '').strip()
                    return render(request, 'cabinet_edit_appointment.html', {
                        'form': form, 'appointment': apt, 'master': master,
                        'journal_next': next_val if _safe_journal_redirect(next_val) else '',
                    })
                apt.client_name = form.cleaned_data['client_name']
                apt.client_phone = format_phone_pretty(form.cleaned_data['client_phone'])
                apt.date = new_date
                apt.time = new_time
                apt.comment = form.cleaned_data.get('comment', '')
                apt.save()
                if 'services' in form.cleaned_data and form.cleaned_data['services']:
                    apt.services.set(Service.objects.filter(id__in=form.cleaned_data['services']))
                    apt.total_price = sum(s.price for s in apt.services.all())
                    apt.save()
                messages.success(request, 'Запись обновлена')
                next_url = _safe_journal_redirect(request.POST.get('next', '').strip())
                return redirect(next_url) if next_url else redirect('cabinet_journal')
        next_val = request.POST.get('next', '').strip()
        return render(request, 'cabinet_edit_appointment.html', {
            'form': form, 'appointment': apt, 'master': master,
            'journal_next': next_val if _safe_journal_redirect(next_val) else '',
        })
    next_param = request.GET.get('next', '').strip()
    form = AppointmentEditForm(initial={
        'client_name': apt.client_name, 'client_phone': apt.client_phone,
        'date': apt.date, 'time': apt.time, 'comment': apt.comment,
    }, master=master, appointment=apt)
    if apt.services.exists() and 'services' in form.fields:
        form.initial['services'] = list(apt.services.values_list('id', flat=True))
    return render(request, 'cabinet_edit_appointment.html', {
        'form': form, 'appointment': apt, 'master': master,
        'journal_next': next_param if _safe_journal_redirect(next_param) else '',
    })


@require_POST
def cabinet_delete_appointment(request, appointment_id):
    """Отмена записи мастером."""
    master = get_request_master(request)
    if not master:
        return redirect('register_master')
    apt = get_object_or_404(Appointment, id=appointment_id, master=master)
    apt.status = 'cancelled'
    apt.save()
    notifications.notify_appointment_cancelled(apt, cancelled_by_client=False)
    messages.success(request, 'Запись отменена')
    next_url = _safe_journal_redirect(request.POST.get('next', '').strip())
    return redirect(next_url) if next_url else redirect('cabinet_journal')


@require_POST
def cabinet_complete_appointment(request, appointment_id):
    """Отметить запись как выполненную."""
    master = get_request_master(request)
    if not master:
        return redirect('register_master')
    apt = get_object_or_404(Appointment, id=appointment_id, master=master)
    apt.status = 'completed'
    apt.save()
    messages.success(request, 'Запись отмечена как выполненная')
    next_url = _safe_journal_redirect(request.POST.get('next', '').strip())
    return redirect(next_url) if next_url else redirect('cabinet_journal')


@require_POST
def cabinet_no_show_appointment(request, appointment_id):
    """Отметить: клиент не явился."""
    master = get_request_master(request)
    if not master:
        return redirect('register_master')
    apt = get_object_or_404(Appointment, id=appointment_id, master=master)
    apt.status = 'no_show'
    apt.save()
    messages.success(request, 'Запись отмечена: клиент не явился')
    next_url = _safe_journal_redirect(request.POST.get('next', '').strip())
    return redirect(next_url) if next_url else redirect('cabinet_journal')
