from django.db import models
from django.conf import settings
from django.utils import timezone
from datetime import time


class SalonSphere(models.Model):
    name = models.CharField(max_length=100, verbose_name='Название')
    slug = models.SlugField(max_length=50, unique=True, verbose_name='Ссылка')
    description = models.CharField(max_length=255, blank=True, verbose_name='Описание')
    icon = models.CharField(max_length=50, blank=True, verbose_name='Иконка/эмодзи')
    order = models.PositiveSmallIntegerField(default=0, verbose_name='Порядок')

    class Meta:
        ordering = ['order', 'name']
        verbose_name = 'Сфера деятельности'
        verbose_name_plural = 'Сферы деятельности'

    def __str__(self):
        return self.name


class SalonSpecialization(models.Model):
    sphere = models.ForeignKey(SalonSphere, on_delete=models.CASCADE, related_name='specializations', verbose_name='Сфера')
    name = models.CharField(max_length=150, verbose_name='Название')
    slug = models.SlugField(max_length=80, verbose_name='Ссылка')
    order = models.PositiveSmallIntegerField(default=0, verbose_name='Порядок')

    class Meta:
        ordering = ['sphere', 'order', 'name']
        unique_together = [['sphere', 'slug']]
        verbose_name = 'Специализация'
        verbose_name_plural = 'Специализации'

    def __str__(self):
        return f"{self.sphere.name} — {self.name}"


class Salon(models.Model):
    name = models.CharField(max_length=150, verbose_name='Название')
    slug = models.SlugField(max_length=100, unique=True, verbose_name='Ссылка')
    description = models.TextField(blank=True, verbose_name='Описание')
    address = models.CharField(max_length=255, blank=True, verbose_name='Адрес')
    latitude = models.FloatField(null=True, blank=True, verbose_name='Широта (для карты)')
    longitude = models.FloatField(null=True, blank=True, verbose_name='Долгота (для карты)')
    telegram = models.CharField(max_length=200, blank=True, verbose_name='Telegram (username или ссылка)')
    image = models.ImageField(upload_to='salons/', blank=True, null=True, verbose_name='Фото салона')
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='owned_salons', verbose_name='Владелец')
    sphere = models.ForeignKey(SalonSphere, on_delete=models.SET_NULL, null=True, blank=True, related_name='salons', verbose_name='Сфера деятельности')
    specializations = models.ManyToManyField(SalonSpecialization, related_name='salons', blank=True, verbose_name='Специализации')

    def __str__(self):
        return self.name


class UserProfile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='profile')
    phone = models.CharField(max_length=20, blank=True)
    avatar = models.ImageField(upload_to='avatars/', blank=True, null=True, verbose_name='Аватар')
    telegram_id = models.BigIntegerField(unique=True, null=True, blank=True, verbose_name='Telegram ID')

    def __str__(self):
        return self.user.get_full_name() or self.user.email


class Master(models.Model):
    salon = models.ForeignKey(Salon, on_delete=models.CASCADE, related_name='masters', null=True, blank=True, verbose_name='Салон')
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True, related_name='master_profile', verbose_name='Аккаунт')
    name = models.CharField(max_length=100)
    slug = models.SlugField(max_length=100, unique=True, blank=True, null=True, verbose_name='Ссылка на профиль')
    specialty = models.CharField(max_length=150, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    description = models.TextField(blank=True, verbose_name='О себе')
    experience_years = models.PositiveSmallIntegerField(default=0, blank=True)
    photo = models.ImageField(upload_to='masters/', blank=True, null=True)
    services = models.ManyToManyField('Service', related_name='masters', blank=True, verbose_name='Оказываемые услуги')
    work_from = models.TimeField(default=time(9, 0), verbose_name='Работа с')
    work_to = models.TimeField(default=time(18, 0), verbose_name='Работа до')

    def __str__(self):
        return self.name


class MasterWork(models.Model):
    """Работа мастера (портфолио) — фото для страницы салона"""
    master = models.ForeignKey(Master, on_delete=models.CASCADE, related_name='works', verbose_name='Мастер')
    image = models.ImageField(upload_to='master_works/', verbose_name='Фото')
    title = models.CharField(max_length=150, blank=True, verbose_name='Подпись')
    order = models.PositiveSmallIntegerField(default=0, verbose_name='Порядок')

    class Meta:
        ordering = ['master', 'order', 'id']
        verbose_name = 'Работа мастера'
        verbose_name_plural = 'Работы мастера'

    def __str__(self):
        return self.title or f'Работа {self.master.name}'


class MasterDayOff(models.Model):
    master = models.ForeignKey(Master, on_delete=models.CASCADE, related_name='days_off', verbose_name='Мастер')
    date = models.DateField(verbose_name='Дата')

    class Meta:
        unique_together = [['master', 'date']]
        verbose_name = 'Выходной день'
        verbose_name_plural = 'Выходные дни'
        ordering = ['date']

    def __str__(self):
        return f"{self.master.name} — {self.date}"


class MasterBreak(models.Model):
    """Перерыв мастера (обед и т.п.) — на это время нельзя записаться"""
    master = models.ForeignKey(Master, on_delete=models.CASCADE, related_name='breaks', verbose_name='Мастер')
    date = models.DateField(verbose_name='Дата')
    time_from = models.TimeField(verbose_name='Начало')
    time_to = models.TimeField(verbose_name='Конец')

    class Meta:
        verbose_name = 'Перерыв'
        verbose_name_plural = 'Перерывы'
        ordering = ['date', 'time_from']

    def __str__(self):
        return f"{self.master.name} — {self.date} {self.time_from}–{self.time_to}"


class Service(models.Model):
    salon = models.ForeignKey(Salon, on_delete=models.CASCADE, related_name='services', null=True, blank=True, verbose_name='Салон')
    name = models.CharField(max_length=150)
    price = models.DecimalField(max_digits=8, decimal_places=0, default=0)
    duration_minutes = models.PositiveIntegerField(default=60)
    image = models.ImageField(upload_to='services/', blank=True, null=True)

    def __str__(self):
        return f"{self.name} — {self.price} ₽"


class Appointment(models.Model):
    master = models.ForeignKey(Master, on_delete=models.CASCADE, related_name='appointments')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='appointments', verbose_name='Клиент')
    client_name = models.CharField(max_length=100)
    client_phone = models.CharField(max_length=20)
    date = models.DateField()
    time = models.TimeField()
    services = models.ManyToManyField(Service, related_name='appointments', blank=True)
    total_price = models.DecimalField(max_digits=10, decimal_places=0, default=0)
    comment = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    status = models.CharField(
        max_length=20,
        choices=[
            ('new', 'Новая'),
            ('confirmed', 'Подтверждена'),
            ('completed', 'Выполнена'),
            ('cancelled', 'Отменена'),
            ('no_show', 'Не явился'),
        ],
        default='new'
    )

    def __str__(self):
        return f"{self.client_name} → {self.master} {self.date} {self.time}"


class Review(models.Model):
    """Отзыв клиента о выполненной записи"""
    appointment = models.OneToOneField(Appointment, on_delete=models.CASCADE, related_name='review', verbose_name='Запись')
    rating = models.PositiveSmallIntegerField(verbose_name='Оценка', choices=[(i, str(i)) for i in range(1, 6)])
    text = models.TextField(blank=True, verbose_name='Текст отзыва')
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = 'Отзыв'
        verbose_name_plural = 'Отзывы'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.appointment.client_name} — {self.rating}★'


class SalonBlacklist(models.Model):
    """Чёрный список салона — номера телефонов, которым запрещена запись."""
    salon = models.ForeignKey(Salon, on_delete=models.CASCADE, related_name='blacklist', verbose_name='Салон')
    phone_normalized = models.CharField(max_length=20, verbose_name='Телефон (нормализованный)')
    comment = models.CharField(max_length=255, blank=True, verbose_name='Комментарий')
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = 'Чёрный список'
        verbose_name_plural = 'Чёрные списки'
        unique_together = [['salon', 'phone_normalized']]
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.salon.name} — {self.phone_normalized}'
