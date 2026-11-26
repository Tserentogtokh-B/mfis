"""Admin registrations for AOI models."""

from django.contrib.gis import admin

from apps.aoi.models import AdminUnit, Aoi


@admin.register(AdminUnit)
class AdminUnitAdmin(admin.GISModelAdmin):
    """Admin units."""

    list_display = ("name_mn", "name_en", "level", "code")
    list_filter = ("level",)
    search_fields = ("name_mn", "name_en", "code")


@admin.register(Aoi)
class AoiAdmin(admin.GISModelAdmin):
    """Areas of interest."""

    list_display = ("name_mn", "source", "is_pilot", "area_ha", "created_at")
    list_filter = ("source", "is_pilot")
