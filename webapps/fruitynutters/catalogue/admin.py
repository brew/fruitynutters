from django.contrib import admin

from .forms import PageAdminModelForm
from .models import Aisle, Brand, Bundle, Item, Page


@admin.register(Aisle)
class AisleAdmin(admin.ModelAdmin):
    fieldsets = (
        (None, {"fields": (("name", "sort_name"), "description", "active")}),
    )
    list_display = ("name", "sort_name", "active")
    prepopulated_fields = {"sort_name": ("name",)}


@admin.register(Brand)
class BrandAdmin(admin.ModelAdmin):
    list_display = ("name",)
    search_fields = ["name"]


@admin.register(Item)
class ItemAdmin(admin.ModelAdmin):
    fieldsets = (
        (
            None,
            {
                "fields": (
                    ("name", "sort_name"),
                    "order_name",
                    ("aisle", "brand"),
                    ("active", "organic", "new_changed"),
                    "bundle",
                    "picking_order",
                )
            },
        ),
        (
            "Price options",
            {
                "fields": (
                    ("unit_number", "measure_per_unit", "measure_type"),
                    "price",
                    "price_change",
                )
            },
        ),
    )
    radio_fields = {"price_change": admin.HORIZONTAL}
    list_display = (
        "id",
        "active",
        "name",
        "order_name",
        "price",
        "brand",
        "sort_name",
        "unit_number",
        "size",
        "aisle",
        "picking_order",
        "organic",
        "_has_bundle",
    )
    list_editable = ("active", "name", "order_name", "price")
    search_fields = ["name", "id"]
    list_filter = ["aisle"]
    prepopulated_fields = {"order_name": ("name",)}
    save_as = True


@admin.register(Bundle)
class BundleAdmin(admin.ModelAdmin):
    filter_horizontal = ("items",)


@admin.register(Page)
class PageAdmin(admin.ModelAdmin):
    list_display = ("name", "title")
    form = PageAdminModelForm
