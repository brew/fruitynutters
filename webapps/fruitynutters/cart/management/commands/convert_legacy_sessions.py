"""Rewrite sessions stored by the pre-upgrade site so this one can read them.

One-off, for the production cutover from Django 1.9. Run once, after
``migrate`` and before the site is opened to members:

    python manage.py convert_legacy_sessions --dry-run
    python manage.py convert_legacy_sessions

Background: a member's shopping list is found through ``cart_id`` in their
session. Django 3.0 and earlier stored session data as
``base64(sha1-hmac + ":" + json)``. Django 3.1 introduced the current signed
format and Django 4.0 dropped the code that read the old one, so after a
jump straight from 1.9 every existing session reads as empty and members
find their lists gone. The carts are still in the database; only the link
from the browser is lost. This command restores it.

It relies on ``SECRET_KEY`` being the same as on the old site: each old
session's signature is checked, and anything that fails is left alone.
Safe to run more than once.
"""

import base64
import binascii
import json

from django.contrib.sessions.backends.db import SessionStore
from django.contrib.sessions.models import Session
from django.core.management.base import BaseCommand
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac

# Dropped on conversion. Login state cannot carry over (the hash that ties a
# session to a password also changed, and a mismatch makes Django discard
# the whole session, list included), so staff simply log in again. Pending
# flash messages are not worth carrying.
DISCARDED_KEY_PREFIXES = ("_auth_user_", "_messages")

LEGACY_KEY_SALT = "django.contrib.sessions" + "SessionStore"


def is_current_format(session_data):
    # The current format is "payload:timestamp:signature"; the legacy one is
    # plain base64, which never contains a colon.
    return ":" in session_data


def decode_legacy(session_data):
    """Return the dict held in a Django <= 3.0 session string, or None.

    None means "not something we can safely convert": not base64, a bad
    signature (wrong SECRET_KEY or tampering), or a pickled payload from
    before Django 1.6, which is never unpickled.
    """
    try:
        raw = base64.b64decode(session_data.encode("ascii"))
    except (ValueError, binascii.Error):
        return None
    digest, separator, serialized = raw.partition(b":")
    if not separator:
        return None
    expected = salted_hmac(LEGACY_KEY_SALT, serialized, algorithm="sha1").hexdigest()
    if not constant_time_compare(digest, expected.encode("ascii")):
        return None
    try:
        data = json.loads(serialized.decode("latin-1"))
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


class Command(BaseCommand):
    help = "Convert unexpired sessions from the Django <= 3.0 format to the current one."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Report what would be converted without changing anything.",
        )

    def handle(self, *args, dry_run=False, **options):
        store = SessionStore()
        converted = with_list = current = unreadable = 0

        for session in Session.objects.filter(expire_date__gt=timezone.now()).iterator():
            if is_current_format(session.session_data):
                current += 1
                continue
            data = decode_legacy(session.session_data)
            if data is None:
                unreadable += 1
                continue
            kept = {k: v for k, v in data.items() if not k.startswith(DISCARDED_KEY_PREFIXES)}
            converted += 1
            with_list += "cart_id" in kept
            if not dry_run:
                session.session_data = store.encode(kept)
                session.save(update_fields=["session_data"])

        expired = Session.objects.filter(expire_date__lte=timezone.now()).count()
        verb = "Would convert" if dry_run else "Converted"
        self.stdout.write(f"{verb} {converted} sessions ({with_list} with a shopping list).")
        self.stdout.write(f"Already in the current format: {current}.")
        self.stdout.write(f"Left alone, unreadable or bad signature: {unreadable}.")
        self.stdout.write(
            f"Expired and ignored: {expired} (remove with `manage.py clearsessions`)."
        )
        if unreadable and not converted:
            self.stdout.write(
                self.style.WARNING(
                    "Nothing could be converted. Is SECRET_KEY the same as on the old site?"
                )
            )
