from django.contrib import messages
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.shortcuts import redirect
from django.urls import reverse_lazy
from django.views.generic import (CreateView, DeleteView, DetailView,
                                  ListView, UpdateView)

from accounts.mixins import RoleRequiredMixin
from accounts.models import CustomUser

from .forms import PlantForm
from .models import Plant, MAX_PLANTS_PER_USER


class OwnerPlantMixin(RoleRequiredMixin):
    allowed_roles = (CustomUser.Role.PLANT_OWNER,)
    model = Plant

    def get_queryset(self):
        return Plant.objects.filter(owner=self.request.user)


class PlantListView(OwnerPlantMixin, ListView):
    template_name = "plants/plant_list.html"
    context_object_name = "plants"

    def get_queryset(self):
        qs = super().get_queryset()
        q = self.request.GET.get("q", "").strip()
        if q:
            qs = qs.filter(Q(name__icontains=q) | Q(species__icontains=q))
        return qs.order_by("name")

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["q"] = self.request.GET.get("q", "")
        ctx["plant_count"] = Plant.objects.filter(owner=self.request.user).count()
        ctx["max_plants"] = MAX_PLANTS_PER_USER
        return ctx


class PlantDetailView(OwnerPlantMixin, DetailView):
    template_name = "plants/plant_detail.html"
    context_object_name = "plant"

    def get_context_data(self, **kwargs):
        from care.models import CareType
        ctx = super().get_context_data(**kwargs)
        schedules = list(self.object.schedules.select_related("care_type")
                         .prefetch_related("tasks"))
        for s in schedules:
            s.next_task = next((t for t in s.tasks.all() if t.is_pending), None)
        ctx["schedules"] = schedules
        used = [s.care_type_id for s in schedules]
        ctx["can_add_schedule"] = CareType.objects.filter(is_active=True) \
            .exclude(pk__in=used).exists()
        return ctx


class PlantFormMixin:
    form_class = PlantForm
    template_name = "plants/plant_form.html"

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["owner"] = self.request.user
        return kwargs

    def form_invalid(self, form):
        messages.error(self.request, "Please fix the errors below.")
        return super().form_invalid(form)


class PlantCreateView(PlantFormMixin, OwnerPlantMixin, CreateView):
    def form_valid(self, form):
        limit_reached = False
        try:
            with transaction.atomic():
                CustomUser.objects.select_for_update().get(pk=self.request.user.pk)
                if Plant.objects.filter(owner=self.request.user).count() >= MAX_PLANTS_PER_USER:
                    limit_reached = True
                else:
                    form.instance.owner = self.request.user
                    self.object = form.save()
        except IntegrityError:
            form.add_error("name", "You already have a plant with this name.")
            return self.form_invalid(form)
        if limit_reached:
            form.add_error(None, f"You have reached the limit of {MAX_PLANTS_PER_USER} plants. "
                                 "Delete a plant before adding a new one.")
            return self.form_invalid(form)
        messages.success(self.request, f"{self.object.name} was added to your garden.")
        return redirect(self.get_success_url())

    def get_success_url(self):
        return reverse_lazy("plant_detail", args=[self.object.pk])


class PlantUpdateView(PlantFormMixin, OwnerPlantMixin, UpdateView):
    def form_valid(self, form):
        try:
            with transaction.atomic():
                self.object = form.save()
        except IntegrityError:
            form.add_error("name", "You already have a plant with this name.")
            return self.form_invalid(form)
        messages.success(self.request, f"{self.object.name} was updated.")
        return redirect(self.get_success_url())

    def get_success_url(self):
        return reverse_lazy("plant_detail", args=[self.object.pk])


class PlantDeleteView(OwnerPlantMixin, DeleteView):
    template_name = "plants/plant_confirm_delete.html"
    context_object_name = "plant"
    success_url = reverse_lazy("plant_list")

    def form_valid(self, form):
        name = self.object.name
        response = super().form_valid(form)
        messages.success(self.request, f"{name} and its care history were deleted.")
        return response
