from django.contrib import admin

from .models import StorageCell, StorageZone, Warehouse


class StorageZoneInline(admin.TabularInline):
    model = StorageZone
    extra = 0
    fields = ("code", "name")
    show_change_link = True


class StorageCellInline(admin.TabularInline):
    model = StorageCell
    extra = 0
    fields = ("code",)
    show_change_link = True


@admin.register(Warehouse)
class WarehouseAdmin(admin.ModelAdmin):
    list_display = ("code", "name")
    search_fields = ("code", "name")
    inlines = (StorageZoneInline,)


@admin.register(StorageZone)
class StorageZoneAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "warehouse")
    list_select_related = ("warehouse",)
    list_filter = ("warehouse",)
    search_fields = ("code", "name", "warehouse__code", "warehouse__name")
    autocomplete_fields = ("warehouse",)
    inlines = (StorageCellInline,)

    def get_readonly_fields(self, request, obj=None):
        readonly = super().get_readonly_fields(request, obj)
        if obj is not None:
            return (*readonly, "warehouse")
        return readonly


@admin.register(StorageCell)
class StorageCellAdmin(admin.ModelAdmin):
    list_display = ("code", "zone", "warehouse")
    list_select_related = ("zone", "zone__warehouse")
    list_filter = ("zone__warehouse", "zone")
    search_fields = (
        "code",
        "zone__code",
        "zone__name",
        "zone__warehouse__code",
        "zone__warehouse__name",
    )

    def get_readonly_fields(self, request, obj=None):
        readonly = super().get_readonly_fields(request, obj)
        if obj is not None:
            return (*readonly, "zone")
        return readonly

    @admin.display(description="Склад", ordering="zone__warehouse__code")
    def warehouse(self, obj):
        return obj.zone.warehouse
