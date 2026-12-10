"""Django settings for the MFIS backend.

All environment-specific values come from environment variables (see ``.env.example``).
Method constants (AOI limits etc.) come from ``pipelines/config/mfis.yaml`` so the API and the
pipelines share one source of truth (CLAUDE.md §7, §10).
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml

BASE_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BASE_DIR.parent


def env(name: str, default: str = "") -> str:
    """Read an environment variable (empty string when unset)."""
    return os.environ.get(name, default)


def env_bool(name: str, *, default: bool = False) -> bool:
    """Read a boolean environment variable (1/true/yes/on)."""
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def env_list(name: str, default: str = "") -> list[str]:
    """Read a comma-separated environment variable."""
    return [item.strip() for item in env(name, default).split(",") if item.strip()]


DEBUG = env_bool("DJANGO_DEBUG", default=False)

SECRET_KEY = env("DJANGO_SECRET_KEY")
if not SECRET_KEY:
    if not DEBUG:
        msg = "DJANGO_SECRET_KEY must be set when DJANGO_DEBUG is off"
        raise RuntimeError(msg)
    SECRET_KEY = "django-insecure-local-development-only"

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,backend")
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS", "http://localhost:3000")
CORS_ALLOWED_ORIGINS = env_list("CORS_ALLOWED_ORIGINS", "http://localhost:3000")
# The browser reads the PDF file name from this header on the cross-origin API (local dev).
CORS_EXPOSE_HEADERS = ["Content-Disposition"]

# Behind Caddy (docker-compose.prod.yml) TLS ends at the proxy, which forwards the original
# scheme. Trusting it makes absolute URLs such as the PDF download link https: an http link on
# the https site is a mixed-content download that browsers block. Only enable this when the
# backend port is reachable through the proxy alone (it is bound to 127.0.0.1).
if env_bool("DJANGO_BEHIND_PROXY", default=False):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.gis",
    "corsheaders",
    "rest_framework",
    "rest_framework_gis",
    "django_filters",
    "drf_spectacular",
    "apps.common",
    "apps.aoi",
    "apps.layers",
    "apps.analysis",
    "apps.reports",
    "apps.fires",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

DATABASES = {
    "default": {
        "ENGINE": "django.contrib.gis.db.backends.postgis",
        "NAME": env("POSTGRES_DB", "mfis"),
        "USER": env("POSTGRES_USER", "mfis"),
        "PASSWORD": env("POSTGRES_PASSWORD"),
        "HOST": env("POSTGRES_HOST", "localhost"),
        "PORT": env("POSTGRES_PORT", "5432"),
        "CONN_MAX_AGE": 60,
    }
}

# GeoDjango native libraries (set explicitly inside the Docker image).
if env("GDAL_LIBRARY_PATH"):
    GDAL_LIBRARY_PATH = env("GDAL_LIBRARY_PATH")
if env("GEOS_LIBRARY_PATH"):
    GEOS_LIBRARY_PATH = env("GEOS_LIBRARY_PATH")

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LANGUAGE_CODE = "mn"
LANGUAGES = [("mn", "Монгол"), ("en", "English")]
TIME_ZONE = "Asia/Ulaanbaatar"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# ------------------------------------------------------------------ DRF / OpenAPI
REST_FRAMEWORK: dict[str, Any] = {
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"]
    + (["rest_framework.renderers.BrowsableAPIRenderer"] if DEBUG else []),
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.AllowAny"],
    "DEFAULT_FILTER_BACKENDS": ["django_filters.rest_framework.DjangoFilterBackend"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.ScopedRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": env("THROTTLE_ANON", "300/minute"),
        "aoi_create": env("THROTTLE_AOI_CREATE", "30/minute"),
        "reports": env("THROTTLE_REPORTS", "10/hour"),
    },
    "EXCEPTION_HANDLER": "apps.common.exceptions.api_exception_handler",
}

SPECTACULAR_SETTINGS = {
    "TITLE": "MFIS API",
    "DESCRIPTION": "Mongolian Forest Intelligence System — decision-support API. "
    "All metrics carry unit, uncertainty, confidence, date and sources.",
    "VERSION": "0.1.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
}

# ------------------------------------------------------------------ Celery (Valkey broker)
CELERY_BROKER_URL = env("CELERY_BROKER_URL", "redis://localhost:6379/0")
CELERY_RESULT_BACKEND = env("CELERY_RESULT_BACKEND", CELERY_BROKER_URL)
CELERY_TASK_TRACK_STARTED = True
CELERY_TASK_TIME_LIMIT = 15 * 60
CELERY_TIMEZONE = TIME_ZONE
# Near-real-time fires: load the scheduler's NRT table every 2 minutes (apps.fires.live).
CELERY_BEAT_SCHEDULE = {
    "load-live-fires": {"task": "mfis.load_live_fires", "schedule": 120.0},
    "refresh-weather-layers": {"task": "mfis.refresh_weather_layers", "schedule": 300.0},
}

# ------------------------------------------------------------------ MFIS
MFIS_VERSION = env("MFIS_VERSION", "0.1.0")
MFIS_GIT_COMMIT = env("MFIS_GIT_COMMIT", "dev")
# Reference labelling has no login: off ("0") on the public deployment (docs/deploy.md).
REFERENCE_LABELLING = env("REFERENCE_LABELLING", "1") == "1"
MFIS_DATA_DIR = Path(env("MFIS_DATA_DIR", str(REPO_DIR / "data")))
MFIS_CONFIG_DIR = Path(env("MFIS_CONFIG_DIR", str(REPO_DIR / "pipelines" / "config")))
# TiTiler as seen from the backend container (zonal statistics, apps/layers/zonal.py).
MFIS_TITILER_INTERNAL_URL = env("TITILER_INTERNAL_URL", "http://localhost:8101").rstrip("/")

with (MFIS_CONFIG_DIR / "mfis.yaml").open(encoding="utf-8") as _fh:
    MFIS_CONFIG: dict[str, Any] = yaml.safe_load(_fh)

MFIS_AOI_MAX_AREA_KM2 = float(MFIS_CONFIG["aoi"]["max_area_km2"])
MFIS_AOI_MAX_VERTICES = int(MFIS_CONFIG["aoi"]["max_vertices"])
MFIS_EQUAL_AREA_SRID = int(str(MFIS_CONFIG["crs"]["equal_area"]).split(":")[1])

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", "INFO")},
}
