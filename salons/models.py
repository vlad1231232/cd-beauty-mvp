from datetime import time

from django.conf import settings
from django.db import models
from django.utils import timezone


class SalonSphere(models.Model):
    name = models.CharField(max_length=100, verbose_name='Название')
    slug = models.SlugField(max_length=50, unique=True, verbose_name='Ссылка')
    description = models.CharField(max_length=255, blank=True, verbose_name='Описание')
    icon = models.CharField(max_length=50, blank=True, verbose_name='Иконка/эмодзи')
    order = models.PositiveSmallIntegerField(default=0, verbose_name='Порядок')

    class Meta:
        db_table = 'bookings_salonsphere'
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
        db_table = 'bookings_salonspecialization'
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

    class Meta:
        db_table = 'bookings_salon'
        verbose_name = 'Салон'
        verbose_name_plural = 'Салоны'

    def __str__(self):
        return self.name


class SalonPhoto(models.Model):
    salon = models.ForeignKey(Salon, on_delete=models.CASCADE, related_name='photos')
    image = models.ImageField(upload_to='salon_photos/', verbose_name='Фото')
    order = models.PositiveSmallIntegerField(default=0, verbose_name='Порядок')

    class Meta:
        db_table = 'bookings_salonphoto'
        ordering = ['salon', 'order', 'id']
        verbose_name = 'Фото салона'
        verbose_name_plural = 'Фото салона'

    def __str__(self):
        return f'{self.salon.name} — фото {self.order}'


class SalonBlacklist(models.Model):
    salon = models.ForeignKey(Salon, on_delete=models.CASCADE, related_name='blacklist', verbose_name='Салон')
    phone_normalized = models.CharField(max_length=20, verbose_name='Телефон (нормализованный)')
    comment = models.CharField(max_length=255, blank=True, verbose_name='Комментарий')
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'bookings_salonblacklist'
        verbose_name = 'Чёрный список'
        verbose_name_plural = 'Чёрные списки'
        unique_together = [['salon', 'phone_normalized']]
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.salon.name} — {self.phone_normalized}'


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
    services = models.ManyToManyField(
        'services.Service',
        through='MasterServiceThrough',
        related_name='masters',
        blank=True,
        verbose_name='Оказываемые услуги',
    )
    work_from = models.TimeField(default=time(9, 0), verbose_name='Работа с')
    work_to = models.TimeField(default=time(18, 0), verbose_name='Работа до')

    class Meta:
        db_table = 'bookings_master'
        verbose_name = 'Мастер'
        verbose_name_plural = 'Мастера'

    def __str__(self):
        return self.name


class MasterServiceThrough(models.Model):
    """Связь мастер–услуга (таблица bookings_master_services)."""
    master = models.ForeignKey(Master, on_delete=models.CASCADE, db_column='master_id')
    service = models.ForeignKey('services.Service', on_delete=models.CASCADE, db_column='service_id')

    class Meta:
        db_table = 'bookings_master_services'
        unique_together = [['master', 'service']]


class MasterWork(models.Model):
    master = models.ForeignKey(Master, on_delete=models.CASCADE, related_name='works', verbose_name='Мастер')
    image = models.ImageField(upload_to='master_works/', verbose_name='Фото')
    title = models.CharField(max_length=150, blank=True, verbose_name='Подпись')
    order = models.PositiveSmallIntegerField(default=0, verbose_name='Порядок')

    class Meta:
        db_table = 'bookings_masterwork'
        ordering = ['master', 'order', 'id']
        verbose_name = 'Работа мастера'
        verbose_name_plural = 'Работы мастера'

    def __str__(self):
        return self.title or f'Работа {self.master.name}'


class MasterDayOff(models.Model):
    master = models.ForeignKey(Master, on_delete=models.CASCADE, related_name='days_off', verbose_name='Мастер')
    date = models.DateField(verbose_name='Дата')

    class Meta:
        db_table = 'bookings_masterdayoff'
        unique_together = [['master', 'date']]
        verbose_name = 'Выходной день'
        verbose_name_plural = 'Выходные дни'
        ordering = ['date']

    def __str__(self):
        return f"{self.master.name} — {self.date}"


class MasterBreak(models.Model):
    master = models.ForeignKey(Master, on_delete=models.CASCADE, related_name='breaks', verbose_name='Мастер')
    date = models.DateField(verbose_name='Дата')
    time_from = models.TimeField(verbose_name='Начало')
    time_to = models.TimeField(verbose_name='Конец')

    class Meta:
        db_table = 'bookings_masterbreak'
        verbose_name = 'Перерыв'
        verbose_name_plural = 'Перерывы'
        ordering = ['date', 'time_from']

    def __str__(self):
        return f"{self.master.name} — {self.date} {self.time_from}–{self.time_to}"
