"""D-172: a readable, unique application reference (APP-YYYY-NNNNN) for emails and the candidate.

Added in three steps so existing rows are filled before the column becomes required and unique.
"""

import secrets

from django.db import migrations, models
from django.utils import timezone


def backfill(apps, schema_editor):
    Application = apps.get_model("applications", "Application")
    used = set(
        Application.objects.exclude(reference__isnull=True)
        .exclude(reference="")
        .values_list("reference", flat=True)
    )
    for app in Application.objects.filter(models.Q(reference__isnull=True) | models.Q(reference="")).only(
        "id", "created_at"
    ):
        year = timezone.localtime(app.created_at).year if app.created_at else timezone.localtime().year
        while True:
            ref = f"APP-{year:04d}-{secrets.randbelow(90000) + 10000:05d}"
            if ref not in used:
                break
        used.add(ref)
        Application.objects.filter(pk=app.pk).update(reference=ref)


class Migration(migrations.Migration):
    dependencies = [("applications", "0007_apply_with_hira")]

    operations = [
        migrations.AddField(
            model_name="application",
            name="reference",
            field=models.CharField(max_length=16, null=True, editable=False),
        ),
        migrations.RunPython(backfill, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="application",
            name="reference",
            field=models.CharField(max_length=16, unique=True, editable=False),
        ),
    ]
