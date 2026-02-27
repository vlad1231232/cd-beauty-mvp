from django.http import JsonResponse
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.views import LoginView
from django.views.decorators.http import require_GET, require_POST, require_http_methods
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.cache import cache_page
from django.urls import reverse_lazy
from django.conf import settings as django_settings
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
import hashlib
import hmac
import json
from datetime import datetime, date, timedelta, time

from django.db.models import Count, Q, Prefetch
from django.db.utils import OperationalError
import json
from django.db.models.functions import ExtractIsoWeekDay, ExtractHour
from django.utils import timezone

from accounts.models import UserProfile
from salons.models import (
    Master, MasterBreak, MasterDayOff, MasterWork, Salon, SalonBlacklist,
    SalonPhoto, SalonSphere, SalonSpecialization,
)
from services.models import Service
from appointments.models import Appointment
from reviews.models import Review
from .forms import CreateSalonBusinessForm, MasterRegistrationForm, AddMasterToSalonForm, MasterServiceForm, MasterWorkForm, AppointmentEditForm, MasterWorkingHoursForm
from .utils import (
    check_slot_available,
    format_phone_pretty,
    get_master_client_segments,
    get_slots_with_availability,
    is_past_slot,
    is_salon_owner,
    normalize_phone,
    safe_journal_redirect,
    validate_phone,
)
from urllib.parse import urlencode
from . import notifications

# Кеш страниц: 5 минут (список салонов, главная, карточка салона)
CACHE_PAGE_TIMEOUT = 300


@cache_page(CACHE_PAGE_TIMEOUT)
def home(request):
    """Главная — список салонов"""
    salons = Salon.objects.prefetch_related('photos').all().order_by('name')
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


@cache_page(CACHE_PAGE_TIMEOUT)
def salon_list_page(request):
    """Страница «Все салоны» — только список салонов с поиском и картой."""
    salons = Salon.objects.prefetch_related('photos').all().order_by('name')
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


@cache_page(CACHE_PAGE_TIMEOUT)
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
    try:
        salon_photos = list(SalonPhoto.objects.filter(salon=salon).order_by('order', 'id')[:4])
    except OperationalError:
        salon_photos = []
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
        'salon_photos': salon_photos,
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
    # Поиск по последним цифрам номера (4 и более)
    phone_end = ''.join(c for c in (request.GET.get('phone_end') or '').strip() if c.isdigit())
    if phone_end:
        def matches_end(c):
            norm = normalize_phone(c.get('client_phone') or '')
            return norm.endswith(phone_end) if norm else False
        client_segments = {
            'permanent': [c for c in client_segments['permanent'] if matches_end(c)],
            'sleeping': [c for c in client_segments['sleeping'] if matches_end(c)],
            'lost': [c for c in client_segments['lost'] if matches_end(c)],
        }
    blacklist = list(SalonBlacklist.objects.filter(salon=salon).order_by('-created_at')) if salon else []
    return render(request, 'cabinet.html', {
        'master': master,
        'salon': salon,
        'clients_permanent': client_segments['permanent'],
        'clients_sleeping': client_segments['sleeping'],
        'clients_lost': client_segments['lost'],
        'blacklist': blacklist,
        'client_search_phone_end': phone_end,
    })


def user_cabinet(request):
    """Личный кабинет клиента"""
    appointments = Appointment.objects.filter(user=request.user).select_related('master').order_by('-date', '-time')
    return render(request, 'user_cabinet.html', {'appointments': appointments, 'today': timezone.now().date()})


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


# (cabinet_journal, cabinet_add_appointment, cabinet_edit/delete/complete/no_show_appointment перенесены в appointments.views)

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
        if form_type == 'delete_salon_photo' and can_edit_salon:
            try:
                photo_id = request.POST.get('photo_id')
                if photo_id:
                    photo = SalonPhoto.objects.filter(id=photo_id, salon=salon).first()
                    if photo:
                        photo.delete()
                        messages.success(request, 'Фото удалено')
            except OperationalError:
                messages.error(request, 'Галерея фото пока недоступна. Выполните: python manage.py migrate')
            return redirect('cabinet_edit_salon')
        if form_type == 'add_salon_photo' and can_edit_salon:
            try:
                count = SalonPhoto.objects.filter(salon=salon).count()
                if count < 4 and request.FILES.get('image'):
                    photo = SalonPhoto.objects.create(salon=salon, image=request.FILES['image'], order=count)
                    if count == 0 and not salon.image:
                        salon.image = photo.image
                        salon.save(update_fields=['image'])
                    messages.success(request, 'Фото добавлено')
                elif count >= 4:
                    messages.error(request, 'Можно добавить не более 4 фото')
            except OperationalError:
                messages.error(request, 'Галерея фото пока недоступна. Выполните: python manage.py migrate')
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
    try:
        salon_photos = list(SalonPhoto.objects.filter(salon=salon).order_by('order', 'id'))
    except OperationalError:
        salon_photos = []
    return render(request, 'cabinet_edit_salon.html', {
        'salon': salon,
        'master': master,
        'can_edit_salon': can_edit_salon,
        'salon_photos': salon_photos,
        'masters_list': masters_list,
        'services_list': services_list,
        'master_works': master_works,
        'add_master_form': add_master_form,
        'add_service_form': add_service_form,
        'add_work_form': add_work_form,
    })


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
        next_url = safe_journal_redirect(request.POST.get('next', '').strip())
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
    next_url = safe_journal_redirect(request.POST.get('next', '').strip())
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
    next_url = safe_journal_redirect(request.POST.get('next', '').strip())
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
