from django.contrib import admin
from .models import Plant


@admin.register(Plant)
class PlantAdmin(admin.ModelAdmin):
    list_display = ["name", "species", "location", "owner", "date_acquired"]
    list_filter = ["owner"]
    search_fields = ["name", "species", "owner__username"]
