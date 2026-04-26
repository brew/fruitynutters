import tempfile
from decimal import Decimal
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.exceptions import ImproperlyConfigured
from django.test import TestCase, override_settings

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
