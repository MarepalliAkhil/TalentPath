import uuid

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("notifications", "0004_email_reply_to_and_events"),
    ]

    operations = [
        migrations.AddField(
            model_name="notification",
            name="held_until",
            field=models.DateTimeField(blank=True, db_index=True, null=True),
        ),
        migrations.AddField(
            model_name="notification",
            name="digest_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.CreateModel(
            name="EmailEvent",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("event_key", models.CharField(max_length=64, unique=True)),
                (
                    "event",
                    models.CharField(
                        choices=[
                            ("sent", "Sent"),
                            ("delivered", "Delivered"),
                            ("opened", "Opened (approximate)"),
                            ("clicked", "Clicked"),
                            ("soft_bounce", "Soft bounce"),
                            ("hard_bounce", "Hard bounce"),
                            ("blocked", "Blocked"),
                            ("spam", "Marked as spam"),
                            ("unsubscribed", "Unsubscribed"),
                            ("failed", "Failed"),
                        ],
                        max_length=20,
                    ),
                ),
                ("occurred_at", models.DateTimeField()),
                ("received_at", models.DateTimeField(auto_now_add=True)),
                (
                    "email",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="events",
                        to="notifications.emailoutbox",
                    ),
                ),
            ],
            options={"ordering": ["occurred_at"]},
        ),
        migrations.CreateModel(
            name="EmailSuppression",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("address", models.EmailField(max_length=254, unique=True)),
                (
                    "reason",
                    models.CharField(
                        choices=[
                            ("hard_bounce", "Address bounced (undeliverable)"),
                            ("spam", "Marked an email as spam"),
                            ("unsubscribed", "Unsubscribed"),
                        ],
                        max_length=20,
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
        ),
    ]
