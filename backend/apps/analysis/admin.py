"""Admin registrations for analysis models."""

from django.contrib import admin

from apps.analysis.models import AnalysisRun, ModelRegistry, ReferenceSample, ZonalStat

admin.site.register(AnalysisRun)
admin.site.register(ZonalStat)
admin.site.register(ReferenceSample)
admin.site.register(ModelRegistry)
