"""Admin registrations for layers."""

from django.contrib import admin

from apps.layers.models import Layer


@admin.register(Layer)
class LayerAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    """Map layers."""

    list_display = ("module", "slug", "year", "title_mn", "dataset_version")
    list_filter = ("module", "year")
