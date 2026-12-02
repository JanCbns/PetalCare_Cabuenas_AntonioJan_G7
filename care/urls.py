from django.urls import path

from . import views
from .models import CareTask

urlpatterns = [
    path("tasks/", views.TaskListView.as_view(), name="task_list"),
    path("tasks/<int:pk>/done/",
         views.TaskResolveView.as_view(status=CareTask.Status.DONE), name="task_done"),
    path("tasks/<int:pk>/skip/",
         views.TaskResolveView.as_view(status=CareTask.Status.SKIPPED), name="task_skip"),
    path("tasks/<int:pk>/undo/", views.TaskReopenView.as_view(), name="task_undo"),
    path("plants/<int:plant_pk>/schedules/add/",
         views.ScheduleCreateView.as_view(), name="schedule_add"),
    path("schedules/<int:pk>/edit/", views.ScheduleUpdateView.as_view(), name="schedule_edit"),
    path("schedules/<int:pk>/delete/", views.ScheduleDeleteView.as_view(), name="schedule_delete"),
]
