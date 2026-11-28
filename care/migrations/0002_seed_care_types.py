from django.db import migrations

CARE_TYPES = [
    ("Fertilizing", "Feed the plant with fertilizer."),
    ("Repotting", "Move the plant to a fresh or larger pot."),
    ("Watering", "Water the plant."),
]


def seed(apps, schema_editor):
    CareType = apps.get_model("care", "CareType")
    for name, description in CARE_TYPES:
        CareType.objects.get_or_create(name=name, defaults={"description": description})


def unseed(apps, schema_editor):
    apps.get_model("care", "CareType").objects.filter(
        name__in=[n for n, _ in CARE_TYPES]).delete()


class Migration(migrations.Migration):
    dependencies = [("care", "0001_initial")]
    operations = [migrations.RunPython(seed, unseed)]
