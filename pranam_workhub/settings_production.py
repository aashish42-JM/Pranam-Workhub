import os
import ssl
from pathlib import Path
from urllib.parse import urlparse

from django.core.exceptions import ImproperlyConfigured

from .settings import *  # noqa: F403

DEBUG = False

if not os.getenv("DJANGO_ALLOWED_HOSTS", "").strip():
    raise ImproperlyConfigured("DJANGO_ALLOWED_HOSTS must be set for production.")
if not ALLOWED_HOSTS or "*" in ALLOWED_HOSTS:  # noqa: F405
    raise ImproperlyConfigured(
        "Set DJANGO_ALLOWED_HOSTS to explicit production hostnames."
    )
CSRF_TRUSTED_ORIGINS = get_env_list("CSRF_TRUSTED_ORIGINS")  # noqa: F405
if not CSRF_TRUSTED_ORIGINS or any(
    not origin.startswith("https://") for origin in CSRF_TRUSTED_ORIGINS  # noqa: F405
):
    raise ImproperlyConfigured(
        "Set CSRF_TRUSTED_ORIGINS to explicit HTTPS origins."
    )

if DB_ENGINE != "postgresql":  # noqa: F405
    raise ImproperlyConfigured("Production requires DB_ENGINE=postgresql.")
for variable in ("DB_NAME", "DB_USER", "DB_PASSWORD", "DB_HOST"):
    if not os.getenv(variable, "").strip():
        raise ImproperlyConfigured(f"{variable} must be set for production.")
DB_SSLMODE = os.getenv("DB_SSLMODE", "verify-full").strip().lower()
if DB_SSLMODE != "verify-full":
   raise ImproperlyConfigured(
       "Production requires DB_SSLMODE=verify-full to verify the PostgreSQL host."
   )
DB_SSLROOTCERT = Path(os.getenv("DB_SSLROOTCERT", "").strip())
if not DB_SSLROOTCERT.is_file():
   raise ImproperlyConfigured(
       "Set DB_SSLROOTCERT to the readable PEM CA certificate for PostgreSQL."
   )
try:
   ssl.create_default_context(cafile=str(DB_SSLROOTCERT))
except (OSError, ssl.SSLError, ValueError) as exc:
   raise ImproperlyConfigured(
       "DB_SSLROOTCERT must contain a valid PEM certificate bundle."
   ) from exc
DATABASES["default"]["OPTIONS"].update(  # noqa: F405
   sslmode=DB_SSLMODE,
   sslrootcert=str(DB_SSLROOTCERT),
)

APP_BASE_URL = os.getenv("APP_BASE_URL", "").rstrip("/")
if urlparse(APP_BASE_URL).scheme != "https" or not urlparse(APP_BASE_URL).netloc:
    raise ImproperlyConfigured("APP_BASE_URL must be an HTTPS URL.")
if urlparse(APP_BASE_URL).hostname not in ALLOWED_HOSTS:  # noqa: F405
    raise ImproperlyConfigured(
        "APP_BASE_URL hostname must be included in DJANGO_ALLOWED_HOSTS."
    )

if EMAIL_BACKEND != "django.core.mail.backends.smtp.EmailBackend":  # noqa: F405
    raise ImproperlyConfigured("Production requires Django's SMTP email backend.")
if not EMAIL_HOST or not EMAIL_HOST_USER or not EMAIL_HOST_PASSWORD:  # noqa: F405
    raise ImproperlyConfigured(
        "Configure EMAIL_HOST, EMAIL_HOST_USER, and EMAIL_HOST_PASSWORD."
    )
if EMAIL_USE_TLS == EMAIL_USE_SSL:  # noqa: F405
    raise ImproperlyConfigured("Enable exactly one of EMAIL_USE_TLS or EMAIL_USE_SSL.")
if DEFAULT_FROM_EMAIL.endswith(".local"):  # noqa: F405
    raise ImproperlyConfigured(
        "Set DEFAULT_FROM_EMAIL to an address on a verified sending domain."
    )

SECURE_SSL_REDIRECT = True
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_HSTS_SECONDS = int(os.getenv("SECURE_HSTS_SECONDS", "31536000"))
if SECURE_HSTS_SECONDS <= 0:
    raise ImproperlyConfigured("SECURE_HSTS_SECONDS must be a positive number.")
SECURE_HSTS_INCLUDE_SUBDOMAINS = get_env_bool(  # noqa: F405
    "SECURE_HSTS_INCLUDE_SUBDOMAINS", False
)
SECURE_HSTS_PRELOAD = get_env_bool("SECURE_HSTS_PRELOAD", False)  # noqa: F405
SESSION_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SECURE = True
CSRF_COOKIE_HTTPONLY = True
CSRF_COOKIE_SAMESITE = "Lax"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"

STORAGES = STORAGES.copy()  # noqa: F405
STORAGES["staticfiles"] = {
    "BACKEND": "django.contrib.staticfiles.storage.ManifestStaticFilesStorage",
}

private_storage_backend = os.getenv(
    "PRIVATE_MEDIA_STORAGE_BACKEND",
    os.getenv("PRIVATE_TASK_STORAGE_BACKEND", "filesystem"),
).strip().lower()
if private_storage_backend == "s3":
    bucket_name = os.getenv("AWS_STORAGE_BUCKET_NAME", "").strip()
    region_name = os.getenv("AWS_S3_REGION_NAME", "").strip()
    if not bucket_name or not region_name:
        raise ImproperlyConfigured(
            "Set AWS_STORAGE_BUCKET_NAME and AWS_S3_REGION_NAME for S3 storage."
        )
    private_storage = {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": {
            "bucket_name": bucket_name,
            "region_name": region_name,
            "endpoint_url": os.getenv("AWS_S3_ENDPOINT_URL") or None,
            "location": "private",
            "default_acl": None,
            "file_overwrite": False,
            "querystring_auth": True,
        },
    }
    STORAGES["private_media"] = private_storage
    STORAGES["task_attachments"] = private_storage
elif private_storage_backend != "filesystem":
    raise ImproperlyConfigured(
        "PRIVATE_MEDIA_STORAGE_BACKEND must be 'filesystem' or 's3'."
    )

LOG_LEVEL = os.getenv("DJANGO_LOG_LEVEL", "INFO").upper()
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "production": {
            "format": "%(asctime)s %(levelname)s %(name)s %(message)s",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "production",
        },
    },
    "root": {
        "handlers": ["console"],
        "level": LOG_LEVEL,
    },
    "loggers": {
        "django.request": {
            "handlers": ["console"],
            "level": "WARNING",
            "propagate": False,
        },
        "accounts.audit": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
    },
}
