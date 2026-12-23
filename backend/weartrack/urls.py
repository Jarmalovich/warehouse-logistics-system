from django.contrib import admin
from django.urls import include, path, re_path
from django.views.static import serve
from rest_framework.routers import DefaultRouter

from catalog.api import (
    CounterpartyViewSet,
    ProductViewSet,
    UnitViewSet,
)
from stock.api import (
    StockBalanceViewSet,
    StockDocumentViewSet,
    StockMovementViewSet,
)
from warehouse.api import WarehouseViewSet
from .views import FRONTEND_DIR, frontend_index, health

admin.site.site_header = "WareTrack"
admin.site.site_title = "WareTrack — администрирование"
admin.site.index_title = "Справочники и номенклатура"

router = DefaultRouter()
router.register("units", UnitViewSet, basename="unit")
router.register("products", ProductViewSet, basename="product")
router.register("counterparties", CounterpartyViewSet, basename="counterparty")
router.register("warehouses", WarehouseViewSet, basename="warehouse")
router.register("documents", StockDocumentViewSet, basename="document")
router.register("balances", StockBalanceViewSet, basename="balance")
router.register("movements", StockMovementViewSet, basename="movement")

urlpatterns = [
    path("", frontend_index, name="home"),
    re_path(
        r"^(?P<path>app\.js|style\.css)$",
        serve,
        {"document_root": FRONTEND_DIR},
    ),
    path("admin/", admin.site.urls),
    path("health/", health, name="health"),
    path("api/v1/auth/", include("accounts.urls")),
    path("api/v1/", include(router.urls)),
]
