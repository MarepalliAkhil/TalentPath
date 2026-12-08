"""AI foundation (Prompt 8). The first step enables pgvector on PostgreSQL and stops with a clear message
when the server does not have it (docs/AI_ARCHITECTURE.md, "pgvector")."""

import uuid
from decimal import Decimal

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

import ai.fields
import core.fields

PGVECTOR_HELP = (
    "PostgreSQL could not enable the pgvector extension ({error}). Local Docker: rebuild the database "
    "image, which now includes pgvector: docker compose build db && docker compose up -d db (your data "
    "stays). Neon: run CREATE EXTENSION IF NOT EXISTS vector; in the SQL Editor. Then run migrate again."
)


def enable_pgvector(apps, schema_editor):
    connection = schema_editor.connection
    if connection.vendor != "postgresql":
        return
    from django.db import DatabaseError

    with connection.cursor() as cursor:
        cursor.execute("SELECT 1 FROM pg_extension WHERE extname = 'vector'")
        if cursor.fetchone():
            return
    try:
        with connection.cursor() as cursor:
            cursor.execute("CREATE EXTENSION IF NOT EXISTS vector")
    except DatabaseError as exc:
        from django.core.exceptions import ImproperlyConfigured

        first = str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__
        raise ImproperlyConfigured(PGVECTOR_HELP.format(error=first)) from exc


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RunPython(enable_pgvector, migrations.RunPython.noop),
        migrations.CreateModel(
            name="AISettings",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("enabled", models.BooleanField(default=False)),
                ("agents", models.JSONField(blank=True, default=dict)),
                ("embeddings_enabled", models.BooleanField(default=False)),
                ("per_user_daily_requests", models.PositiveIntegerField(default=30)),
                ("global_daily_requests", models.PositiveIntegerField(default=500)),
                (
                    "monthly_budget_inr",
                    models.DecimalField(decimal_places=2, default=Decimal("500"), max_digits=10),
                ),
                ("timeout_seconds", models.PositiveSmallIntegerField(default=20)),
                ("retries", models.PositiveSmallIntegerField(default=1)),
                ("breaker_failures", models.PositiveSmallIntegerField(default=3)),
                ("breaker_cooldown_seconds", models.PositiveIntegerField(default=300)),
                ("max_tool_calls", models.PositiveSmallIntegerField(default=4)),
                ("max_output_tokens", models.PositiveIntegerField(default=700)),
                ("memory_turns", models.PositiveSmallIntegerField(default=6)),
                ("budget_shutoff_month", models.CharField(blank=True, default="", max_length=7)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "updated_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={"verbose_name_plural": "AI settings"},
        ),
        migrations.CreateModel(
            name="AICall",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("role", models.CharField(max_length=20)),
                ("lifecycle_status", models.CharField(blank=True, default="", max_length=12)),
                ("agent", models.CharField(blank=True, default="", max_length=20)),
                ("provider", models.CharField(blank=True, default="", max_length=30)),
                ("model", models.CharField(blank=True, default="", max_length=80)),
                ("tools", models.JSONField(blank=True, default=list)),
                ("outcome", models.CharField(max_length=12)),
                ("latency_ms", models.PositiveIntegerField(default=0)),
                ("input_tokens", models.PositiveIntegerField(default=0)),
                ("output_tokens", models.PositiveIntegerField(default=0)),
                ("cost_inr", models.DecimalField(decimal_places=4, default=Decimal("0"), max_digits=10)),
                ("input_hash", models.CharField(max_length=64)),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                (
                    "user",
                    models.ForeignKey(
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.CreateModel(
            name="AIToolCall",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("tool", models.CharField(max_length=60)),
                ("outcome", models.CharField(max_length=12)),
                ("latency_ms", models.PositiveIntegerField(default=0)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "call",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE, related_name="tool_calls", to="ai.aicall"
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="AIConsent",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("version", models.CharField(max_length=20)),
                ("accepted_at", models.DateTimeField(auto_now_add=True)),
                ("withdrawn_at", models.DateTimeField(blank=True, null=True)),
                (
                    "user",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="ai_consents",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={"ordering": ["-accepted_at"]},
        ),
        migrations.CreateModel(
            name="AIMemory",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("messages", core.fields.EncryptedTextField(blank=True, default="[]")),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "user",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="ai_memory",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="AIProposal",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("tool", models.CharField(max_length=60)),
                ("args", core.fields.EncryptedTextField(default="{}")),
                ("summary", models.CharField(max_length=300)),
                ("status", models.CharField(default="pending", max_length=10)),
                ("result", models.JSONField(blank=True, default=dict)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("expires_at", models.DateTimeField()),
                ("decided_at", models.DateTimeField(blank=True, null=True)),
                (
                    "user",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="ai_proposals",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.CreateModel(
            name="KnowledgeChunk",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("source_type", models.CharField(db_index=True, max_length=12)),
                ("source_id", models.CharField(max_length=64)),
                ("chunk_index", models.PositiveSmallIntegerField(default=0)),
                ("title", models.CharField(max_length=200)),
                ("text", models.TextField()),
                ("link", models.CharField(blank=True, default="", max_length=200)),
                ("access_label", models.CharField(db_index=True, max_length=10)),
                ("version", models.PositiveIntegerField(default=1)),
                ("checksum", models.CharField(max_length=64)),
                ("embedding", ai.fields.VectorField(blank=True, null=True)),
                ("embedding_model", models.CharField(blank=True, db_index=True, default="", max_length=80)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(
                        fields=("source_type", "source_id", "chunk_index"), name="uniq_knowledge_chunk"
                    )
                ],
            },
        ),
    ]
