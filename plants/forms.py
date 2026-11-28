from django import forms
from django.utils import timezone

from .models import Plant, MAX_PLANTS_PER_USER


class PlantForm(forms.ModelForm):
    class Meta:
        model = Plant
        fields = ("name", "species", "location", "date_acquired", "notes")
        widgets = {
            "date_acquired": forms.DateInput(attrs={"type": "date"}),
            "notes": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, owner=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.owner = owner

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        if not name:
            raise forms.ValidationError("Plant name is required.")
        dupes = Plant.objects.filter(owner=self.owner, name__iexact=name)
        if self.instance.pk:
            dupes = dupes.exclude(pk=self.instance.pk)
        if dupes.exists():
            raise forms.ValidationError("You already have a plant with this name.")
        return name

    def clean_date_acquired(self):
        d = self.cleaned_data.get("date_acquired")
        if d and d > timezone.localdate():
            raise forms.ValidationError("Date acquired cannot be in the future.")
        return d

    def clean(self):
        cleaned = super().clean()
        if not self.instance.pk and self.owner is not None:
            if Plant.objects.filter(owner=self.owner).count() >= MAX_PLANTS_PER_USER:
                raise forms.ValidationError(
                    f"You have reached the limit of {MAX_PLANTS_PER_USER} plants. "
                    "Delete a plant before adding a new one.")
        return cleaned
