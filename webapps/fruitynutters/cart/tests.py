import base64
import hashlib
import hmac
import json
import tempfile
from datetime import timedelta
from decimal import Decimal
from io import BytesIO, StringIO
from pathlib import Path

import pypdf
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.sessions.backends.db import SessionStore
from django.contrib.sessions.models import Session
from django.core import mail
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from fruitynutters.cart.delivery import (
    EmailOrderDelivery,
    FileSystemOrderDelivery,
    get_order_delivery,
)
from fruitynutters.cart.models import (
    Cart,
    CartItem,
)
from fruitynutters.cart.order_form import createOrderForm
from fruitynutters.catalogue.models import Aisle, Bundle, Item, Page


def _make_item(aisle, **extra):
    defaults = {
        "name": "Oats",
        "order_name": "Oats",
        "active": True,
        "organic": True,
        "new_changed": False,
        "unit_number": 1,
        "aisle": aisle,
        "price": Decimal("2.50"),
    }
    defaults.update(extra)
    return Item.objects.create(**defaults)


class CartModelTestCase(TestCase):
    def setUp(self):
        self.cart = Cart.objects.create()
        self.aisle = Aisle.objects.create(active=True)
        self.product = _make_item(self.aisle)

    def test_num_items_and_len(self):
        self.assertEqual(self.cart.num_items, 0)
        CartItem.objects.create(quantity=2, cart=self.cart, product_id=self.product.id)
        self.assertEqual(self.cart.num_items, 2)
        self.assertEqual(len(self.cart), 1)

    def test_total(self):
        self.assertEqual(self.cart.total, 0)
        CartItem.objects.create(quantity=2, cart=self.cart, product_id=self.product.id)
        self.assertEqual(self.cart.total, Decimal("5"))

    def test_str(self):
        self.assertIn("Shopping Cart", str(self.cart))

    def test_add_remove_writein_item(self):
        self.cart.add_writein_item("Homemade granola", "WI-1")
        self.assertEqual(self.cart.cartwriteinitem_set.count(), 1)
        wi = self.cart.cartwriteinitem_set.first()
        self.cart.remove_writein_item(wi.id)
        self.assertEqual(self.cart.cartwriteinitem_set.count(), 0)

    def test_add_remove_virtualshop_item(self):
        self.cart.add_virtualshop_item("Coffee", quantity=3)
        self.assertEqual(self.cart.cartvirtualshopitem_set.count(), 1)
        vs = self.cart.cartvirtualshopitem_set.first()
        self.cart.remove_virtualshop_item(vs.id)
        self.assertEqual(self.cart.cartvirtualshopitem_set.count(), 0)

    def test_empty(self):
        self.cart.add_item(chosen_item=self.product, number_added=1)
        self.cart.add_writein_item("Salt", "WI-2")
        self.cart.add_virtualshop_item("Coffee")
        self.assertEqual(self.cart.num_items, 3)
        self.cart.empty()
        self.assertEqual(self.cart.num_items, 0)


class CartItemModelTestCase(TestCase):
    def setUp(self):
        self.cart = Cart.objects.create()
        self.aisle = Aisle.objects.create(active=True)

    def test_line_total_no_price(self):
        product = _make_item(self.aisle, price=None)
        cart_item = CartItem.objects.create(quantity=1, cart=self.cart, product_id=product.id)
        self.assertEqual(cart_item.line_total, "Not for sale")

    def test_line_total(self):
        product = _make_item(self.aisle)
        cart_item = CartItem.objects.create(quantity=2, cart=self.cart, product_id=product.id)
        self.assertEqual(cart_item.line_total, Decimal("5"))


class CartViewsTestCase(TestCase):
    def setUp(self):
        self.aisle = Aisle.objects.create(active=True)
        self.product = _make_item(self.aisle)
        Page.objects.create(name="index", title="Home", body="body")

    def _add_to_cart(self, item_id, quantity=1):
        return self.client.post(f"/cart/{item_id}/add/", data={"quantity": quantity})

    def test_add_to_cart_redirects(self):
        response = self._add_to_cart(self.product.id)
        self.assertEqual(response.status_code, 302)
        cart_id = self.client.session.get("cart_id")
        self.assertEqual(Cart.objects.get(id=cart_id).num_items, 1)

    def test_add_to_cart_ajax_returns_cart_html(self):
        response = self.client.post(
            f"/cart/{self.product.id}/add/",
            data={"quantity": 2},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.product.name)

    def test_add_to_cart_inactive_item_shows_error(self):
        self.product.active = False
        self.product.save()
        response = self.client.post(
            f"/cart/{self.product.id}/add/",
            data={"quantity": 1},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "currently available")

    def test_update_cart_changes_quantity(self):
        self._add_to_cart(self.product.id, quantity=1)
        response = self.client.post(
            "/cart/update/",
            data={str(self.product.id): "4"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        cart_id = self.client.session.get("cart_id")
        self.assertEqual(Cart.objects.get(id=cart_id).num_items, 4)

    def test_update_cart_rejects_non_integer(self):
        self._add_to_cart(self.product.id, quantity=1)
        response = self.client.post(
            "/cart/update/",
            data={str(self.product.id): "abc"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "whole numbers")

    def test_remove_from_cart(self):
        self._add_to_cart(self.product.id, quantity=1)
        response = self.client.post(
            f"/cart/{self.product.id}/remove/",
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        cart_id = self.client.session.get("cart_id")
        self.assertEqual(Cart.objects.get(id=cart_id).num_items, 0)

    def test_empty_cart(self):
        self._add_to_cart(self.product.id, quantity=2)
        response = self.client.post("/cart/empty/", HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(response.status_code, 200)
        cart_id = self.client.session.get("cart_id")
        self.assertEqual(Cart.objects.get(id=cart_id).num_items, 0)

    def test_add_writein(self):
        response = self.client.post(
            "/cart/addwritein/",
            data={
                "writein_description": "Homemade granola",
                "writein_code": "WI-X",
            },
        )
        self.assertEqual(response.status_code, 200)
        cart_id = self.client.session.get("cart_id")
        self.assertEqual(Cart.objects.get(id=cart_id).cartwriteinitem_set.count(), 1)

    def test_add_writein_missing_fields_shows_errors(self):
        response = self.client.post("/cart/addwritein/", data={})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Please add a description")
        self.assertContains(response, "Please add a product code")

    def test_add_virtualshop_item(self):
        response = self.client.post(
            "/cart/addvirtualshopitem/",
            data={
                "virtualshop_description": "Coffee",
                "virtualshop_quantity": "3",
            },
        )
        self.assertEqual(response.status_code, 200)
        cart_id = self.client.session.get("cart_id")
        self.assertEqual(Cart.objects.get(id=cart_id).cartvirtualshopitem_set.count(), 1)

    def test_get_on_post_endpoint_returns_forbidden(self):
        response = self.client.get("/cart/empty/")
        self.assertEqual(response.status_code, 403)

    def test_review_page(self):
        response = self.client.get("/cart/review/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Submit your order")

    def test_save_cart_details(self):
        response = self.client.post(
            "/cart/savedetails/",
            data={
                "member_name": "Alice",
                "member_email": "alice@example.com",
                "member_phone": "01234",
                "order_comments": "Just a note",
            },
        )
        self.assertEqual(response.status_code, 200)
        cart_id = self.client.session.get("cart_id")
        cart = Cart.objects.get(id=cart_id)
        self.assertEqual(cart.cart_username, "Alice")
        self.assertEqual(cart.cart_comment, "Just a note")


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class CartSubmitTestCase(TestCase):
    def setUp(self):
        self.aisle = Aisle.objects.create(active=True)
        self.product = _make_item(self.aisle)
        self.client.post(f"/cart/{self.product.id}/add/", data={"quantity": 1})

    def test_submit_requires_name_phone_email(self):
        response = self.client.post("/cart/submit/", data={})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Please enter your name")
        self.assertContains(response, "phone number")
        self.assertContains(response, "email address is valid")

    def test_submit_sends_email_with_pdf_attachment(self):
        response = self.client.post(
            "/cart/submit/",
            data={
                "member_name": "Alice Smith",
                "member_email": "alice@example.com",
                "member_phone": "01234567",
                "order_comments": "Please deliver Wednesday",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertIn("Alice Smith", message.subject)
        self.assertIn("alice@example.com", message.to)
        self.assertEqual(len(message.attachments), 1)
        filename, content, mimetype = message.attachments[0]
        self.assertTrue(filename.endswith(".pdf"))
        self.assertEqual(mimetype, "application/pdf")
        self.assertTrue(content.startswith(b"%PDF"))

    def test_submit_empty_cart_rejected(self):
        self.client.post("/cart/empty/", HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        response = self.client.post(
            "/cart/submit/",
            data={
                "member_name": "Alice",
                "member_email": "alice@example.com",
                "member_phone": "01234",
            },
        )
        self.assertContains(response, "no items your shopping list")


class OrderFormPDFTestCase(TestCase):
    """Exercises createOrderForm directly — PDF generation."""

    def setUp(self):
        self.aisle = Aisle.objects.create(active=True, name="Grains")
        self.product = _make_item(self.aisle, order_name="Oats")
        self.cart = Cart.objects.create()
        self.cart.add_item(chosen_item=self.product, number_added=2)

    def test_pdf_is_valid(self):
        buf = createOrderForm(self.cart, {"member_name": "Alice", "member_phone": "01234"})
        data = buf.getvalue()
        buf.close()
        self.assertTrue(data.startswith(b"%PDF"))
        self.assertIn(b"%%EOF", data[-10:])

    def test_pdf_includes_writein_and_virtualshop(self):
        self.cart.add_writein_item("Homemade Granola", "WI-1")
        self.cart.add_virtualshop_item("Coffee", quantity=3)
        buf = createOrderForm(self.cart, {"member_name": "Alice", "member_phone": "01234"})
        data = buf.getvalue()
        buf.close()
        self.assertTrue(data.startswith(b"%PDF"))

    def test_pdf_with_bundle(self):
        bundle = Bundle.objects.create(name="PnM")
        sub_item = _make_item(self.aisle, name="Raisins", order_name="Raisins")
        bundle.items.add(sub_item)
        self.product.bundle = bundle
        self.product.save()
        self.cart.empty()
        self.cart.add_item(
            chosen_item=self.product,
            number_added=1,
            bundle_items=[(sub_item, 2)],
        )
        buf = createOrderForm(self.cart, {"member_name": "Alice", "member_phone": "01234"})
        data = buf.getvalue()
        buf.close()
        self.assertTrue(data.startswith(b"%PDF"))


class AdminSmokeTestCase(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser("admin", "admin@example.com", "pw")
        self.client.force_login(self.user)
        self.aisle = Aisle.objects.create(active=True, name="Grains", sort_name="a")
        self.product = _make_item(self.aisle, name="Oats")
        Page.objects.create(name="home", title="Home", body="body")

    def test_admin_index(self):
        response = self.client.get("/admin/")
        self.assertEqual(response.status_code, 200)

    def test_admin_aisle_changelist(self):
        response = self.client.get("/admin/catalogue/aisle/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Grains")

    def test_admin_item_changelist(self):
        response = self.client.get("/admin/catalogue/item/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Oats")

    def test_admin_brand_changelist(self):
        response = self.client.get("/admin/catalogue/brand/")
        self.assertEqual(response.status_code, 200)

    def test_admin_bundle_changelist(self):
        response = self.client.get("/admin/catalogue/bundle/")
        self.assertEqual(response.status_code, 200)

    def test_admin_page_changelist(self):
        response = self.client.get("/admin/catalogue/page/")
        self.assertEqual(response.status_code, 200)

    def test_admin_cart_not_registered(self):
        # cart/admin.py doesn't exist, so Cart etc. aren't in the admin.
        # Lock that in so we notice if it changes.
        response = self.client.get("/admin/cart/cart/")
        self.assertEqual(response.status_code, 404)


class FlashMessagesTestCase(TestCase):
    """Smoke test: post → redirect → render doesn't error across the session
    boundary. Message *visibility* on the redirect target is separately
    covered by the assertContains checks elsewhere in this file."""

    def test_message_survives_one_redirect(self):
        aisle = Aisle.objects.create(active=True)
        product = _make_item(aisle)
        product.active = False
        product.save()
        Page.objects.create(name="index", title="Home", body="home")
        response = self.client.post(
            f"/cart/{product.id}/add/",
            data={"quantity": 1},
            follow=True,
        )
        self.assertEqual(response.status_code, 200)


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class EmailOrderDeliveryTestCase(TestCase):
    def test_deliver_sends_message_with_pdf_attachment(self):
        EmailOrderDelivery().deliver(
            b"%PDF-1.4 test",
            "alice_order_form.pdf",
            "Alice",
            "alice@example.com",
            "Please deliver Wednesday",
        )
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertIn("Alice", message.subject)
        self.assertIn("alice@example.com", message.to)
        self.assertIn("Please deliver Wednesday", message.body)
        filename, content, mimetype = message.attachments[0]
        self.assertEqual(filename, "alice_order_form.pdf")
        self.assertEqual(mimetype, "application/pdf")
        self.assertEqual(content, b"%PDF-1.4 test")

    def test_deliver_omits_comments_block_when_empty(self):
        EmailOrderDelivery().deliver(
            b"%PDF-1.4 test",
            "x.pdf",
            "Alice",
            "alice@example.com",
            "",
        )
        self.assertNotIn("comments", mail.outbox[0].body)


class FileSystemOrderDeliveryTestCase(TestCase):
    def test_deliver_writes_pdf_to_output_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            with override_settings(ORDER_DELIVERY_OUTPUT_DIR=tmp):
                FileSystemOrderDelivery().deliver(
                    b"%PDF-1.4 test",
                    "alice.pdf",
                    "Alice",
                    "alice@example.com",
                    "",
                )
            written = Path(tmp, "alice.pdf")
            self.assertTrue(written.exists())
            self.assertEqual(written.read_bytes(), b"%PDF-1.4 test")

    def test_deliver_overwrites_existing_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            existing = Path(tmp, "alice.pdf")
            existing.write_bytes(b"old")
            with override_settings(ORDER_DELIVERY_OUTPUT_DIR=tmp):
                FileSystemOrderDelivery().deliver(
                    b"new",
                    "alice.pdf",
                    "Alice",
                    "alice@example.com",
                    "",
                )
            self.assertEqual(existing.read_bytes(), b"new")

    @override_settings(ORDER_DELIVERY_OUTPUT_DIR=None)
    def test_deliver_without_output_dir_raises(self):
        with self.assertRaises(ImproperlyConfigured):
            FileSystemOrderDelivery().deliver(
                b"%PDF",
                "x.pdf",
                "Alice",
                "alice@example.com",
                "",
            )


class GetOrderDeliveryTestCase(TestCase):
    def test_default_is_email_backend(self):
        self.assertIsInstance(get_order_delivery(), EmailOrderDelivery)

    @override_settings(ORDER_DELIVERY_BACKEND="filesystem")
    def test_filesystem_backend_selected(self):
        self.assertIsInstance(get_order_delivery(), FileSystemOrderDelivery)

    @override_settings(ORDER_DELIVERY_BACKEND="carrier-pigeon")
    def test_unknown_backend_raises(self):
        with self.assertRaises(ImproperlyConfigured):
            get_order_delivery()


class CartSubmitFileSystemBackendTestCase(TestCase):
    """End-to-end submit flow with the filesystem delivery backend wired up."""

    def setUp(self):
        self.aisle = Aisle.objects.create(active=True)
        self.product = _make_item(self.aisle)
        self.client.post(f"/cart/{self.product.id}/add/", data={"quantity": 1})

    def test_submit_writes_pdf_and_sends_no_email(self):
        with tempfile.TemporaryDirectory() as tmp:
            with override_settings(
                ORDER_DELIVERY_BACKEND="filesystem",
                ORDER_DELIVERY_OUTPUT_DIR=tmp,
                EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
            ):
                response = self.client.post(
                    "/cart/submit/",
                    data={
                        "member_name": "Alice Smith",
                        "member_email": "alice@example.com",
                        "member_phone": "01234567",
                    },
                )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(len(mail.outbox), 0)
            written = list(Path(tmp).glob("*.pdf"))
            self.assertEqual(len(written), 1)
            self.assertTrue(written[0].read_bytes().startswith(b"%PDF"))


def _legacy_session_data(data, secret=None, serialized=None):
    """Encode a session the way Django <= 3.0 did, written out independently
    of the command under test: base64(sha1-hmac-hex + ":" + compact json)."""
    secret = secret or settings.SECRET_KEY
    if serialized is None:
        serialized = json.dumps(data, separators=(",", ":")).encode("latin-1")
    key = hashlib.sha1(("django.contrib.sessionsSessionStore" + secret).encode()).digest()
    digest = hmac.new(key, serialized, hashlib.sha1).hexdigest().encode()
    return base64.b64encode(digest + b":" + serialized).decode("ascii")


class ConvertLegacySessionsTestCase(TestCase):
    def _store(self, key, session_data, days=30):
        return Session.objects.create(
            session_key=key,
            session_data=session_data,
            expire_date=timezone.now() + timedelta(days=days),
        )

    def _run(self, *args):
        out = StringIO()
        call_command("convert_legacy_sessions", *args, stdout=out)
        return out.getvalue()

    def test_legacy_session_is_unreadable_until_converted(self):
        self._store("member-session", _legacy_session_data({"cart_id": 42}))
        self.assertEqual(SessionStore(session_key="member-session").load(), {})

        output = self._run()

        self.assertEqual(SessionStore(session_key="member-session").load(), {"cart_id": 42})
        self.assertIn("Converted 1 sessions (1 with a shopping list)", output)

    def test_converted_session_finds_the_members_cart_again(self):
        cart = Cart.objects.create()
        cart.add_writein_item(name="Miso", code="MS042")
        self._store("member-session", _legacy_session_data({"cart_id": cart.id}))
        self._run()

        self.client.cookies[settings.SESSION_COOKIE_NAME] = "member-session"
        response = self.client.get("/cart/review/")

        self.assertContains(response, "Miso")
        self.assertEqual(Cart.objects.count(), 1)

    def test_login_state_and_messages_are_dropped_but_the_list_is_kept(self):
        legacy = {
            "cart_id": 7,
            "_auth_user_id": "1",
            "_auth_user_backend": "django.contrib.auth.backends.ModelBackend",
            "_auth_user_hash": "0" * 40,
            "_messages": "[]",
        }
        self._store("staff-session", _legacy_session_data(legacy))
        self._run()
        self.assertEqual(SessionStore(session_key="staff-session").load(), {"cart_id": 7})

    def test_bad_signature_is_left_alone(self):
        original = _legacy_session_data({"cart_id": 1}, secret="some-other-secret-key")
        self._store("forged-session", original)
        output = self._run()
        self.assertEqual(Session.objects.get(pk="forged-session").session_data, original)
        self.assertIn("unreadable or bad signature: 1", output)
        self.assertIn("Is SECRET_KEY the same", output)

    def test_pickled_payload_is_never_loaded(self):
        original = _legacy_session_data(None, serialized=b"\x80\x02}q\x01.")
        self._store("ancient-session", original)
        self._run()
        self.assertEqual(Session.objects.get(pk="ancient-session").session_data, original)

    def test_expired_sessions_are_ignored(self):
        original = _legacy_session_data({"cart_id": 1})
        self._store("expired-session", original, days=-1)
        output = self._run()
        self.assertEqual(Session.objects.get(pk="expired-session").session_data, original)
        self.assertIn("Expired and ignored: 1", output)

    def test_current_format_sessions_are_untouched_and_rerun_is_safe(self):
        store = SessionStore()
        store["cart_id"] = 9
        store.save()
        self._store("member-session", _legacy_session_data({"cart_id": 42}))
        before = Session.objects.get(pk=store.session_key).session_data

        self._run()
        after_first = Session.objects.get(pk="member-session").session_data
        output = self._run()

        self.assertEqual(Session.objects.get(pk=store.session_key).session_data, before)
        self.assertEqual(Session.objects.get(pk="member-session").session_data, after_first)
        self.assertIn("Converted 0 sessions", output)
        self.assertIn("Already in the current format: 2", output)

    def test_dry_run_changes_nothing(self):
        original = _legacy_session_data({"cart_id": 42})
        self._store("member-session", original)
        output = self._run("--dry-run")
        self.assertEqual(Session.objects.get(pk="member-session").session_data, original)
        self.assertIn("Would convert 1 sessions", output)


def _pdf_text(pdf_bytes):
    reader = pypdf.PdfReader(BytesIO(pdf_bytes))
    return " ".join(" ".join(page.extract_text().split()) for page in reader.pages)


class UnicodeOrderTestCase(TestCase):
    """Names, products and write-ins are not limited to Latin-1."""

    NAME = "Zoë O’Brien-Müller"
    PRODUCT = "Dove’s Farm crème fraîche – 500g €"
    WRITEIN = "Φέτα & сыр “extra”"
    CODE = "ÉP™12"

    def setUp(self):
        aisle = Aisle.objects.create(active=True)
        self.item = _make_item(aisle, name=self.PRODUCT, order_name=self.PRODUCT)
        self.client.post(f"/cart/{self.item.id}/add/", HTTP_X_REQUESTED_WITH="XMLHttpRequest")

    def _submit(self, name):
        return self.client.post(
            "/cart/submit/",
            data={
                "member_name": name,
                "member_email": "zoe@example.com",
                "member_phone": "01234 567890",
                "order_comments": "Merci – à mercredi 🙂",
            },
        )

    def test_cart_and_review_pages_show_unicode(self):
        response = self.client.post(
            "/cart/addwritein/",
            data={"writein_description": self.WRITEIN, "writein_code": self.CODE},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertContains(response, "Φέτα &amp; сыр “extra”")
        self.assertContains(response, self.CODE)
        self.assertContains(response, "Dove’s Farm crème fraîche – 500g €")

        self.client.post(
            "/cart/savedetails/",
            data={"member_name": self.NAME, "order_comments": "à mercredi 🙂"},
        )
        review = self.client.get("/cart/review/")
        self.assertContains(review, self.NAME)
        self.assertContains(review, "à mercredi 🙂")

    def test_order_with_unicode_everywhere_is_submitted(self):
        self.client.post(
            "/cart/addwritein/",
            data={"writein_description": self.WRITEIN, "writein_code": self.CODE},
        )

        response = self._submit(self.NAME)

        self.assertContains(response, "Your order has been submitted!")
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.subject, f"[FruityNuttersOrder] {self.NAME}")
        self.assertIn("Merci – à mercredi 🙂", message.body)
        filename, content, _ = message.attachments[0]
        self.assertEqual(filename, "zoe-obrien-muller_order_form.pdf")
        text = _pdf_text(content)
        self.assertIn(self.PRODUCT, text)
        self.assertIn(f"{self.WRITEIN} -- {self.CODE}", text)
        self.assertIn(self.NAME, text)

    def test_characters_the_pdf_font_lacks_are_marked_not_dropped(self):
        # No bundled font covers every script. The order must still go
        # through, and what could not be printed must be visibly marked:
        # a write-in that silently lost its description would be useless.
        self.client.post(
            "/cart/addwritein/",
            data={"writein_description": "抹茶 matcha 🍵", "writein_code": "MT-7"},
        )

        response = self._submit("小林 Yuki")

        self.assertContains(response, "Your order has been submitted!")
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.subject, "[FruityNuttersOrder] 小林 Yuki")
        filename, content, _ = message.attachments[0]
        self.assertEqual(filename, "yuki_order_form.pdf")
        text = _pdf_text(content)
        self.assertIn("□□ matcha □ -- MT-7", text)
        self.assertIn("□□ Yuki", text)
        self.assertIn(self.PRODUCT, text)

    def test_name_with_no_ascii_letters_still_gets_a_filename(self):
        self._submit("小林")
        self.assertEqual(mail.outbox[0].attachments[0][0], "order_form.pdf")


class AddToCartRedirectTestCase(TestCase):
    def setUp(self):
        self.item = _make_item(Aisle.objects.create(active=True))

    def _add(self, next_url):
        return self.client.post(f"/cart/{self.item.id}/add/", data={"next": next_url})

    def test_local_next_is_followed(self):
        self.assertRedirects(
            self._add("/catalogue/aisle/3/"), "/catalogue/aisle/3/", fetch_redirect_response=False
        )

    def test_other_site_next_falls_back_to_home(self):
        for target in (
            "https://example.org/login",
            "//example.org/login",
            "http:example.org",
            "/\\example.org",
            "javascript:alert(1)",
        ):
            with self.subTest(target=target):
                self.assertRedirects(self._add(target), "/", fetch_redirect_response=False)

    def test_missing_next_goes_home(self):
        response = self.client.post(f"/cart/{self.item.id}/add/")
        self.assertRedirects(response, "/", fetch_redirect_response=False)
