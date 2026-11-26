"""Layer registry endpoint."""

from __future__ import annotations

import pytest
from rest_framework.test import APIClient

from apps.layers.models import Layer

pytestmark = pytest.mark.django_db


def test_layers_filter_by_module_and_year(api: APIClient) -> None:
    common = {
        "cog_path": "/data/cog/x.tif",
        "dataset_version": "v1.13",
        "source_attribution": "Hansen et al. (2013)",
        "license": "CC BY 4.0",
        "palette": "magma",
    }
    Layer.objects.create(module="m02", slug="loss-year", title_mn="Хорогдлын он", **common)
    Layer.objects.create(module="m01", slug="forest-mask", title_mn="Ойн маск", year=2025, **common)
    assert len(api.get("/api/v1/layers").json()) == 2
    m02 = api.get("/api/v1/layers", {"module": "m02"}).json()
    assert [layer["slug"] for layer in m02] == ["loss-year"]
    assert m02[0]["source_attribution"]
    assert len(api.get("/api/v1/layers", {"year": 2025}).json()) == 1
