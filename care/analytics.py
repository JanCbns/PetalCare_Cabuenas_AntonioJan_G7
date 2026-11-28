"""Dashboard metrics and garden-summary analytics (all scoped to one user)."""
from datetime import datetime, time, timedelta

from django.db.models import Count, F
from django.utils import timezone

from plants.models import Plant
from .models import CareTask

CHART_COLORS = ["#2f6b3f", "#e0a030", "#5b8fd1", "#b565a7", "#d1605b"]


def dashboard_stats(user):
    now = timezone.now()
    end_of_today = timezone.make_aware(
        datetime.combine(timezone.localdate() + timedelta(days=1), time.min))
    pending = CareTask.objects.filter(user=user, status=CareTask.Status.PENDING)
    return {
        "total_plants": Plant.objects.filter(owner=user).count(),
        "overdue": pending.filter(due_datetime__lt=now).count(),
        "due_today": pending.filter(due_datetime__gte=now,
                                    due_datetime__lt=end_of_today).count(),
        "upcoming": list(pending.select_related("schedule__plant", "schedule__care_type")
                         .order_by("due_datetime")[:7]),
    }


def _ring_segments(items):
    """Turn [(label, value)] into SVG donut segments (circle circumference == 100)."""
    total = sum(v for _, v in items)
    segments, offset = [], 25          # start at 12 o'clock
    for i, (label, value) in enumerate(items):
        pct = value / total * 100
        segments.append({"label": label, "value": value, "pct": round(pct),
                         "dash": f"{pct:.2f} {100 - pct:.2f}", "offset": f"{offset:.2f}",
                         "color": CHART_COLORS[i % len(CHART_COLORS)]})
        offset -= pct
    return segments


def garden_summary(user):
    tasks = CareTask.objects.filter(user=user)
    done = tasks.filter(status=CareTask.Status.DONE)

    # 1. Care-type breakdown: completed tasks per care type.
    rows = (done.values("schedule__care_type__name").annotate(n=Count("id"))
            .order_by("-n", "schedule__care_type__name"))
    breakdown = _ring_segments([(r["schedule__care_type__name"], r["n"]) for r in rows]) \
        if rows else []

    # 2. On-time completion rate = on-time done / (done + skipped + overdue).
    on_time = done.filter(completed_at__lte=F("due_datetime")).count()
    overdue = tasks.filter(status=CareTask.Status.PENDING,
                           due_datetime__lt=timezone.now()).count()
    denominator = (done.count() + tasks.filter(status=CareTask.Status.SKIPPED).count()
                   + overdue)
    rate = round(on_time / denominator * 100) if denominator else 0

    # 3. Weekly activity: tasks completed on each of the last 7 days.
    today = timezone.localdate()
    days = [today - timedelta(days=i) for i in range(6, -1, -1)]
    start = timezone.make_aware(datetime.combine(days[0], time.min))
    counts = {d: 0 for d in days}
    for ts in done.filter(completed_at__gte=start).values_list("completed_at", flat=True):
        d = timezone.localtime(ts).date()
        if d in counts:
            counts[d] += 1
    peak = max(counts.values()) or 1
    weekly = [{"label": d.strftime("%a"), "date": d, "count": c,
               "height": round(c / peak * 100)} for d, c in counts.items()]

    return {"breakdown": breakdown, "total_done": done.count(), "on_time": on_time,
            "denominator": denominator, "rate": rate, "rate_rest": 100 - rate, "weekly": weekly,
            "weekly_total": sum(counts.values()),
            "has_data": bool(denominator)}
