from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import Client, TestCase

from fruitynutters.catalogue.models import Aisle, Item, Page


class AisleModelTestCase(TestCase):
    def test_get_next_none(self):
        aisle = Aisle.objects.create(active=True)
        self.assertIsNone(aisle.get_next_aisle())

    def test_get_previous_none(self):
        aisle = Aisle.objects.create(active=True)
        self.assertIsNone(aisle.get_previous_aisle())

    def test_get_next_previous(self):
        aisle_a = Aisle.objects.create(active=True, name="A", sort_name="a")
        aisle_b = Aisle.objects.create(active=True, name="B", sort_name="b")
        aisle_c = Aisle.objects.create(active=True, name="C", sort_name="c")

        self.assertEqual(aisle_b.get_next_aisle(), aisle_c)
        self.assertEqual(aisle_b.get_previous_aisle(), aisle_a)

    def test_str(self):
        aisle = Aisle.objects.create(active=True, name="Grains", sort_name="grains")
        self.assertEqual(str(aisle), "Grains")


class ItemSizeTestCase(TestCase):
    def setUp(self):
        self.aisle = Aisle.objects.create(active=True)

    def _item(self, **extra):
        defaults = {
            "name": "My Product",
            "active": True,
            "organic": True,
            "new_changed": False,
            "unit_number": 1,
            "aisle": self.aisle,
            "price": Decimal("2.50"),
        }
        defaults.update(extra)
        return Item.objects.create(**defaults)

    def test_size_none(self):
        self.assertIsNone(self._item().size)

    def test_size_with_type(self):
        self.assertEqual(self._item(measure_per_unit=25, measure_type="g").size, "25g")

    def test_size_with_no_type(self):
        self.assertEqual(self._item(measure_per_unit=25).size, "25")


class ItemHasBundleTestCase(TestCase):
    def setUp(self):
        self.aisle = Aisle.objects.create(active=True)

    def test_no_bundle(self):
        item = Item.objects.create(
            name="A",
            active=True,
            organic=True,
            new_changed=False,
            unit_number=1,
            aisle=self.aisle,
        )
        self.assertFalse(item.has_bundle)


class InfoPageViewTestCase(TestCase):
    def setUp(self):
        self.page = Page.objects.create(name="index", title="Home", body="<p>Welcome</p>")

    def test_info_page_renders(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Home")
        self.assertContains(response, "<p>Welcome</p>")

    def test_info_page_other_name(self):
        Page.objects.create(name="tips", title="Website tips", body="tips")
        response = self.client.get("/tips/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Website tips")

    def test_info_page_missing_returns_404(self):
        response = self.client.get("/donations/")
        self.assertEqual(response.status_code, 404)


class AisleViewsTestCase(TestCase):
    def setUp(self):
        self.active_aisle = Aisle.objects.create(active=True, name="Grains", sort_name="grains")
        self.inactive_aisle = Aisle.objects.create(active=False, name="Hidden", sort_name="hidden")
        Item.objects.create(
            name="Oats",
            order_name="Oats",
            active=True,
            organic=True,
            new_changed=False,
            unit_number=1,
            aisle=self.active_aisle,
            price=Decimal("1.00"),
        )
        Item.objects.create(
            name="Secret",
            order_name="Secret",
            active=False,
            organic=False,
            new_changed=False,
            unit_number=1,
            aisle=self.active_aisle,
        )

    def test_aisle_index_only_active(self):
        response = self.client.get("/catalogue/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Grains")
        self.assertNotContains(response, "Hidden")

    def test_aisle_index_cache_control(self):
        response = self.client.get("/catalogue/")
        self.assertIn("no-cache", response["Cache-Control"])

    def test_aisle_detail_only_active_items(self):
        response = self.client.get(f"/catalogue/aisle/{self.active_aisle.id}/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Oats")
        self.assertNotContains(response, "Secret")

    def test_aisle_detail_404(self):
        response = self.client.get("/catalogue/aisle/99999/")
        self.assertEqual(response.status_code, 404)


class ResetItemsTestCase(TestCase):
    def setUp(self):
        self.aisle = Aisle.objects.create(active=True)
        self.item = Item.objects.create(
            name="Item",
            order_name="Item",
            active=True,
            organic=True,
            new_changed=True,
            unit_number=1,
            aisle=self.aisle,
            price=Decimal("1.00"),
            price_change="increase",
        )

    def test_reset_requires_staff(self):
        response = self.client.get("/catalogue/reset/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login/", response["Location"])

    def test_reset_resets_flags(self):
        user = get_user_model().objects.create_user("staff", "s@s.com", "pw", is_staff=True)
        client = Client()
        client.force_login(user)
        response = client.get("/catalogue/reset/")
        self.assertEqual(response.status_code, 302)
        self.item.refresh_from_db()
        self.assertFalse(self.item.new_changed)
        self.assertEqual(self.item.price_change, "no_change")


class CustomAdminTestCase(TestCase):
    """Locks in the custom admin behaviour the cooperative relies on."""

    def setUp(self):
        self.admin = get_user_model().objects.create_superuser("super", "super@example.com", "pw")
        self.client.force_login(self.admin)
        self.aisle = Aisle.objects.create(active=True, name="Nuts", sort_name="04")
        self.item = Item.objects.create(
            name="Walnuts",
            sort_name="walnuts",
            order_name="Walnuts",
            active=True,
            organic=True,
            new_changed=False,
            unit_number=1,
            aisle=self.aisle,
            price=Decimal("11.50"),
            price_change="no_change",
        )

    # --- Reset items action ---

    def test_reset_items_button_rendered_on_item_changelist(self):
        """The `{% block object-tools-items %}` override injects a
        'Reset items' link via inline JS in the item changelist template."""
        response = self.client.get("/admin/catalogue/item/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="reset_items_button"')
        self.assertContains(response, "/catalogue/reset/")

    def test_reset_items_collapsible_filter_script_rendered(self):
        """The custom change_list.html also loads the jQuery click-to-toggle
        filter script."""
        response = self.client.get("/admin/catalogue/item/")
        self.assertContains(response, "fn_admin_reset_items.js")
        self.assertContains(response, "#changelist-filter")

    # --- Inline-editable changelist cells ---

    def test_item_changelist_has_inline_editable_inputs(self):
        """ItemAdmin.list_editable exposes active/name/order_name/price as
        form fields rendered inline in the changelist table."""
        response = self.client.get("/admin/catalogue/item/")
        self.assertContains(
            response,
            'name="form-0-active"',
            msg_prefix="active should be inline-editable",
        )
        self.assertContains(response, 'name="form-0-name"')
        self.assertContains(response, 'name="form-0-order_name"')
        self.assertContains(response, 'name="form-0-price"')

    def test_item_changelist_inline_edit_saves(self):
        """Submitting the inline-edit form with changed values persists them."""
        response = self.client.post(
            "/admin/catalogue/item/",
            data={
                "form-TOTAL_FORMS": "1",
                "form-INITIAL_FORMS": "1",
                "form-MIN_NUM_FORMS": "0",
                "form-MAX_NUM_FORMS": "1000",
                "form-0-id": str(self.item.id),
                "form-0-active": "on",
                "form-0-name": "Walnut halves",
                "form-0-order_name": "Walnut Halves",
                "form-0-price": "12.00",
                "_save": "Save",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.item.refresh_from_db()
        self.assertEqual(self.item.name, "Walnut halves")
        self.assertEqual(self.item.order_name, "Walnut Halves")
        self.assertEqual(self.item.price, Decimal("12.00"))

    # --- save_as ("Save as new") on ItemAdmin ---

    def test_item_change_form_has_save_as_new_button(self):
        response = self.client.get(f"/admin/catalogue/item/{self.item.id}/change/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="_saveasnew"')

    def test_item_save_as_new_creates_duplicate(self):
        """Submitting _saveasnew on the change form should create a new Item
        with the edited values rather than overwriting the original."""
        original_id = self.item.id
        response = self.client.post(
            f"/admin/catalogue/item/{self.item.id}/change/",
            data={
                "name": "Walnut pieces",
                "sort_name": "walnut-pieces",
                "order_name": "Walnut Pieces",
                "aisle": str(self.aisle.id),
                "active": "on",
                "organic": "on",
                "new_changed": "on",
                "unit_number": "1",
                "price": "4.95",
                "price_change": "no_change",
                "picking_order": "9",
                "_saveasnew": "Save as new",
            },
        )
        self.assertIn(response.status_code, (200, 302))
        self.assertTrue(Item.objects.filter(id=original_id).exists())
        self.assertTrue(Item.objects.filter(name="Walnut pieces").exclude(id=original_id).exists())

    # --- WYMEditor rich-text widget on PageAdmin ---

    def test_page_admin_add_form_wires_up_wymeditor(self):
        response = self.client.get("/admin/catalogue/page/add/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="wymeditor"')
        self.assertContains(response, "jQuery('#id_body').wymeditor")
        self.assertContains(response, "jquery.wymeditor.js")

    def test_page_admin_change_form_keeps_wymeditor(self):
        page = Page.objects.create(name="home", title="Home", body="<p>hi</p>")
        response = self.client.get(f"/admin/catalogue/page/{page.id}/change/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="wymeditor"')

    # --- Prepopulated slug fields ---

    def test_aisle_add_form_prepopulates_sort_name_from_name(self):
        response = self.client.get("/admin/catalogue/aisle/add/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "prepopulate")
        self.assertContains(response, "#id_sort_name")
        self.assertContains(response, "#id_name")

    def test_item_add_form_prepopulates_order_name_from_name(self):
        response = self.client.get("/admin/catalogue/item/add/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "prepopulate")
        self.assertContains(response, "#id_order_name")
        self.assertContains(response, "#id_name")

    # --- Branded admin chrome ---

    def test_admin_branding_override(self):
        response = self.client.get("/admin/")
        self.assertContains(response, "Fruity Nutters administration")
        self.assertContains(response, "Fruity Nutters Admin")


class AdminDocsTestCase(TestCase):
    def setUp(self):
        self.client.force_login(
            get_user_model().objects.create_superuser("docs-admin", "docs@example.com", "pw")
        )

    def test_admin_documentation_is_available(self):
        response = self.client.get("/admin/doc/")

        self.assertEqual(response.status_code, 200)
        self.assertTemplateNotUsed(response, "admin_doc/missing_docutils.html")

    def test_model_documentation_renders(self):
        for url in ("/admin/doc/models/", "/admin/doc/models/catalogue.item/", "/admin/doc/views/"):
            with self.subTest(url=url):
                response = self.client.get(url)

                self.assertEqual(response.status_code, 200)
                self.assertTemplateNotUsed(response, "admin_doc/missing_docutils.html")
