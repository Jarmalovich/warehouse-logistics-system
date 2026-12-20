from django.contrib import admin
from django.urls import path
from django.views.generic import RedirectView

from .views import health

admin.site.site_header = "WareTrack"
admin.site.site_title = "WareTrack — администрирование"
admin.site.index_title = "Справочники и номенклатура"

urlpatterns = [
    path(
        "",
        RedirectView.as_view(pattern_name="admin:index", permanent=False),
        name="home",
    ),
    path("admin/", admin.site.urls),
    path("health/", health, name="health"),
]
