"""Test settings — used by pytest only.

Inherits everything structural (INSTALLED_APPS, MIDDLEWARE, TEMPLATES, …) from
``fruitynutters.settings`` so there's a single source of truth, but seeds
``os.environ`` with hardcoded test values first so that module's ``env(...)``
calls succeed without any external configuration. Pytest can run with zero
environment setup.

Production code paths (runserver, gunicorn, manage.py) never import this —
``DJANGO_SETTINGS_MODULE`` points at ``fruitynutters.settings`` there, where
the env vars must be set explicitly.
"""

import os

# Seed the values fruitynutters.settings reads via env() at import time.
# setdefault means an already-set environment value (e.g. CI) still wins.
os.environ.setdefault("SECRET_KEY", "test-secret-do-not-use-in-prod")
os.environ.setdefault("DEBUG", "False")
os.environ.setdefault("ALLOWED_HOSTS", "(localhost,)")
os.environ.setdefault("DATABASE_URL", "sqlite:///tmp/fnut-test.sqlite")
os.environ.setdefault("EMAIL_URL", "consolemail://")
os.environ.setdefault("DJANGO_ADMINS", "Test:test@example.com")
os.environ.setdefault("ORDER_FORM_SEND_EMAIL", "test-mailbot@example.com")
os.environ.setdefault("ORDER_FORM_REPLY_TO_EMAIL", "test-coop@example.com")
os.environ.setdefault("DJANGO_LOGLEVEL", "WARNING")

from fruitynutters.settings import *  # noqa: F403

# Use the in-memory mail backend so tests can introspect mail.outbox without
# per-test @override_settings(EMAIL_BACKEND=...) decoration.
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"

# The test client and the browser tests' live server speak plain HTTP, where
# a browser would not send back a secure-only cookie.
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
