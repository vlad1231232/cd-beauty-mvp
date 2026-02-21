from django.http import JsonResponse
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.views import LoginView
from django.views.decorators.http import require_GET, require_POST, require_http_methods
from django.views.decorators.csrf import csrf_exempt
from django.urls import reverse_lazy
from django.conf import settings as django_settings
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
import hashlib
import hmac
import json
from datetime import datetime, date, timedelta, time

from django.db.models import Count, Q
import json
from django.db.models.functions import ExtractIsoWeekDay, ExtractHour
from django.utils import timezone

from .models import Appointment, Master, MasterBreak, MasterDayOff, MasterWork, Review, SalonBlacklist, Service, Salon, SalonSphere, SalonSpecialization, UserProfile
from .forms import CreateSalonBusinessForm, MasterRegistrationForm, AddMasterToSalonForm, MasterServiceForm, MasterWorkForm, AppointmentEditForm, MasterWorkingHoursForm
from .utils import (
    check_slot_available,
    format_phone_pretty,
    get_master_client_segments,
    get_slots_with_availability,
    is_past_slot,
    is_salon_owner,
    normalize_phone,
    validate_phone,
)
from urllib.parse import urlencode
from . import notifications


def home(request):
    """Главная — список салонов"""
    salons = Salon.objects.all().order_by('name')
    search_q = request.GET.get('q', '').strip()
    if search_q:
        q = Q(name__icontains=search_q) | Q(description__icontains=search_q) | Q(masters__name__icontains=search_q) | Q(services__name__icontains=search_q)
        salons = salons.filter(q).distinct()
    featured_services = Service.objects.filter(salon__isnull=False).select_related('salon')[:6]
    best_masters = (
        Master.objects.filter(salon__isnull=False)
        .annotate(
            completed_count=Count(
                'appointments',
                filter=Q(appointments__status='completed')
            )
        )
        .order_by('-completed_count', 'name')[:3]
    )
    master_services_map = {}
    for m in best_masters:
        svc_qs = m.services.all().order_by('name')
        master_services_map[str(m.id)] = [
            {
                'id': s.id,
                'name': s.name,
                'price': int(s.price),
            }
            for s in svc_qs
        ]
    booking_master_services_json = json.dumps(master_services_map, ensure_ascii=False)
    return render(request, 'salon_list.html', {
        'salons': salons,
        'featured_services': featured_services,
        'best_masters': best_masters,
        'booking_master_services_json': booking_master_services_json,
        'search_q': search_q,
        'only_salons': False,
    })


def salon_list_page(request):
    """Страница «Все салоны» — только список салонов с поиском и картой."""
    salons = Salon.objects.all().order_by('name')
    search_q = request.GET.get('q', '').strip()
    if search_q:
        q = Q(name__icontains=search_q) | Q(description__icontains=search_q) | Q(masters__name__icontains=search_q) | Q(services__name__icontains=search_q)
        salons = salons.filter(q).distinct()
    salons_for_map = [
        {'id': s.id, 'name': s.name, 'slug': s.slug, 'lat': s.latitude, 'lng': s.longitude, 'address': s.address or ''}
        for s in salons if s.latitude is not None and s.longitude is not None
    ]
    return render(request, 'salon_list.html', {
        'salons': salons,
        'search_q': search_q,
        'only_salons': True,
        'salons_for_map': salons_for_map,
        'salons_for_map_json': json.dumps(salons_for_map, ensure_ascii=False),
        'featured_services': [],
        'best_masters': [],
        'booking_master_services_json': '{}',
    })


def book_online_start(request):
    """
    Старт брони из большого блока «Онлайн-запись» на главной.
    Перенаправляет на страницу записи к подходящему мастеру.
    """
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
    # Если мастер выбран явно — используем его
    master_id = request.GET.get('master_id', '').strip()
    master = None
    if master_id:
        try:
            mid = int(master_id)
            master = Master.objects.filter(id=mid, salon=service.salon).first()
        except ValueError:
            master = None
    # Иначе ищем любого мастера, оказывающего эту услугу в салоне
    if not master:
        master = Master.objects.filter(services=service, salon=service.salon).first()
    if not master:
        master = Master.objects.filter(salon=service.salon).first()
    if not master:
        messages.error(request, 'Для этой услуги пока нет доступных мастеров')
        return redirect('home')
    # Если у мастера явно указаны услуги, проверяем, что эта услуга среди них
    if master.services.exists() and not master.services.filter(id=service.id).exists():
        messages.error(request, 'Этот мастер не оказывает выбранную услугу')
        return redirect('home')
    from django.urls import reverse
    url = reverse('book', args=[master.id])
    # Пробрасываем выбранные дату и время, если они есть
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


def salon_detail(request, slug):
    """Страница салона — мастера, услуги, отзывы"""
    salon = get_object_or_404(Salon, slug=slug)
    masters = Master.objects.filter(salon=salon)
    services = Service.objects.filter(salon=salon)
    reviews = Review.objects.filter(appointment__master__salon=salon).select_related('appointment__master').order_by('-created_at')[:20]
    first_master = masters.filter(phone__isnull=False).exclude(phone='').first()
    salon_phone = first_master.phone if first_master else ''
    salon_telegram_url = ''
    if getattr(salon, 'telegram', None) and salon.telegram.strip():
        t = salon.telegram.strip()
        if t.startswith('http://') or t.startswith('https://'):
            salon_telegram_url = t
        else:
            username = t.lstrip('@').split('/')[-1].split('?')[0]
            if username:
                salon_telegram_url = f'https://t.me/{username}'
    from django.db.models import Avg, Count
    review_agg = Review.objects.filter(appointment__master__salon=salon).aggregate(avg=Avg('rating'), cnt=Count('id'))
    review_avg = round(float(review_agg['avg'] or 0), 1)
    review_total_count = review_agg['cnt'] or 0
    master_works = MasterWork.objects.filter(master__salon=salon).select_related('master').order_by('master__name', 'order', 'id')
    return render(request, 'salon_detail.html', {
        'salon': salon,
        'masters': masters,
        'services': services,
        'reviews': reviews,
        'review_avg': review_avg,
        'review_total_count': review_total_count,
        'salon_phone': salon_phone,
        'salon_telegram_url': salon_telegram_url,
        'master_works': master_works,
    })


@require_http_methods(["GET", "POST"])
def book(request, master_id):
    """Запись к мастеру"""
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
    # Предзаполненные дата/время из GET (поддерживаем оба формата даты)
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


def user_register(request):
    """Регистрация клиента"""
    from django.contrib.auth.models import User
    from django.core.exceptions import ValidationError
    ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'
    if request.method == 'POST':
        email = request.POST.get('email', '').strip()
        password = request.POST.get('password', '')
        name = request.POST.get('name', '').strip()
        phone = request.POST.get('phone', '').strip()
        if not email or not password:
            err = 'Укажите email и пароль'
            return JsonResponse({'ok': False, 'error': err}) if ajax else render(request, 'register.html', {'error': err})
        if len(password) < 6:
            err = 'Пароль должен быть не короче 6 символов'
            return JsonResponse({'ok': False, 'error': err}) if ajax else render(request, 'register.html', {'error': err})
        if User.objects.filter(username=email).exists():
            err = 'Такой email уже зарегистрирован'
            return JsonResponse({'ok': False, 'error': err}) if ajax else render(request, 'register.html', {'error': err})
        try:
            user = User.objects.create_user(username=email, email=email, password=password, first_name=name)
            UserProfile.objects.create(user=user, phone=phone)
            login(request, user)
            return JsonResponse({'ok': True, 'redirect': '/'}) if ajax else redirect('home')
        except (ValidationError, Exception) as e:
            err = getattr(e, 'message', None) or str(e) if str(e) else 'Не удалось создать аккаунт. Проверьте данные (пароль не короче 8 символов, не только цифры).'
            if 'password' in err.lower() or 'пароль' in err.lower():
                err = 'Пароль: минимум 8 символов, не только цифры, не слишком простой.'
            return JsonResponse({'ok': False, 'error': err}) if ajax else render(request, 'register.html', {'error': err})
    return render(request, 'register.html')


class MasterLoginView(LoginView):
    template_name = 'login.html'
    redirect_authenticated_user = True
    next_page = reverse_lazy('home')

    def get_success_url(self):
        next_param = self.request.GET.get('next', '').strip()
        if next_param and next_param.startswith('/') and '//' not in next_param:
            return next_param
        return str(reverse_lazy('home'))

    def form_valid(self, form):
        if self.request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            login(self.request, form.get_user())
            next_url = str(self.get_success_url())
            return JsonResponse({'ok': True, 'redirect': next_url})
        return super().form_valid(form)

    def form_invalid(self, form):
        if self.request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({'ok': False, 'error': 'Неверный email или пароль'})
        return super().form_invalid(form)


def user_logout(request):
    logout(request)
    return redirect('home')


def auth_telegram_callback(request):
    """
    Callback после авторизации через Telegram Login Widget.
    GET: id, first_name, last_name, username, photo_url, auth_date, hash.
    Проверяет hash, создаёт или находит пользователя, логинит и редиректит.
    """
    if request.method != 'GET':
        return redirect('home')
    tg_id = request.GET.get('id')
    first_name = request.GET.get('first_name', '').strip()
    last_name = request.GET.get('last_name', '').strip()
    username_tg = request.GET.get('username', '').strip()
    auth_date = request.GET.get('auth_date', '')
    received_hash = request.GET.get('hash', '')
    if not tg_id or not auth_date or not received_hash:
        messages.error(request, 'Неполные данные от Telegram.')
        return redirect('home')
    bot_token = getattr(django_settings, 'TELEGRAM_BOT_TOKEN', '') or ''
    if not bot_token:
        messages.error(request, 'Вход через Telegram не настроен.')
        return redirect('home')
    data_check_parts = []
    for key in sorted(request.GET.keys()):
        if key != 'hash':
            data_check_parts.append('{}={}'.format(key, request.GET[key]))
    data_check_string = '\n'.join(data_check_parts)
    secret_key = hashlib.sha256(bot_token.encode('utf-8')).digest()
    calculated_hash = hmac.new(
        secret_key,
        data_check_string.encode('utf-8'),
        hashlib.sha256
    ).hexdigest()
    if calculated_hash != received_hash:
        messages.error(request, 'Ошибка проверки данных Telegram.')
        return redirect('home')
    try:
        auth_ts = int(auth_date)
    except (ValueError, TypeError):
        messages.error(request, 'Неверные данные от Telegram.')
        return redirect('home')
    from django.utils import timezone
    if abs(timezone.now().timestamp() - auth_ts) > 86400:
        messages.error(request, 'Ссылка входа устарела. Попробуйте снова.')
        return redirect('home')
    User = get_user_model()
    profile = UserProfile.objects.filter(telegram_id=int(tg_id)).first()
    if profile:
        login(request, profile.user, backend='django.contrib.auth.backends.ModelBackend')
        messages.success(request, 'Вы вошли через Telegram.')
        next_url = request.GET.get('next', '') or request.session.get('login_next', '')
        if next_url and next_url.startswith('/'):
            return redirect(next_url)
        return redirect('home')
    username = 'tg_{}'.format(tg_id)
    if User.objects.filter(username=username).exists():
        user = User.objects.get(username=username)
        profile, _ = UserProfile.objects.get_or_create(user=user, defaults={})
        profile.telegram_id = int(tg_id)
        profile.save()
        login(request, user, backend='django.contrib.auth.backends.ModelBackend')
        messages.success(request, 'Вы вошли через Telegram.')
        next_url = request.GET.get('next', '') or request.session.get('login_next', '')
        if next_url and next_url.startswith('/'):
            return redirect(next_url)
        return redirect('home')
    else:
        name = (first_name + ' ' + last_name).strip() or username_tg or 'Пользователь'
        user = User(
            username=username,
            email='',
            first_name=first_name or name,
            last_name=last_name,
        )
        user.set_unusable_password()
        user.save()
        UserProfile.objects.create(user=user, telegram_id=int(tg_id))
    login(request, user, backend='django.contrib.auth.backends.ModelBackend')
    messages.success(request, 'Вы зарегистрированы и вошли через Telegram.')
    next_url = request.GET.get('next', '') or request.session.get('login_next', '')
    if next_url and next_url.startswith('/'):
        return redirect(next_url)
    return redirect('home')


@require_POST
def submit_review(request):
    """Оставить отзыв о выполненной записи (только посетители, мастера не могут писать отзывы)"""
    if not request.user.is_authenticated:
        return redirect('master_login')
    if Master.objects.filter(user=request.user).exists():
        messages.error(request, 'Мастера не могут оставлять отзывы')
        return redirect('cabinet')
    appointment_id = request.POST.get('appointment_id')
    rating = request.POST.get('rating')
    text = request.POST.get('text', '').strip()
    if not appointment_id or not rating:
        messages.error(request, 'Укажите оценку')
        return redirect('cabinet')
    try:
        rating = int(rating)
        if rating < 1 or rating > 5:
            raise ValueError('Invalid rating')
    except (ValueError, TypeError):
        messages.error(request, 'Оценка должна быть от 1 до 5')
        return redirect('cabinet')
    apt = get_object_or_404(Appointment, id=appointment_id, user=request.user, status='completed')
    if hasattr(apt, 'review') and apt.review:
        messages.info(request, 'Вы уже оставили отзыв')
        return redirect('cabinet')
    Review.objects.create(appointment=apt, rating=rating, text=text)
    messages.success(request, 'Спасибо за отзыв!')
    return redirect('cabinet')


def cabinet(request):
    """Личный кабинет — роутер: мастер → master_cabinet, клиент → user_cabinet"""
    if not request.user.is_authenticated:
        return redirect('master_login')
    if Master.objects.filter(user=request.user).exists():
        return master_cabinet(request)
    return user_cabinet(request)


def master_cabinet(request):
    """Личный кабинет мастера"""
    master = Master.objects.filter(user=request.user).first()
    if not master:
        return redirect('register_master')
    salon = master.salon
    client_segments = get_master_client_segments(master) if master else {'permanent': [], 'sleeping': [], 'lost': []}
    blacklist = list(SalonBlacklist.objects.filter(salon=salon).order_by('-created_at')) if salon else []
    return render(request, 'cabinet.html', {
        'master': master,
        'salon': salon,
        'clients_permanent': client_segments['permanent'],
        'clients_sleeping': client_segments['sleeping'],
        'clients_lost': client_segments['lost'],
        'blacklist': blacklist,
    })


def user_cabinet(request):
    """Личный кабинет клиента"""
    appointments = Appointment.objects.filter(user=request.user).select_related('master').order_by('-date', '-time')
    return render(request, 'user_cabinet.html', {'appointments': appointments, 'today': timezone.now().date()})


@require_POST
def user_cancel_appointment(request, appointment_id):
    """Клиент отменяет свою запись (только будущие, не выполненные/не отменённые)."""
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
def register_master(request):
    """Регистрация мастера"""
    ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'
    if request.user.is_authenticated and Master.objects.filter(user=request.user).exists():
        return redirect('cabinet')
    if request.method == 'POST':
        form = MasterRegistrationForm(request.POST)
        if form.is_valid():
            try:
                from django.contrib.auth.models import User
                user = User.objects.create_user(
                    username=form.cleaned_data['email'],
                    email=form.cleaned_data['email'],
                    password=form.cleaned_data['password'],
                    first_name=form.cleaned_data['name'],
                )
                master = Master.objects.create(
                    user=user,
                    name=form.cleaned_data['name'],
                    slug=form.cleaned_data.get('slug') or None,
                    specialty=form.cleaned_data.get('specialty', ''),
                    phone=form.cleaned_data.get('phone', ''),
                )
                login(request, user)
                return JsonResponse({'ok': True, 'redirect': '/cabinet/'}) if ajax else redirect('cabinet')
            except Exception as e:
                err = str(e) if e else 'Ошибка при создании аккаунта.'
                if 'unique' in err.lower() or 'already exists' in err.lower() or 'уже' in err.lower():
                    err = 'Такой email или ссылка на профиль уже заняты. Проверьте данные.'
                return JsonResponse({'ok': False, 'error': err}) if ajax else render(request, 'register_master.html', {'form': form, 'error': err})
        err = '; '.join(e for f in form.errors.values() for e in f) if form.errors else 'Проверьте данные'
        return JsonResponse({'ok': False, 'error': err}) if ajax else render(request, 'register_master.html', {'form': form})
    return render(request, 'register_master.html', {'form': MasterRegistrationForm()})


def master_profile(request, slug):
    """Профиль мастера по slug"""
    master = get_object_or_404(Master, slug=slug)
    services = master.services.all() if master.services.exists() else []
    if not services and master.salon:
        services = Service.objects.filter(salon=master.salon)
    return render(request, 'master_profile.html', {'master': master, 'services': services})


# --- Create Salon Wizard ---
@login_required
def my_salon_entry(request):
    """
    Точка входа по клику «Мой салон».
    - Если пользователь уже мастер с салоном → страница салона.
    - Если мастер без салона → запуск мастера на воронку создания салона.
    - Если обычный клиент → создаём Master, привязываем к его аккаунту и запускаем воронку создания салона.
    """
    master = Master.objects.filter(user=request.user).first()
    if master and master.salon:
        return redirect('salon_detail', slug=master.salon.slug)
    if not master:
        profile = UserProfile.objects.filter(user=request.user).first()
        display_name = (
            request.user.get_full_name()
            or request.user.first_name
            or request.user.email
            or 'Мастер'
        )
        master = Master.objects.create(
            user=request.user,
            name=display_name,
            phone=(profile.phone if profile else '') or '',
        )
    # На этом этапе мастер точно есть, но салона ещё нет — запускаем мастер создания салона
    return redirect('create_salon_step_sphere')


def create_salon_step_sphere(request):
    """Шаг 1: выбор сферы"""
    if not request.user.is_authenticated:
        return redirect('master_login')
    if request.method == 'POST':
        sphere_id = request.POST.get('sphere_id')
        if sphere_id:
            request.session['create_salon_sphere_id'] = int(sphere_id)
            return redirect('create_salon_step_specializations')
    spheres = SalonSphere.objects.all().order_by('order', 'name')
    return render(request, 'create_salon_step_sphere.html', {'spheres': spheres})


def create_salon_step_specializations(request):
    """Шаг 2: выбор специализаций"""
    if not request.user.is_authenticated:
        return redirect('master_login')
    sphere_id = request.session.get('create_salon_sphere_id')
    if not sphere_id:
        return redirect('create_salon_step_sphere')
    sphere = get_object_or_404(SalonSphere, id=sphere_id)
    specializations = SalonSpecialization.objects.filter(sphere=sphere).order_by('order', 'name')
    if request.method == 'POST':
        spec_ids = request.POST.getlist('specializations')
        request.session['create_salon_spec_ids'] = [int(x) for x in spec_ids if x.isdigit()]
        return redirect('create_salon_step_business')
    return render(request, 'create_salon_step_specializations.html', {
        'sphere': sphere,
        'specializations': specializations,
    })


def create_salon_step_business(request):
    """Шаг 3: основная информация о салоне"""
    if not request.user.is_authenticated:
        return redirect('master_login')
    sphere_id = request.session.get('create_salon_sphere_id')
    spec_ids = request.session.get('create_salon_spec_ids', [])
    if not sphere_id:
        return redirect('create_salon_step_sphere')
    sphere = get_object_or_404(SalonSphere, id=sphere_id)
    if request.method == 'POST':
        form = CreateSalonBusinessForm(request.POST)
        if form.is_valid():
            import uuid
            slug = str(uuid.uuid4())[:8]
            address_parts = [
                form.cleaned_data.get('city', ''),
                form.cleaned_data.get('street', ''),
                form.cleaned_data.get('house', ''),
            ]
            address = ', '.join(p for p in address_parts if p)
            salon = Salon.objects.create(
                name=form.cleaned_data['salon_name'],
                slug=slug,
                description='',
                address=address,
                owner=request.user,
                sphere=sphere,
            )
            if spec_ids:
                specs = SalonSpecialization.objects.filter(id__in=spec_ids)
                salon.specializations.set(specs)
            master = Master.objects.filter(user=request.user).first()
            if master:
                master.salon = salon
                master.save()
            for k in ['create_salon_sphere_id', 'create_salon_spec_ids']:
                request.session.pop(k, None)
            messages.success(request, 'Салон успешно создан!')
            return redirect('cabinet')
        return render(request, 'create_salon_step_business.html', {'form': form, 'sphere': sphere})
    return render(request, 'create_salon_step_business.html', {
        'form': CreateSalonBusinessForm(),
        'sphere': sphere,
    })


@require_POST
@csrf_exempt
def create_appointment(request):
    """API: создание записи (для AJAX)"""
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
    """API: свободные и занятые слоты времени мастера на дату (для модалки записи)."""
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
    # Длительность брони в минутах: из GET duration или по выбранным услугам (service_ids через запятую)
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


# --- Messages ---
def _get_master(request):
    """Получить мастера текущего пользователя"""
    if not request.user.is_authenticated:
        return None
    return Master.objects.filter(user=request.user).first()


@require_http_methods(["GET", "POST"])
def cabinet_edit_master_services(request, master_id):
    """Редактирование услуг конкретного мастера (в рамках салона)."""
    my_master = _get_master(request)
    if not my_master or not my_master.salon:
        return redirect('cabinet')
    salon = my_master.salon
    master = get_object_or_404(Master, id=master_id, salon=salon)
    can_edit = is_salon_owner(request.user, salon) or master.id == my_master.id
    if not can_edit:
        messages.error(request, 'Редактировать услуги мастера может только владелец салона или сам мастер')
        return redirect('cabinet_edit_salon')
    services = Service.objects.filter(salon=salon).order_by('name')
    if request.method == 'POST':
        selected_ids = request.POST.getlist('services')
        selected_services = services.filter(id__in=selected_ids)
        master.services.set(selected_services)
        messages.success(request, 'Список услуг мастера обновлён')
        return redirect('cabinet_edit_master_services', master_id=master.id)
    current_ids = set(master.services.values_list('id', flat=True))
    return render(request, 'cabinet_edit_master_services.html', {
        'salon': salon,
        'master': master,
        'services': services,
        'current_ids': current_ids,
    })


# --- Cabinet Journal ---
def _time_slots(work_from, work_to, step_minutes=30):
    """Список слотов времени с шагом 30 минут от work_from до work_to (не включая)."""
    slots = []
    dt = datetime.combine(date.today(), work_from)
    end_dt = datetime.combine(date.today(), work_to)
    while dt < end_dt:
        slots.append(dt.time().strftime('%H:%M'))
        dt += timedelta(minutes=step_minutes)
    return slots


@require_http_methods(["GET", "POST"])
def cabinet_journal(request):
    """Журнал записей — календарь по выбранному мастеру (месяц/неделя), рабочие часы, выходные"""
    my_master = _get_master(request)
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

    import calendar
    import json
    today = date.today()
    view_mode = request.GET.get('view', 'month').strip().lower()
    if view_mode not in ('month', 'week'):
        view_mode = 'month'

    # Недельный вид: week_start = понедельник выбранной недели
    week_start = today
    if view_mode == 'week':
        week_param = request.GET.get('week', '').strip()
        if week_param:
            try:
                from datetime import datetime as dt_parse
                week_start = dt_parse.strptime(week_param, '%Y-%m-%d').date()
            except ValueError:
                pass
        # Понедельник недели
        week_start = week_start - timedelta(days=week_start.weekday())
        week_dates = [week_start + timedelta(days=i) for i in range(7)]
        weekday_names = ['Понедельник', 'Вторник', 'Среда', 'Четверг', 'Пятница', 'Суббота', 'Воскресенье']
        month_names_short = ['', 'Янв', 'Фев', 'Мар', 'Апр', 'Май', 'Июн', 'Июл', 'Авг', 'Сен', 'Окт', 'Ноя', 'Дек']
        week_dates_data = []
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
        date_range = (week_start, week_end)
        apts_week = Appointment.objects.filter(
            master=master,
            date__gte=week_start,
            date__lte=week_end,
        ).exclude(status='cancelled').order_by('date', 'time')
        appointments_week = []
        week_appointments_by_date = {}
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
        prev_week = week_start - timedelta(days=7)
        next_week = week_start + timedelta(days=7)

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
    # Перерывы мастера по датам (обед и т.п.) для отображения в попапе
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
        # Перерывы для недельного вида + ячейки сетки, попадающие в перерыв (для жёлтой подсветки)
        breaks_week = MasterBreak.objects.filter(master=master, date__gte=week_start, date__lte=week_end).order_by('date', 'time_from')
        breaks_by_date_week = {}
        break_cells_week = {}  # date_str -> { time_slot: True } для ячеек в перерыве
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
            'prev_week': prev_week.isoformat(),
            'next_week': next_week.isoformat(),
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
    """Мастер создаёт новую запись прямо из журнала."""
    master = _get_master(request)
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


@require_GET
def cabinet_search_clients(request):
    """Поиск клиентов мастера по номеру телефона (для подсказок при вводе телефона)."""
    master = _get_master(request)
    if not master:
        return JsonResponse({'results': []}, status=403)
    query = (request.GET.get('q') or '').strip()
    if not query:
        return JsonResponse({'results': []})
    digits = normalize_phone(query)
    # Минимум 5 цифр перед тем, как начинать предлагать варианты
    if len(digits) < 5:
        return JsonResponse({'results': []})
    # Берём недавние записи этого мастера и ищем совпадения по началу нормализованного номера
    apts = Appointment.objects.filter(master=master).order_by('-date', '-time')[:500]
    seen = set()
    results = []
    for a in apts:
        norm = normalize_phone(a.client_phone or '')
        if not norm or len(norm) < len(digits):
            continue
        if not norm.startswith(digits):
            continue
        if norm in seen:
            continue
        seen.add(norm)
        results.append({
            'phone': a.client_phone,
            'name': a.client_name,
        })
        if len(results) >= 5:
            break
    return JsonResponse({'results': results})


# --- Cabinet Edit Salon ---
@require_http_methods(["GET", "POST"])
def cabinet_edit_salon(request):
    """Редактирование салона (включая добавление мастеров и услуг). Владелец — всё, мастер — только свои услуги."""
    master = _get_master(request)
    if not master or not master.salon:
        return redirect('cabinet')
    salon = master.salon
    can_edit_salon = is_salon_owner(request.user, salon)
    masters_list = Master.objects.filter(salon=salon)
    services_list = Service.objects.filter(salon=salon)
    master_works = MasterWork.objects.filter(master=master).order_by('order', 'id')
    add_master_form = AddMasterToSalonForm(salon=salon)
    add_service_form = MasterServiceForm()
    add_work_form = MasterWorkForm()
    if request.method == 'POST':
        form_type = request.POST.get('form_type', 'edit')
        if form_type == 'delete_work':
            work_id = request.POST.get('work_id')
            if work_id:
                work = MasterWork.objects.filter(id=work_id, master=master).first()
                if work:
                    work.delete()
                    messages.success(request, 'Работа удалена')
            return redirect('cabinet_edit_salon')
        if form_type == 'add_work':
            add_work_form = MasterWorkForm(request.POST, request.FILES)
            if add_work_form.is_valid():
                work = add_work_form.save(commit=False)
                work.master = master
                work.save()
                messages.success(request, 'Работа добавлена в портфолио')
                return redirect('cabinet_edit_salon')
        elif form_type == 'add_master':
            if not can_edit_salon:
                messages.error(request, 'Добавлять мастеров может только владелец салона')
                return redirect('cabinet_edit_salon')
            add_master_form = AddMasterToSalonForm(request.POST, salon=salon)
            if add_master_form.is_valid():
                new_master = Master.objects.create(
                    salon=salon,
                    name=add_master_form.cleaned_data['name'],
                    slug=add_master_form.cleaned_data.get('slug') or None,
                    specialty=add_master_form.cleaned_data.get('specialty', ''),
                    phone=add_master_form.cleaned_data.get('phone', ''),
                )
                messages.success(request, f'Мастер {new_master.name} добавлен')
                return redirect('cabinet_edit_salon')
        elif form_type == 'add_service':
            add_service_form = MasterServiceForm(request.POST, request.FILES)
            if add_service_form.is_valid():
                svc = add_service_form.save(commit=False)
                svc.salon = salon
                svc.save()
                master.services.add(svc)
                messages.success(request, 'Услуга добавлена')
                return redirect('cabinet_edit_salon')
        else:
            if not can_edit_salon:
                messages.error(request, 'Редактировать данные салона может только владелец')
                return redirect('cabinet_edit_salon')
            name = request.POST.get('name', '').strip()
            address = request.POST.get('address', '').strip()
            description = request.POST.get('description', '').strip()
            telegram = request.POST.get('telegram', '').strip()
            if name:
                salon.name = name
                salon.address = address
                salon.description = description
                salon.telegram = telegram
                salon.save()
                messages.success(request, 'Салон обновлён')
                return redirect('cabinet_edit_salon')
    return render(request, 'cabinet_edit_salon.html', {
        'salon': salon,
        'master': master,
        'can_edit_salon': can_edit_salon,
        'masters_list': masters_list,
        'services_list': services_list,
        'master_works': master_works,
        'add_master_form': add_master_form,
        'add_service_form': add_service_form,
        'add_work_form': add_work_form,
    })


# --- Cabinet Edit/Delete/Complete Appointment ---
@require_http_methods(["GET", "POST"])
def cabinet_edit_appointment(request, appointment_id):
    """Редактирование записи мастером"""
    master = _get_master(request)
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


def _safe_journal_redirect(next_url):
    """Редирект в журнал: next_url допустим только если путь /cabinet/journal/."""
    if next_url and next_url.startswith('/cabinet/journal'):
        return next_url
    return None


@require_POST
def cabinet_delete_appointment(request, appointment_id):
    """Отмена записи мастером"""
    master = _get_master(request)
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
    """Отметить запись как выполненную"""
    master = _get_master(request)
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
    """Отметить запись: клиент не явился"""
    master = _get_master(request)
    if not master:
        return redirect('register_master')
    apt = get_object_or_404(Appointment, id=appointment_id, master=master)
    apt.status = 'no_show'
    apt.save()
    messages.success(request, 'Запись отмечена: клиент не явился')
    next_url = _safe_journal_redirect(request.POST.get('next', '').strip())
    return redirect(next_url) if next_url else redirect('cabinet_journal')


@require_POST
def cabinet_add_break(request):
    """Добавить перерыв (обед и т.п.) на дату."""
    master = _get_master(request)
    if not master:
        return redirect('register_master')
    date_str = request.POST.get('date', '').strip()
    time_from_str = request.POST.get('time_from', '').strip()
    time_to_str = request.POST.get('time_to', '').strip()
    if not all([date_str, time_from_str, time_to_str]):
        messages.error(request, 'Укажите дату, начало и конец перерыва')
        next_url = _safe_journal_redirect(request.POST.get('next', '').strip())
        return redirect(next_url) if next_url else redirect('cabinet_journal')
    try:
        from datetime import datetime as dt_parse
        break_date = dt_parse.strptime(date_str, '%Y-%m-%d').date()
        time_from = dt_parse.strptime(time_from_str, '%H:%M').time()
        time_to = dt_parse.strptime(time_to_str, '%H:%M').time()
        if time_to <= time_from:
            messages.error(request, 'Конец перерыва должен быть позже начала')
        else:
            MasterBreak.objects.create(master=master, date=break_date, time_from=time_from, time_to=time_to)
            messages.success(request, 'Перерыв добавлен')
    except ValueError:
        messages.error(request, 'Неверный формат даты или времени')
    next_url = _safe_journal_redirect(request.POST.get('next', '').strip())
    return redirect(next_url) if next_url else redirect('cabinet_journal')


@require_POST
def cabinet_remove_break(request, break_id):
    """Удалить перерыв."""
    master = _get_master(request)
    if not master:
        return redirect('register_master')
    br = get_object_or_404(MasterBreak, id=break_id, master=master)
    br.delete()
    messages.success(request, 'Перерыв удалён')
    next_url = _safe_journal_redirect(request.POST.get('next', '').strip())
    return redirect(next_url) if next_url else redirect('cabinet_journal')


def cabinet_redirect_messages(request, user_id=None):
    """Редирект со старых URL сообщений в кабинет (раздел сообщений удалён)."""
    return redirect('cabinet')


# --- Cabinet Add Master, Services ---
@require_http_methods(["GET", "POST"])
def cabinet_add_master(request):
    """Добавить мастера в салон (только владелец салона)"""
    master = _get_master(request)
    if not master or not master.salon:
        return redirect('cabinet')
    if not is_salon_owner(request.user, master.salon):
        messages.error(request, 'Добавлять мастеров может только владелец салона')
        return redirect('cabinet')
    if request.method == 'POST':
        form = AddMasterToSalonForm(request.POST, salon=master.salon)
        if form.is_valid():
            new_master = Master.objects.create(
                salon=master.salon,
                name=form.cleaned_data['name'],
                slug=form.cleaned_data.get('slug') or None,
                specialty=form.cleaned_data.get('specialty', ''),
                phone=form.cleaned_data.get('phone', ''),
            )
            messages.success(request, f'Мастер {new_master.name} добавлен')
            return redirect('cabinet_edit_salon')
        return render(request, 'cabinet_add_master.html', {'form': form, 'master': master})
    return render(request, 'cabinet_add_master.html', {'form': AddMasterToSalonForm(salon=master.salon), 'master': master})


@require_http_methods(["GET", "POST"])
def cabinet_add_service(request):
    """Добавить услугу в салон"""
    master = _get_master(request)
    if not master or not master.salon:
        return redirect('cabinet')
    if request.method == 'POST':
        form = MasterServiceForm(request.POST, request.FILES)
        if form.is_valid():
            svc = form.save(commit=False)
            svc.salon = master.salon
            svc.save()
            master.services.add(svc)
            messages.success(request, 'Услуга добавлена')
            return redirect('cabinet_edit_salon')
        return render(request, 'cabinet_add_service.html', {'form': form, 'master': master})
    return render(request, 'cabinet_add_service.html', {'form': MasterServiceForm(), 'master': master})


@require_http_methods(["GET", "POST"])
def cabinet_edit_service(request, service_id):
    """Редактировать услугу"""
    master = _get_master(request)
    if not master or not master.salon:
        return redirect('cabinet')
    svc = get_object_or_404(Service, id=service_id, salon=master.salon)
    if request.method == 'POST':
        form = MasterServiceForm(request.POST, request.FILES, instance=svc)
        if form.is_valid():
            obj = form.save(commit=False)
            if not request.FILES.get('image') and svc.image:
                obj.image = svc.image
            obj.save()
            messages.success(request, 'Услуга обновлена')
            return redirect('cabinet')
        return render(request, 'cabinet_edit_service.html', {'form': form, 'service': svc, 'master': master})
    return render(request, 'cabinet_edit_service.html', {
        'form': MasterServiceForm(instance=svc),
        'service': svc,
        'master': master,
    })


@require_POST
def cabinet_remove_service(request, service_id):
    """Удалить услугу из салона (убирает из списка услуг салона и у всех мастеров)"""
    master = _get_master(request)
    if not master or not master.salon:
        return redirect('cabinet')
    svc = get_object_or_404(Service, id=service_id, salon=master.salon)
    svc.delete()
    messages.success(request, 'Услуга удалена')
    return redirect('cabinet_edit_salon')


@require_POST
def cabinet_remove_master(request, master_id):
    """Удалить мастера из салона (отвязывает от салона; владелец салона не может удалить себя)."""
    current_master = _get_master(request)
    if not current_master or not current_master.salon:
        return redirect('cabinet')
    salon = current_master.salon
    if not is_salon_owner(request.user, salon):
        messages.error(request, 'Удалять мастеров может только владелец салона')
        return redirect('cabinet_edit_salon')
    master_to_remove = get_object_or_404(Master, id=master_id, salon=salon)
    if salon.owner_id and master_to_remove.user_id == salon.owner_id:
        messages.error(request, 'Нельзя удалить себя из салона')
        return redirect('cabinet_edit_salon')
    master_to_remove.salon = None
    master_to_remove.save()
    messages.success(request, f'Мастер {master_to_remove.name} удалён из салона')
    return redirect('cabinet_edit_salon')


@require_POST
def cabinet_add_blacklist(request):
    """Добавить номер телефона в чёрный список салона."""
    master = _get_master(request)
    if not master or not master.salon:
        return redirect('cabinet')
    phone = (request.POST.get('phone') or '').strip()
    if not phone:
        messages.error(request, 'Укажите номер телефона')
        return redirect('cabinet')
    ok, err = validate_phone(phone, required=True)
    if not ok:
        messages.error(request, err)
        return redirect('cabinet')
    phone_norm = normalize_phone(phone)
    comment = (request.POST.get('comment') or '').strip()[:255]
    obj, created = SalonBlacklist.objects.get_or_create(
        salon=master.salon,
        phone_normalized=phone_norm,
        defaults={'comment': comment}
    )
    if created:
        messages.success(request, f'Номер {phone_norm} добавлен в чёрный список')
    else:
        messages.info(request, 'Этот номер уже в чёрном списке')
    return redirect('cabinet')


@require_POST
def cabinet_remove_blacklist(request, blacklist_id):
    """Удалить номер из чёрного списка салона."""
    master = _get_master(request)
    if not master or not master.salon:
        return redirect('cabinet')
    entry = get_object_or_404(SalonBlacklist, id=blacklist_id, salon=master.salon)
    entry.delete()
    messages.success(request, 'Номер удалён из чёрного списка')
    return redirect('cabinet')


# --- Cabinet Finances ---
def cabinet_finances(request):
    """Финансы салона: общий доход и по каждому мастеру"""
    master = _get_master(request)
    if not master or not master.salon:
        return redirect('cabinet')
    salon = master.salon
    salon_masters = Master.objects.filter(salon=salon).order_by('name')
    # Фильтр по мастеру (для просмотра прибыли конкретного)
    master_id = request.GET.get('master_id', '').strip()
    selected_master = None
    if master_id:
        try:
            mid = int(master_id)
            selected_master = salon_masters.filter(id=mid).first()
        except ValueError:
            pass
    # Записи салона (все мастера)
    salon_appointments = Appointment.objects.filter(master__salon=salon)
    completed_all = salon_appointments.filter(status='completed')
    future_all = salon_appointments.filter(date__gte=date.today()).exclude(status='cancelled')
    total_income_all = sum(a.total_price for a in completed_all)
    future_income_all = sum(a.total_price for a in future_all)
    # По каждому мастеру: прибыль (выполненные) и будущие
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
    # Список выполненных для отображения (все или по выбранному мастеру)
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


# --- Cabinet Stats / Analytics ---
def cabinet_stats(request):
    """Статистика и аналитика: записи за период, явка/отмены, популярные услуги, загрузка по дням и времени"""
    master = _get_master(request)
    if not master or not master.salon:
        return redirect('cabinet')
    salon = master.salon
    salon_masters = Master.objects.filter(salon=salon).order_by('name')

    # Период: по умолчанию последние 30 дней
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

    # Даты для кнопок «текущий месяц» и «предыдущий месяц»
    first_day_cur = today.replace(day=1)
    last_day_prev = first_day_cur - timedelta(days=1)
    first_day_prev = last_day_prev.replace(day=1)

    # Фильтр по мастеру (как в финансах)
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
    resolved_count = completed_count + cancelled_count  # для расчёта процентов явки/отмен
    show_pct = round(completed_count / resolved_count * 100, 1) if resolved_count else 0
    cancel_pct = round(cancelled_count / resolved_count * 100, 1) if resolved_count else 0

    # Популярные услуги за период (только выполненные записи)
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

    # Загрузка по дням недели (1=Пн .. 7=Вс)
    by_weekday_qs = (
        base_qs.annotate(wd=ExtractIsoWeekDay('date'))
        .values('wd')
        .annotate(cnt=Count('id'))
        .order_by('wd')
    )
    weekday_names = {1: 'Пн', 2: 'Вт', 3: 'Ср', 4: 'Чт', 5: 'Пт', 6: 'Сб', 7: 'Вс'}
    by_weekday = [{'day': weekday_names.get(r['wd'], str(r['wd'])), 'count': r['cnt']} for r in by_weekday_qs]
    max_weekday_count = max((w['count'] for w in by_weekday), default=1)

    # Загрузка по времени суток (час 0–23)
    by_hour_qs = (
        base_qs.annotate(h=ExtractHour('time'))
        .values('h')
        .annotate(cnt=Count('id'))
        .order_by('h')
    )
    by_hour = [{'hour': r['h'], 'count': r['cnt']} for r in by_hour_qs]
    max_hour_count = max((h['count'] for h in by_hour), default=1)

    # Определяем активную вкладку периода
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


# --- Uploads ---
@require_POST
def upload_avatar(request):
    """Загрузка аватара клиента"""
    if not request.user.is_authenticated:
        return redirect('master_login')
    avatar = request.FILES.get('avatar')
    if avatar:
        profile, _ = UserProfile.objects.get_or_create(user=request.user, defaults={})
        profile.avatar = avatar
        profile.save()
    return redirect('cabinet')


@require_POST
def upload_salon_photo(request):
    """Загрузка фото салона"""
    master = _get_master(request)
    if not master or not master.salon:
        return redirect('cabinet')
    photo = request.FILES.get('photo') or request.FILES.get('salon_photo')
    if photo:
        master.salon.image = photo
        master.salon.save()
    return redirect('cabinet_edit_salon')


@require_POST
def upload_master_photo(request):
    """Загрузка фото мастера"""
    master = _get_master(request)
    if not master:
        return redirect('register_master')
    photo = request.FILES.get('photo') or request.FILES.get('master_photo')
    if photo:
        master.photo = photo
        master.save()
    return redirect('cabinet')


# --- Working Hours, Day Off ---
@require_http_methods(["GET", "POST"])
def cabinet_working_hours(request):
    """Настройка рабочего времени"""
    master = _get_master(request)
    if not master:
        return redirect('register_master')
    if request.method == 'POST':
        form = MasterWorkingHoursForm(request.POST)
        if form.is_valid():
            master.work_from = form.cleaned_data['work_from']
            master.work_to = form.cleaned_data['work_to']
            master.save()
            messages.success(request, 'Расписание обновлено')
            return redirect('cabinet')
    form = MasterWorkingHoursForm(initial={'work_from': master.work_from, 'work_to': master.work_to})
    return render(request, 'cabinet_working_hours.html', {'form': form, 'master': master})


@require_POST
def cabinet_toggle_day_off(request):
    """Переключить выходной день"""
    master = _get_master(request)
    if not master:
        return JsonResponse({'error': 'Unauthorized'}, status=401)
    from django.utils.dateparse import parse_date
    date_str = request.POST.get('date')
    if not date_str:
        return JsonResponse({'error': 'No date'}, status=400)
    d = parse_date(date_str)
    if not d:
        return JsonResponse({'error': 'Invalid date'}, status=400)
    obj, created = MasterDayOff.objects.get_or_create(master=master, date=d)
    if not created:
        obj.delete()
        return JsonResponse({'is_off': False})
    return JsonResponse({'is_off': True})


# --- Custom error pages ---
def page_not_found_view(request, exception):
    """Кастомная страница 404."""
    return render(request, '404.html', status=404)


def server_error_view(request):
    """Кастомная страница 500."""
    return render(request, '500.html', status=500)
