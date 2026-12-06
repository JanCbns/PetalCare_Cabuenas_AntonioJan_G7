from django.conf import settings
from django.contrib import admin
from django.urls import path, include, re_path
from django.views.static import serve

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("accounts.urls")),
    path("accounts/", include("django.contrib.auth.urls")),
    path("plants/", include("plants.urls")),
    path("care/", include("care.urls")),
    path("", include("dashboard.urls")),
    re_path(
        r"^%s(?P<path>.*)$" % settings.MEDIA_URL.lstrip("/"),
        serve,
        {"document_root": settings.MEDIA_ROOT},
    ),
]

handler403 = "petalcare.views.handler403"
handler404 = "petalcare.views.handler404"
handler500 = "petalcare.views.handler500"