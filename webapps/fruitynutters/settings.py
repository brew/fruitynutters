import logging.config
import os

import environ
from django.contrib.messages import constants as message_constants

env = environ.Env(
    DEBUG=(bool, True),
    INTERNAL_IPS=(tuple, ("127.0.0.1",)),
    ALLOWED_HOSTS=(tuple, ("localhost",)),
    DJANGO_LOGLEVEL=(str, "INFO"),
)

# Read in path to .env file if ENV_PATH exists.
# env.read_env(env.str('ENV_PATH'))

SECRET_KEY = env("SECRET_KEY")

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE_DIR = os.path.dirname(PROJECT_DIR)

DEBUG = env("DEBUG")

DEBUG_TOOLBAR_CONFIG = {"INTERCEPT_REDIRECTS": False}

ALLOWED_HOSTS = env("ALLOWED_HOSTS")
INTERNAL_IPS = env("INTERNAL_IPS")

# Django checks that a form post's Origin matches the site. nginx terminates
# HTTPS and forwards plain HTTP, so Django cannot work the origin out for
# itself: list the public address(es) here, scheme included, e.g.
# CSRF_TRUSTED_ORIGINS=https://www.example.org,https://example.org
# Without it every admin form post, starting with login, returns 403.
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])

DATABASES = {"default": env.db()}

EMAIL_CONFIG = env.email_url("EMAIL_URL")
vars().update(EMAIL_CONFIG)

ADMINS = [tuple(x.split(":")) for x in env.list("DJANGO_ADMINS")]
MANAGERS = ADMINS

TIME_ZONE = "Europe/London"
LANGUAGE_CODE = "en-gb"
SITE_ID = 1
USE_I18N = True
# Our DB stores naive datetimes; stay with naive behaviour past Django
# 5.0's flip to USE_TZ=True. Migrating to timezone-aware datetimes is a
# separate decision we haven't made.
USE_TZ = False

# Pin the pre-3.2 default so BigAutoField doesn't propose pointless
# migrations against our existing AutoField-keyed tables.
DEFAULT_AUTO_FIELD = "django.db.models.AutoField"

MEDIA_URL = "/media/"
STATIC_URL = "/static/"

STATIC_ROOT = "/opt/services/djangoapp/static/"
MEDIA_ROOT = "/opt/services/djangoapp/media/"

STATICFILES_DIRS = [os.path.join(BASE_DIR, "www")]

# session age - one year
SESSION_COOKIE_AGE = 31536000

# Outside development the site is only served over HTTPS, so tell browsers
# never to send the session or CSRF cookie over plain HTTP. Development
# (DEBUG on) is served over plain HTTP and needs them sent.
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG

# nginx redirects HTTP to HTTPS and sends the HSTS header. It forwards plain
# HTTP to Django, which therefore cannot do either itself: turning on
# SECURE_SSL_REDIRECT here would redirect forever.
SILENCED_SYSTEM_CHECKS = ["security.W004", "security.W008"]

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "django.template.context_processors.media",
            ],
        },
        "DIRS": (os.path.join(os.path.dirname(__file__), "templates"),),
    }
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "debug_toolbar.middleware.DebugToolbarMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

# CSS uses `.information` class; Django's default INFO.tag is `info`.
MESSAGE_TAGS = {message_constants.INFO: "information"}

APPEND_SLASH = True

ROOT_URLCONF = "fruitynutters.urls"

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.sites",
    "django.contrib.admin",
    "django.contrib.admindocs",
    "django.contrib.staticfiles",
    "debug_toolbar",
    "fruitynutters.catalogue",
    "fruitynutters.cart",
]

ORDER_FORM_SEND_EMAIL = env("ORDER_FORM_SEND_EMAIL")
ORDER_FORM_REPLY_TO_EMAIL = env("ORDER_FORM_REPLY_TO_EMAIL")

ORDER_DELIVERY_BACKEND = env("ORDER_DELIVERY_BACKEND", default="email")
ORDER_DELIVERY_OUTPUT_DIR = env("ORDER_DELIVERY_OUTPUT_DIR", default=None)

LOGGING_CONFIG = None
LOGLEVEL = env("DJANGO_LOGLEVEL")

logging.config.dictConfig(
    {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {
            "console": {
                "format": "%(asctime)s %(levelname)s [%(name)s:%(lineno)s] "
                "%(module)s %(process)d %(thread)d %(message)s",
            },
        },
        "handlers": {
            "console": {
                "class": "logging.StreamHandler",
                "formatter": "console",
            },
        },
        "loggers": {
            "": {"level": LOGLEVEL, "handlers": ["console"]},
        },
    }
)
