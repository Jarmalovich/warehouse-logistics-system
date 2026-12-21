from django.contrib import admin

from .models import StockBalance, StockDocument, StockDocumentLine, StockMovement


class StockDocumentLineInline(admin.TabularInline):
    model = StockDocumentLine
    extra = 0
    fields = (
        "product",
        "quantity",
        "from_cell",
        "to_cell",
        "cell",
        "expected_quantity",
    )
    readonly_fields = ("expected_quantity",)
    autocomplete_fields = ("product", "from_cell", "to_cell", "cell")


@admin.register(StockDocument)
class StockDocumentAdmin(admin.ModelAdmin):
    list_display = (
        "number",
        "doc_type",
        "status",
        "warehouse",
        "destination_warehouse",
        "counterparty",
        "document_date",
        "posted_at",
    )
    list_filter = ("doc_type", "status", "warehouse")
    search_fields = ("number", "note", "counterparty__name")
    list_select_related = ("warehouse", "destination_warehouse", "counterparty")
    date_hierarchy = "document_date"
    readonly_fields = ("number", "status", "posted_at", "created_at", "updated_at")
    inlines = (StockDocumentLineInline,)
    autocomplete_fields = ("counterparty",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(StockBalance)
class StockBalanceAdmin(admin.ModelAdmin):
    list_display = ("product", "cell", "quantity", "updated_at")
    list_select_related = ("product", "cell__zone__warehouse")
    search_fields = ("product__name", "product__sku", "cell__code")
    list_filter = ("cell__zone__warehouse",)
    readonly_fields = ("product", "cell", "quantity", "updated_at")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = ("created_at", "document", "product", "cell", "quantity_delta")
    list_select_related = ("document", "product", "cell__zone__warehouse")
    search_fields = ("document__number", "product__name", "product__sku", "cell__code")
    list_filter = ("document__doc_type", "cell__zone__warehouse")
    readonly_fields = ("document", "line", "product", "cell", "quantity_delta", "created_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
