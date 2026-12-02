from django.contrib import messages
from django.db import IntegrityError
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View
from django.views.generic import CreateView, DeleteView, ListView, UpdateView

from accounts.mixins import RoleRequiredMixin
from accounts.models import CustomUser
from plants.models import Plant

from .forms import ScheduleForm
from .models import CareSchedule, CareTask, CareType

DUPLICATE_SCHEDULE_MESSAGE = "A schedule for this care type already exists for this plant."


class OwnerOnlyMixin(RoleRequiredMixin):
    allowed_roles = (CustomUser.Role.PLANT_OWNER,)


def redirect_back(request, default="task_list"):
    destination = request.POST.get("next", "")
    if destination and url_has_allowed_host_and_scheme(
            destination, allowed_hosts={request.get_host()},
            require_https=request.is_secure()):
        return redirect(destination)
    return redirect(default)


class ScheduleCreateView(OwnerOnlyMixin, CreateView):
    form_class = ScheduleForm
    template_name = "care/schedule_form.html"

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and request.user.role in self.allowed_roles:
            self.plant = get_object_or_404(Plant, pk=kwargs["plant_pk"], owner=request.user)
            if not CareType.objects.filter(is_active=True).exclude(
                    pk__in=self.plant.schedules.values_list("care_type_id", flat=True)).exists():
                messages.error(request, f"{self.plant.name} already has a schedule "
                                        "for every available care type.")
                return redirect("plant_detail", pk=self.plant.pk)
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["plant"] = self.plant
        return kwargs

    def get_initial(self):
        return {"start_datetime": timezone.localtime().replace(second=0, microsecond=0)}

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["plant"] = self.plant
        return ctx

    def form_valid(self, form):
        try:
            self.object = form.save()
        except IntegrityError:
            form.add_error(None, DUPLICATE_SCHEDULE_MESSAGE)
            return self.form_invalid(form)
        messages.success(self.request, f"{self.object.care_type} schedule added for "
                                       f"{self.plant.name}. The first task has been created.")
        return redirect("plant_detail", pk=self.plant.pk)

    def form_invalid(self, form):
        messages.error(self.request, "Please fix the errors below.")
        return super().form_invalid(form)


class ScheduleUpdateView(OwnerOnlyMixin, UpdateView):
    form_class = ScheduleForm
    template_name = "care/schedule_form.html"
    context_object_name = "schedule"

    def get_queryset(self):
        return CareSchedule.objects.filter(user=self.request.user).select_related("plant", "care_type")

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["plant"] = self.object.plant
        return kwargs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["plant"] = self.object.plant
        return ctx

    def form_valid(self, form):
        try:
            self.object = form.save()
        except IntegrityError:
            form.add_error(None, "This schedule could not be saved. Please try again.")
            return self.form_invalid(form)
        messages.success(self.request, f"{self.object.care_type} schedule updated.")
        return redirect("plant_detail", pk=self.object.plant_id)

    def form_invalid(self, form):
        messages.error(self.request, "Please fix the errors below.")
        return super().form_invalid(form)


class ScheduleDeleteView(OwnerOnlyMixin, DeleteView):
    template_name = "care/schedule_confirm_delete.html"
    context_object_name = "schedule"

    def get_queryset(self):
        return CareSchedule.objects.filter(user=self.request.user).select_related("plant", "care_type")

    def get_success_url(self):
        return reverse("plant_detail", args=[self.object.plant_id])

    def form_valid(self, form):
        label = f"{self.object.care_type} schedule for {self.object.plant.name}"
        response = super().form_valid(form)
        messages.success(self.request, f"{label} was deleted.")
        return response


class TaskListView(OwnerOnlyMixin, ListView):
    template_name = "care/task_list.html"
    context_object_name = "tasks"
    paginate_by = 20
    FILTERS = {"pending": "Pending", "overdue": "Overdue", "done": "Done",
               "skipped": "Skipped", "missed": "Missed", "all": "All"}

    def get_filter(self):
        f = self.request.GET.get("status", "pending")
        return f if f in self.FILTERS else "pending"

    def get_queryset(self):
        qs = (CareTask.objects.filter(user=self.request.user)
              .select_related("schedule__plant", "schedule__care_type"))
        f = self.get_filter()
        if f == "pending":
            return qs.filter(status=CareTask.Status.PENDING).order_by("due_datetime")
        if f == "overdue":
            return qs.filter(status=CareTask.Status.PENDING,
                             due_datetime__lt=timezone.now()).order_by("due_datetime")
        if f in ("done", "skipped"):
            return qs.filter(status=f.upper()).order_by("-completed_at")
        if f == "missed":
            return qs.filter(status=CareTask.Status.MISSED).order_by("-due_datetime")
        return qs.order_by("-due_datetime")

    def paginate_queryset(self, queryset, page_size):
        paginator = self.get_paginator(
            queryset, page_size, orphans=self.get_paginate_orphans(),
            allow_empty_first_page=self.get_allow_empty())
        page = paginator.get_page(self.request.GET.get(self.page_kwarg))
        return paginator, page, page.object_list, page.has_other_pages()

    def get_undoable_ids(self):
        latest = {}
        recorded = (CareTask.objects
                    .filter(user=self.request.user,
                            status__in=[CareTask.Status.DONE, CareTask.Status.SKIPPED])
                    .order_by("completed_at", "due_datetime", "pk")
                    .values_list("pk", "schedule_id"))
        for pk, schedule_id in recorded:
            latest[schedule_id] = pk
        return set(latest.values())

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["filters"] = self.FILTERS
        ctx["current"] = self.get_filter()
        ctx["undo_ids"] = self.get_undoable_ids()
        return ctx


class TaskResolveView(OwnerOnlyMixin, View):
    status = None
    http_method_names = ["post"]

    def post(self, request, pk):
        task = get_object_or_404(CareTask.objects.select_related("schedule__plant", "schedule__care_type"),
                                 pk=pk, user=request.user)
        label = f"{task.schedule.care_type} for {task.schedule.plant.name}"
        try:
            nxt = task.resolve(self.status)
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            verb = "marked as done" if self.status == CareTask.Status.DONE else "skipped"
            extra = f" Next due {timezone.localtime(nxt.due_datetime):%b %d, %Y %I:%M %p}." if nxt else ""
            messages.success(request, f"{label} {verb}.{extra}")
        return redirect_back(request)


class TaskReopenView(OwnerOnlyMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        task = get_object_or_404(CareTask.objects.select_related("schedule__plant", "schedule__care_type"),
                                 pk=pk, user=request.user)
        label = f"{task.schedule.care_type} for {task.schedule.plant.name}"
        try:
            task.reopen()
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, f"{label} was set back to pending.")
        return redirect_back(request)
