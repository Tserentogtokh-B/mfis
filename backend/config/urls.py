"""URL routes: REST API under /api/v1 (CLAUDE.md §10), OpenAPI under /api/schema/."""

from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from apps.analysis.reference import (
    ReferenceChipView,
    ReferenceLabelView,
    ReferenceSampleListView,
    ReferenceSetListView,
)
from apps.analysis.views import AoiSummaryView, ModelCardView, NationalStatsView
from apps.aoi.views import AdminUnitDetailView, AdminUnitListView, AoiDetailView, AoiListCreateView
from apps.common.views import GlossaryView, HealthView, ModulesView, SourcesView
from apps.fires.views import FireListView, FireLiveView, FireStatusView, FireSummaryView
from apps.layers.views import LayerListView
from apps.reports.views import AoiReportView, JobView, ReportPdfView

api_v1 = [
    path("health", HealthView.as_view(), name="health"),
    path("modules", ModulesView.as_view(), name="modules"),
    path("glossary", GlossaryView.as_view(), name="glossary"),
    path("sources", SourcesView.as_view(), name="sources"),
    path("admin-units", AdminUnitListView.as_view(), name="admin-units"),
    path("admin-units/<int:pk>", AdminUnitDetailView.as_view(), name="admin-unit-detail"),
    path("aoi", AoiListCreateView.as_view(), name="aoi-list"),
    path("aoi/<int:pk>", AoiDetailView.as_view(), name="aoi-detail"),
    path("aoi/<int:pk>/summary", AoiSummaryView.as_view(), name="aoi-summary"),
    path("aoi/<int:pk>/report", AoiReportView.as_view(), name="aoi-report"),
    path("jobs/<int:pk>", JobView.as_view(), name="job"),
    path("reports/<int:pk>/pdf", ReportPdfView.as_view(), name="report-pdf"),
    path("layers", LayerListView.as_view(), name="layers"),
    path("stats/national", NationalStatsView.as_view(), name="stats-national"),
    path("fires", FireListView.as_view(), name="fires"),
    path("fires/summary", FireSummaryView.as_view(), name="fires-summary"),
    path("fires/live", FireLiveView.as_view(), name="fires-live"),
    path("fires/status", FireStatusView.as_view(), name="fires-status"),
    path("models/<str:module>/card", ModelCardView.as_view(), name="model-card"),
    path("reference/sets", ReferenceSetListView.as_view(), name="reference-sets"),
    path(
        "reference/<str:sample_set>/samples",
        ReferenceSampleListView.as_view(),
        name="reference-samples",
    ),
    path(
        "reference/<str:sample_set>/samples/<str:sample_id>/labels/<str:interpreter>",
        ReferenceLabelView.as_view(),
        name="reference-label",
    ),
    path(
        "reference/<str:sample_set>/chips/<str:name>",
        ReferenceChipView.as_view(),
        name="reference-chip",
    ),
]

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="docs"),
    path("api/v1/", include(api_v1)),
]
