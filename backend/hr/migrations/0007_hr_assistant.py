"""Prompt 10: structured handbook (chapter, audience), document checker fields, HR requests."""

import core.fields
import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


def sync_handbook(apps, schema_editor):
    from hr.handbook import sync

    sync(apps.get_model("hr", "HandbookSection"))


class Migration(migrations.Migration):

    dependencies = [
        ("hr", "0006_loginsession"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="handbooksection",
            name="audience",
            field=models.CharField(db_index=True, default="employee", max_length=10),
        ),
        migrations.AddField(
            model_name="handbooksection",
            name="chapter",
            field=models.CharField(blank=True, default="", max_length=80),
        ),
        migrations.AddField(
            model_name="onboardingdocument",
            name="expires_on",
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="onboardingdocument",
            name="name_on_document",
            field=core.fields.EncryptedTextField(blank=True, default=""),
        ),
        migrations.CreateModel(
            name="HRTicket",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                ("subject", models.CharField(max_length=160)),
                ("question", core.fields.EncryptedTextField()),
                (
                    "status",
                    models.CharField(
                        choices=[("open", "Open"), ("answered", "Answered")],
                        default="open",
                        max_length=10,
                    ),
                ),
                ("answer", core.fields.EncryptedTextField(blank=True, default="")),
                ("answered_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "answered_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "user",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="hr_tickets",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "ordering": ["-created_at"],
            },
        ),
        migrations.RunPython(sync_handbook, migrations.RunPython.noop),
    ]
