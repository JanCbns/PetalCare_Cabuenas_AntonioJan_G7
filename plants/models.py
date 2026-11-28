from django.conf import settings
from django.db import models
from django.db.models.functions import Lower

MAX_PLANTS_PER_USER = 50


class Plant(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                              related_name="plants")
    name = models.CharField(max_length=100)
    species = models.CharField(max_length=100, blank=True)
    location = models.CharField(max_length=100, blank=True)
    date_acquired = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            # A user cannot have two plants with the same name (case-insensitive).
            models.UniqueConstraint(Lower("name"), "owner",
                                    name="unique_plant_name_per_owner"),
        ]

    def __str__(self):
        return self.name
