import secrets

from django.core.management import call_command
from django.test import TestCase, override_settings

from fruitynutters import settings as base_settings


class HttpHardeningTestCase(TestCase):
    def test_cookies_are_secure_only_outside_development(self):
        # test_settings turns these off for the plain-HTTP test client; the
        # settings production loads must have them on whenever DEBUG is off.
        self.assertFalse(base_settings.DEBUG)
        self.assertTrue(base_settings.SESSION_COOKIE_SECURE)
        self.assertTrue(base_settings.CSRF_COOKIE_SECURE)

    def test_pages_carry_the_protective_headers(self):
        response = self.client.get("/admin/login/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["X-Frame-Options"], "DENY")
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response["Referrer-Policy"], "same-origin")

    def test_plain_http_requests_are_not_redirected_by_django(self):
        # nginx forwards plain HTTP; a redirect to HTTPS here would loop.
        response = self.client.get("/admin/login/", secure=False)

        self.assertEqual(response.status_code, 200)
        self.assertNotIn("Strict-Transport-Security", response)

    @override_settings(
        SESSION_COOKIE_SECURE=True,
        CSRF_COOKIE_SECURE=True,
        SECRET_KEY=secrets.token_urlsafe(60),
    )
    def test_deployment_check_is_clean(self):
        call_command("check", deploy=True, tags=["security"], fail_level="WARNING")
