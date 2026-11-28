from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.views.generic import CreateView, DeleteView, ListView, UpdateView

from accounts.mixins import RoleRequiredMixin
from accounts.models import CustomUser
from plants.models import Plant

from .forms import ScheduleForm
from .models import CareSchedule, CareTask, CareType


class OwnerOnlyMixin(RoleRequiredMixin):
    allowed_roles = (CustomUser.Role.PLANT_OWNER,)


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
        self.object = form.save()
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
        self.object = form.save()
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
               "skipped": "Skipped", "all": "All"}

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
        return qs.order_by("-due_datetime")

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["filters"] = self.FILTERS
        ctx["current"] = self.get_filter()
        return ctx


class TaskResolveView(OwnerOnlyMixin, View):
    """POST-only: mark a task done or skipped."""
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
        dest = request.POST.get("next", "")
        if dest.startswith("/") and not dest.startswith("//"):
            return redirect(dest)
        return redirect("task_list")
