"""
Сигналы приложения: сжатие загруженных фото после сохранения.
"""
from django.db.models.signals import post_save
from django.dispatch import receiver

from .image_utils import compress_image
from accounts.models import UserProfile
from salons.models import Master, MasterWork, Salon, SalonPhoto
from services.models import Service


def _compress_field(instance, field_name):
    field = getattr(instance, field_name, None)
    if not field:
        return
    try:
        path = field.path
    except (ValueError, NotImplementedError):
        return
    if path:
        compress_image(path)


@receiver(post_save, sender=Salon)
def compress_salon_image(sender, instance, **kwargs):
    _compress_field(instance, 'image')


@receiver(post_save, sender=UserProfile)
def compress_profile_avatar(sender, instance, **kwargs):
    _compress_field(instance, 'avatar')


@receiver(post_save, sender=Master)
def compress_master_photo(sender, instance, **kwargs):
    _compress_field(instance, 'photo')


@receiver(post_save, sender=MasterWork)
def compress_master_work_image(sender, instance, **kwargs):
    _compress_field(instance, 'image')


@receiver(post_save, sender=Service)
def compress_service_image(sender, instance, **kwargs):
    _compress_field(instance, 'image')


@receiver(post_save, sender=SalonPhoto)
def compress_salon_photo_image(sender, instance, **kwargs):
    _compress_field(instance, 'image')
