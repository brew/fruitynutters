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
        self.assertEqual(
            self._item(measure_per_unit=25, measure_type="g").size, "25g"
        )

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
        self.page = Page.objects.create(
            name="index", title="Home", body="<p>Welcome</p>"
        )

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
        self.active_aisle = Aisle.objects.create(
            active=True, name="Grains", sort_name="grains"
        )
        self.inactive_aisle = Aisle.objects.create(
            active=False, name="Hidden", sort_name="hidden"
        )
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
        response = self.client.get(
            "/catalogue/aisle/{0}/".format(self.active_aisle.id)
        )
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
        user = get_user_model().objects.create_user(
            "staff", "s@s.com", "pw", is_staff=True
        )
        client = Client()
        client.force_login(user)
        response = client.get("/catalogue/reset/")
        self.assertEqual(response.status_code, 302)
        self.item.refresh_from_db()
        self.assertFalse(self.item.new_changed)
        self.assertEqual(self.item.price_change, "no_change")
