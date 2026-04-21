import datetime
from decimal import Decimal

from django.db import models

from fruitynutters.catalogue.models import Item

"""
These models are loosely based on models in the Shop app used by
http://www.satchmoproject.com/ [BSD]
"""


class Cart(models.Model):
    """Store items currently in a cart."""

    date_created = models.DateField(auto_now_add=True)
    date_updated = models.DateField(auto_now=True)

    cart_comment = models.TextField(null=True, blank=True, default="")
    cart_username = models.CharField(
        max_length=60, null=True, blank=True, default=""
    )
    cart_useremail = models.CharField(
        max_length=60, null=True, blank=True, default=""
    )
    cart_userphone = models.CharField(
        max_length=60, null=True, blank=True, default=""
    )

    CART_BUNDLE_ADDED_NOTICE = (
        "Note the quantity of Pick n Mix items can't be updated in the "
        "Shopping List. To update a Pick n Mix item, remove it and add it again."
    )
    CART_BUNDLE_UPDATE_WARNING = (
        "The quantity of Pick n Mix items can't be updated in the Shopping List. "
        "To update a Pick n Mix item, remove it and add it again."
    )
    CART_BUNDLE_UPDATE_ERROR = "A problem. lol?"
    CART_ITEM_UNAVAILABLE_ERROR = "Sorry, this item isn't currently available."
    CART_INVALID_UPDATE_NUMBER_ERROR = (
        "Please ensure you only update with whole numbers."
    )

    def _get_count(self):
        """Quantity of items in the cart."""
        count = 0
        for item in self.cartitem_set.all():
            count += item.quantity
        count += self.cartwriteinitem_set.count()
        count += self.cartvirtualshopitem_set.count()
        return count

    num_items = property(_get_count)

    def _get_total(self):
        total = Decimal("0")
        for item in self.cartitem_set.all():
            total += item.line_total
        return total

    total = property(_get_total)

    def __iter__(self):
        return iter(self.cartitem_set.all())

    def __len__(self):
        return self.cartitem_set.count()

    def __str__(self):
        return "Shopping Cart ({0})".format(self.date_created)

    def add_item(self, chosen_item, number_added, bundle_items=None):
        """Add items to the cart.

        chosen_item   The product to add.
        number_added  Number to add.
        bundle_items  List of (Item, quantity) tuples for bundled subitems.
        """
        item_to_modify, _created = CartItem.objects.get_or_create(
            cart=self, product=chosen_item, defaults={"quantity": 0}
        )

        if bundle_items:
            if not item_to_modify.cart_bundle:
                bundle = Cart()
                bundle.save()
                item_to_modify.cart_bundle = bundle
            for bundle_item, bundle_item_quantity in bundle_items:
                item_to_modify.cart_bundle.add_item(bundle_item, bundle_item_quantity)

        item_to_modify.quantity += number_added
        item_to_modify.save()
        return item_to_modify

    def remove_multiple_cart_item(self, chosen_item_id):
        """Collapse any duplicate cart rows for the same product down to one.

        Guards against a double-click race when adding to cart.
        """
        try:
            CartItem.objects.get(cart=self, product__id=chosen_item_id)
        except CartItem.MultipleObjectsReturned:
            duplicates = self.cartitem_set.filter(product__id=chosen_item_id)[1:]
            for duplicate in duplicates:
                duplicate.delete()

    def update_item(self, update_item, quantity):
        item_to_modify = self.cartitem_set.get(product__id=update_item.id)
        item_to_modify.quantity = quantity
        if item_to_modify.quantity <= 0:
            item_to_modify.delete()
            self.save()
        else:
            item_to_modify.save()

    def remove_item(self, chosen_item_id, number_removed=None):
        item_to_modify = self.cartitem_set.get(product__id=chosen_item_id)
        if not number_removed:
            number_removed = item_to_modify.quantity
        item_to_modify.quantity -= number_removed
        if item_to_modify.quantity <= 0:
            item_to_modify.delete()
        self.save()

    def add_writein_item(self, name, code):
        writein = CartWriteinItem(cart=self, name=name, code=code)
        self.cartwriteinitem_set.add(writein, bulk=False)
        writein.save()
        return writein

    def remove_writein_item(self, writein_item_id):
        writein = self.cartwriteinitem_set.get(id__exact=writein_item_id)
        writein.delete()
        self.save()

    def add_virtualshop_item(self, name, quantity=1):
        virtualshop_item = CartVirtualShopItem(
            cart=self, name=name, quantity=quantity
        )
        self.cartvirtualshopitem_set.add(virtualshop_item, bulk=False)
        virtualshop_item.save()
        return virtualshop_item

    def remove_virtualshop_item(self, virtualshop_item_id):
        virtualshop_item = self.cartvirtualshopitem_set.get(
            id__exact=virtualshop_item_id
        )
        virtualshop_item.delete()
        self.save()

    def empty(self):
        for item in self.cartitem_set.all():
            if item.cart_bundle:
                item.cart_bundle.empty()
            item.delete()
        for writein in self.cartwriteinitem_set.all():
            writein.delete()
        for virtualshop_item in self.cartvirtualshopitem_set.all():
            virtualshop_item.delete()
        self.save()

    def save(self, *args, **kwargs):
        if not self.pk:
            self.date_created = datetime.datetime.now()
        super().save(*args, **kwargs)

    class Meta:
        verbose_name = "Shopping Cart"
        verbose_name_plural = "Shopping Carts"


class CartItem(models.Model):
    """An individual item in the cart."""

    cart = models.ForeignKey(Cart, verbose_name="Cart", on_delete=models.CASCADE)
    product = models.ForeignKey(
        Item, verbose_name="Catalogue Item", on_delete=models.CASCADE
    )
    quantity = models.IntegerField("Quantity")
    cart_bundle = models.ForeignKey(
        "Cart",
        null=True,
        blank=True,
        related_name="bundle_owner",
        on_delete=models.CASCADE,
    )

    def _get_line_total(self):
        """Price for this line — unit price × quantity."""
        try:
            return self.product.price * self.quantity
        except TypeError:
            return "Not for sale"

    line_total = property(_get_line_total)

    def _product_has_bundle(self):
        return self.product.has_bundle

    has_bundle = property(_product_has_bundle)

    def delete(self, *args, **kwargs):
        """Delete any associated bundle cart before deleting this row."""
        try:
            bundle_cart_id = self.cart_bundle.id
            self.cart_bundle = None
            self.save()
            Cart.objects.get(id__exact=bundle_cart_id).delete()
        except AttributeError:
            pass
        super().delete(*args, **kwargs)

    def __str__(self):
        return "{0} x {1}, {2}".format(
            self.quantity, self.product.name, self.line_total
        )

    class Meta:
        verbose_name = "Cart Item"
        verbose_name_plural = "Cart Items"


class CartWriteinItem(models.Model):
    """Model for a write-in item."""

    cart = models.ForeignKey(Cart, verbose_name="Cart", on_delete=models.CASCADE)
    name = models.CharField(max_length=140)
    code = models.CharField(max_length=20)

    def __str__(self):
        return self.name


class CartVirtualShopItem(models.Model):
    """Model for a virtual shop item."""

    cart = models.ForeignKey(Cart, verbose_name="Cart", on_delete=models.CASCADE)
    name = models.CharField(max_length=140)
    quantity = models.IntegerField("Quantity")

    def __str__(self):
        return self.name
