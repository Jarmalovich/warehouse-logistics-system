from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView
from rest_framework.routers import DefaultRouter

from catalog.api import ProductViewSet, UnitViewSet
from warehouse.api import WarehouseViewSet
from .views import health

admin.site.site_header = "WareTrack"
admin.site.site_title = "WareTrack — администрирование"
admin.site.index_title = "Справочники и номенклатура"

router = DefaultRouter()
router.register("units", UnitViewSet, basename="unit")
router.register("products", ProductViewSet, basename="product")
router.register("warehouses", WarehouseViewSet, basename="warehouse")

urlpatterns = [
    path(
        "",
        RedirectView.as_view(pattern_name="admin:index", permanent=False),
        name="home",
    ),
    path("admin/", admin.site.urls),
    path("health/", health, name="health"),
    path("api/v1/", include(router.urls)),
]
