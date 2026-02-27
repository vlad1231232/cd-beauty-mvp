from django.contrib import admin
from .models import (
    SalonSphere, SalonSpecialization, Salon, SalonPhoto, SalonBlacklist,
    Master, MasterServiceThrough, MasterWork, MasterDayOff, MasterBreak,
)


@admin.register(Salon)
class SalonAdmin(admin.ModelAdmin):
    list_display = ['name', 'address', 'latitude', 'longitude']
    list_editable = ['latitude', 'longitude']
    list_filter = []
    search_fields = ['name', 'address']


admin.site.register(SalonSphere)
admin.site.register(SalonSpecialization)
admin.site.register(SalonPhoto)
admin.site.register(SalonBlacklist)
admin.site.register(Master)
admin.site.register(MasterServiceThrough)
admin.site.register(MasterWork)
admin.site.register(MasterDayOff)
admin.site.register(MasterBreak)
