from django.contrib import admin

from .models import Barcode, Counterparty, Product, ProductAttribute, Unit


@admin.register(Unit)
class UnitAdmin(admin.ModelAdmin):
    list_display = ("code", "name")
    search_fields = ("code", "name")
    ordering = ("code",)


class BarcodeInline(admin.TabularInline):
    model = Barcode
    extra = 0
    fields = ("code",)
    show_change_link = True


class ProductAttributeInline(admin.TabularInline):
    model = ProductAttribute
    extra = 0
    fields = ("name", "value")
    show_change_link = True


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("sku", "name", "unit")
    list_select_related = ("unit",)
    search_fields = ("name", "sku")
    list_filter = ("unit",)
    inlines = (BarcodeInline, ProductAttributeInline)


@admin.register(ProductAttribute)
class ProductAttributeAdmin(admin.ModelAdmin):
    list_display = ("name", "value", "product")
    list_select_related = ("product",)
    search_fields = ("name", "value", "product__name", "product__sku")
    autocomplete_fields = ("product",)


@admin.register(Barcode)
class BarcodeAdmin(admin.ModelAdmin):
    list_display = ("code", "product")
    list_select_related = ("product",)
    search_fields = ("code", "product__name", "product__sku")
    autocomplete_fields = ("product",)


@admin.register(Counterparty)
class CounterpartyAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "kind")
    list_filter = ("kind",)
    search_fields = ("code", "name")
