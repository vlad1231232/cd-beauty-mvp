"""
Вьюхи аналитики кабинета: финансы, статистика (чтение из appointments, salons, services).
"""
from datetime import datetime, date, timedelta

from django.shortcuts import render, redirect
from django.db.models import Count
from django.db.models.functions import ExtractIsoWeekDay, ExtractHour

from salons.models import Master
from services.models import Service
from appointments.models import Appointment
from bookings.utils import get_request_master


def cabinet_finances(request):
    """Финансы салона: общий доход и по каждому мастеру"""
    master = get_request_master(request)
    if not master or not master.salon:
        return redirect('cabinet')
    salon = master.salon
    salon_masters = Master.objects.filter(salon=salon).order_by('name')
    master_id = request.GET.get('master_id', '').strip()
    selected_master = None
    if master_id:
        try:
            mid = int(master_id)
            selected_master = salon_masters.filter(id=mid).first()
        except ValueError:
            pass
    salon_appointments = Appointment.objects.filter(master__salon=salon)
    completed_all = salon_appointments.filter(status='completed')
    future_all = salon_appointments.filter(date__gte=date.today()).exclude(status='cancelled')
    total_income_all = sum(a.total_price for a in completed_all)
    future_income_all = sum(a.total_price for a in future_all)
    masters_stats = []
    for m in salon_masters:
        comp = completed_all.filter(master=m)
        fut = future_all.filter(master=m)
        masters_stats.append({
            'master': m,
            'total_income': sum(a.total_price for a in comp),
            'future_income': sum(a.total_price for a in fut),
            'completed_count': comp.count(),
        })
    if selected_master:
        completed_list = completed_all.filter(master=selected_master).order_by('-date', '-time')
        total_income_display = sum(a.total_price for a in completed_list)
        future_list = future_all.filter(master=selected_master)
        future_income_display = sum(a.total_price for a in future_list)
    else:
        completed_list = completed_all.order_by('-date', '-time')
        total_income_display = total_income_all
        future_income_display = future_income_all
    return render(request, 'cabinet_finances.html', {
        'master': master,
        'salon': salon,
        'salon_masters': salon_masters,
        'masters_stats': masters_stats,
        'selected_master': selected_master,
        'completed': completed_list,
        'total_income': total_income_display,
        'future_income': future_income_display,
        'total_income_all': total_income_all,
        'future_income_all': future_income_all,
    })


def cabinet_stats(request):
    """Статистика и аналитика: записи за период, явка/отмены, популярные услуги, загрузка по дням и времени"""
    master = get_request_master(request)
    if not master or not master.salon:
        return redirect('cabinet')
    salon = master.salon
    salon_masters = Master.objects.filter(salon=salon).order_by('name')

    today = date.today()
    date_to = today
    date_from = today - timedelta(days=30)
    if request.GET.get('date_from'):
        try:
            date_from = datetime.strptime(request.GET['date_from'], '%Y-%m-%d').date()
        except ValueError:
            pass
    if request.GET.get('date_to'):
        try:
            date_to = datetime.strptime(request.GET['date_to'], '%Y-%m-%d').date()
        except ValueError:
            pass
    if date_from > date_to:
        date_from, date_to = date_to, date_from

    first_day_cur = today.replace(day=1)
    last_day_prev = first_day_cur - timedelta(days=1)
    first_day_prev = last_day_prev.replace(day=1)

    master_id = request.GET.get('master_id', '').strip()
    selected_master = None
    if master_id:
        try:
            mid = int(master_id)
            selected_master = salon_masters.filter(id=mid).first()
        except ValueError:
            pass

    base_qs = Appointment.objects.filter(master__salon=salon, date__gte=date_from, date__lte=date_to)
    if selected_master:
        base_qs = base_qs.filter(master=selected_master)

    total_count = base_qs.count()
    completed_count = base_qs.filter(status='completed').count()
    cancelled_count = base_qs.filter(status='cancelled').count()
    resolved_count = completed_count + cancelled_count
    show_pct = round(completed_count / resolved_count * 100, 1) if resolved_count else 0
    cancel_pct = round(cancelled_count / resolved_count * 100, 1) if resolved_count else 0

    popular_services_qs = Service.objects.filter(
        appointments__master__salon=salon,
        appointments__date__gte=date_from,
        appointments__date__lte=date_to,
        appointments__status='completed',
    )
    if selected_master:
        popular_services_qs = popular_services_qs.filter(appointments__master=selected_master)
    popular_services = (
        popular_services_qs.annotate(apt_count=Count('appointments', distinct=True))
        .order_by('-apt_count')[:15]
    )

    by_weekday_qs = (
        base_qs.annotate(wd=ExtractIsoWeekDay('date'))
        .values('wd')
        .annotate(cnt=Count('id'))
        .order_by('wd')
    )
    weekday_names = {1: 'Пн', 2: 'Вт', 3: 'Ср', 4: 'Чт', 5: 'Пт', 6: 'Сб', 7: 'Вс'}
    by_weekday = [{'day': weekday_names.get(r['wd'], str(r['wd'])), 'count': r['cnt']} for r in by_weekday_qs]
    max_weekday_count = max((w['count'] for w in by_weekday), default=1)

    by_hour_qs = (
        base_qs.annotate(h=ExtractHour('time'))
        .values('h')
        .annotate(cnt=Count('id'))
        .order_by('h')
    )
    by_hour = [{'hour': r['h'], 'count': r['cnt']} for r in by_hour_qs]
    max_hour_count = max((h['count'] for h in by_hour), default=1)

    period_custom = request.GET.get('period') == 'custom'
    period_tab = 'custom'
    if not period_custom and date_from == first_day_cur and date_to == today:
        period_tab = 'current_month'
    elif not period_custom and date_from == first_day_prev and date_to == last_day_prev:
        period_tab = 'prev_month'

    return render(request, 'cabinet_stats.html', {
        'master': master,
        'salon': salon,
        'salon_masters': salon_masters,
        'selected_master': selected_master,
        'date_from': date_from,
        'date_to': date_to,
        'period_tab': period_tab,
        'first_day_cur': first_day_cur,
        'last_day_prev': last_day_prev,
        'first_day_prev': first_day_prev,
        'today': today,
        'total_count': total_count,
        'completed_count': completed_count,
        'cancelled_count': cancelled_count,
        'show_pct': show_pct,
        'cancel_pct': cancel_pct,
        'popular_services': popular_services,
        'by_weekday': by_weekday,
        'by_hour': by_hour,
        'max_weekday_count': max_weekday_count,
        'max_hour_count': max_hour_count,
    })
