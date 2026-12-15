"""PaySplit settings. Every secret and environment-specific value comes from env vars."""

import sys
from datetime import timedelta
from pathlib import Path

import dj_database_url
import environ
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env()
_env_file = BASE_DIR / ".env"
if _env_file.exists():
    environ.Env.read_env(str(_env_file))

TESTING = "pytest" in sys.modules or (len(sys.argv) > 1 and sys.argv[1] == "test")

DEBUG = env.bool("DEBUG", default=False)

SECRET_KEY = env("DJANGO_SECRET_KEY", default="")
if not SECRET_KEY:
    if TESTING:
        SECRET_KEY = "test-only-insecure-secret-key-not-for-production"
    else:
        raise ImproperlyConfigured("DJANGO_SECRET_KEY is not set.")

ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])
# Render sets this to the service's real *.onrender.com hostname; trust it automatically.
_render_host = env("RENDER_EXTERNAL_HOSTNAME", default="")
if _render_host and _render_host not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(_render_host)

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "corsheaders",
    "core",
    "accounts",
    "wallets",
    "beneficiaries",
    "rules",
    "splits",
    "ledger",
    "payments",
    "notifications",
    "kyc",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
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

WSGI_APPLICATION = "config.wsgi.application"

# --- Database -------------------------------------------------------------
# Tests never touch DATABASE_URL. By default they run on SQLite (fast, for coding).
# Set TEST_DB=neon to run them on TEST_DATABASE_URL (the Neon "test" branch) at phase end.
_SQLITE = {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3"}


def _db_from_url(url: str) -> dict:
    config = dj_database_url.parse(url, conn_max_age=60, conn_health_checks=True)
    if "-pooler" in (config.get("HOST") or ""):
        # Neon's pooler is PgBouncer in transaction mode: server-side cursors don't survive it.
        config["DISABLE_SERVER_SIDE_CURSORS"] = True
    return config


if TESTING:
    _test_url = env("TEST_DATABASE_URL", default="") if env("TEST_DB", default="sqlite") == "neon" else ""
    DATABASES = {"default": _db_from_url(_test_url) if _test_url else _SQLITE}
else:
    _url = env("DATABASE_URL", default="")
    DATABASES = {"default": _db_from_url(_url) if _url else _SQLITE}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

if TESTING:
    PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Africa/Lagos"  # pay cycles (YYYY-MM) are computed in Lagos time
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

# --- API ------------------------------------------------------------------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework_simplejwt.authentication.JWTAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
        "rest_framework.throttling.ScopedRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": "60/min",
        "user": "600/min",
        "auth": "10/min",
        "otp": "5/min",
        "kyc": "5/min",
        "name_enquiry": "20/min",
        "documents": "30/min",
    },
    "NUM_PROXIES": env.int("NUM_PROXIES", default=0),
    "EXCEPTION_HANDLER": "core.exceptions.api_exception_handler",
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,
    "AUTH_HEADER_TYPES": ("Bearer",),
}

# --- CORS / frontend ------------------------------------------------------
CORS_ALLOWED_ORIGINS = env.list("CORS_ALLOWED_ORIGINS", default=["http://localhost:5173"])
CSRF_TRUSTED_ORIGINS = [f"https://{h.lstrip('.')}" for h in ALLOWED_HOSTS if h not in ("localhost", "127.0.0.1", "*")]
FRONTEND_URL = env("FRONTEND_URL", default="http://localhost:5173")

# --- Email ----------------------------------------------------------------
EMAIL_HOST = env("EMAIL_HOST", default="")
EMAIL_PORT = env.int("EMAIL_PORT", default=587)
EMAIL_HOST_USER = env("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", default="")
EMAIL_USE_TLS = env.bool("EMAIL_USE_TLS", default=True)
EMAIL_TIMEOUT = 10
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="PaySplit <no-reply@localhost>")
# Email goes out through ZeptoMail's HTTP API (Render's free plan blocks SMTP ports).
# The API token is usually the same value as the SMTP password, so fall back to it.
ZEPTOMAIL_API_URL = env("ZEPTOMAIL_API_URL", default="https://api.zeptomail.com/v1.1/email")
ZEPTOMAIL_API_TOKEN = env("ZEPTOMAIL_API_TOKEN", default="") or EMAIL_HOST_PASSWORD
if DEBUG and not (EMAIL_HOST or env("ZEPTOMAIL_API_TOKEN", default="")):
    # Local development: print emails (and codes) to the console.
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
else:
    EMAIL_BACKEND = "core.email.ZeptoMailBackend"

# --- Providers (used from Phase 2) ----------------------------------------
HEPAID_BASE_URL = env("HEPAID_BASE_URL", default="")
HEPAID_SECRET_KEY = env("HEPAID_SECRET_KEY", default="")
HEPAID_WEBHOOK_SECRET = env("HEPAID_WEBHOOK_SECRET", default="")
DOJAH_BASE_URL = env("DOJAH_BASE_URL", default="https://sandbox.dojah.io")
DOJAH_APP_ID = env("DOJAH_APP_ID", default="")
DOJAH_SECRET_KEY = env("DOJAH_SECRET_KEY", default="")
CRON_SECRET = env("CRON_SECRET", default="")
HEPAID_CONNECT_TIMEOUT = 5
HEPAID_READ_TIMEOUT = 15
DOJAH_TIMEOUT = 30

# --- PaySplit business settings ---------------------------------------------
OTP_TTL_MINUTES = 10
OTP_MAX_ATTEMPTS = 5
OTP_RESEND_COOLDOWN_SECONDS = 60

# KYC thresholds (Dojah's documented selfie default is 90; liveness has no documented threshold).
KYC_SELFIE_MATCH_THRESHOLD = 90
KYC_LIVENESS_MIN_PROBABILITY = 70
KYC_MAX_BIOMETRIC_ATTEMPTS = 5
KYC_MIN_AGE_YEARS = 18

# Background work: threads in production, inline in tests. Cron re-drives anything unfinished.
BACKGROUND_TASKS_INLINE = env.bool("BACKGROUND_TASKS_INLINE", default=TESTING)
CRON_TIME_BUDGET_SECONDS = 20  # stay well inside cron-job.org's 30s request timeout
TRANSFER_RETRY_AFTER_SECONDS = 120  # wait before re-checking a transfer whose outcome is unknown
# Re-check in-flight transfers with Get transfer this often. Short, because webhooks may not be
# configured: polling must then deliver transfer outcomes on every cron run (every 10 minutes).
TRANSFER_RECHECK_AFTER_SECONDS = 5 * 60
PAY_IN_POLL_MAX_PAGES = 5  # statement pages (50 entries each) read per wallet per cron run
TRANSFER_MAX_DISPATCH_ATTEMPTS = 20

# --- Security headers (production) ----------------------------------------
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
SECURE_REFERRER_POLICY = "same-origin"
if not DEBUG and not TESTING:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=True)
    SECURE_REDIRECT_EXEMPT = [r"^api/health/$"]
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 60 * 60 * 24 * 30
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "INFO"},
}
