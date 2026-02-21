from django.contrib import admin
from .models import Master, MasterBreak, MasterWork, Salon, Service, Appointment, UserProfile, Review, SalonSphere, SalonSpecialization, MasterDayOff


@admin.register(Salon)
class SalonAdmin(admin.ModelAdmin):
    list_display = ['name', 'address', 'latitude', 'longitude']
    list_editable = ['latitude', 'longitude']
    list_filter = []
    search_fields = ['name', 'address']


admin.site.register(SalonSphere)
admin.site.register(SalonSpecialization)
admin.site.register(Master)
admin.site.register(MasterWork)
admin.site.register(MasterDayOff)
admin.site.register(MasterBreak)
admin.site.register(Service)
admin.site.register(Appointment)
admin.site.register(UserProfile)
admin.site.register(Review)
