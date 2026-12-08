"""Prompt 8: one person record with a lifecycle status, exits, and HR grants to the hiring record.

The backfill only adds a value to the new column (no row is changed otherwise or removed):
- anyone with an employee record, and every staff role, is an active employee;
- a candidate gets the furthest stage among their open applications (an accepted offer is "hired",
  a submitted joining document "onboarding"); with no open application, "applied".
"""

import uuid

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

import core.fields

RANK = {
    "applied": ("applied", 1),
    "shortlisted": ("screened", 2),
    "assignment": ("screened", 2),
    "technical": ("interview", 3),
    "selected": ("interview", 3),
    "hr_round": ("interview", 3),
    "offer": ("offer", 4),
    "onboarding": ("hired", 5),
    "hired": ("active", 7),
}


def backfill(apps, schema_editor):
    User = apps.get_model("accounts", "User")
    Application = apps.get_model("applications", "Application")
    Employee = apps.get_model("hr", "Employee")
    Document = apps.get_model("hr", "OnboardingDocument")
    with_employee = set(Employee.objects.values_list("user_id", flat=True))
    started = set(
        Document.objects.exclude(status="pending").values_list("application__candidate_id", flat=True)
    )
    best: dict = {}
    for candidate_id, status in Application.objects.values_list("candidate_id", "status"):
        if status in RANK:
            name, rank = RANK[status]
            if rank > best.get(candidate_id, ("applied", 0))[1]:
                best[candidate_id] = (name, rank)
    for user in User.objects.all().only("id", "role", "lifecycle_status"):
        if user.id in with_employee or user.role != "candidate":
            status = "active"
        else:
            status = best.get(user.id, ("applied", 0))[0]
            if status == "hired" and user.id in started:
                status = "onboarding"
        if status != user.lifecycle_status:
            User.objects.filter(pk=user.pk).update(lifecycle_status=status)


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0005_passwordtoken"),
        ("applications", "0006_pipeline_stages"),
        ("hr", "0006_loginsession"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="lifecycle_status",
            field=models.CharField(
                choices=[
                    ("applied", "Applied"),
                    ("screened", "Screened"),
                    ("interview", "Interview"),
                    ("offer", "Offer"),
                    ("hired", "Hired"),
                    ("onboarding", "Onboarding"),
                    ("active", "Active employee"),
                    ("exited", "Exited"),
                ],
                db_index=True,
                default="applied",
                max_length=12,
            ),
        ),
        migrations.AddField(
            model_name="user",
            name="lifecycle_changed_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.CreateModel(
            name="PersonExit",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("exit_date", models.DateField()),
                ("reason", core.fields.EncryptedTextField(blank=True, default="")),
                ("previous_status", models.CharField(blank=True, default="", max_length=12)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "recorded_by",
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
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="exit_record",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="HiringRecordGrant",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("reason", models.CharField(max_length=300)),
                ("expires_at", models.DateTimeField()),
                ("revoked_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "granted_by",
                    models.ForeignKey(
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "grantee",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "person",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="hiring_record_grants",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "indexes": [models.Index(fields=["person", "grantee"], name="hiring_grant_person_grantee")],
            },
        ),
        migrations.RunPython(backfill, migrations.RunPython.noop),
    ]
