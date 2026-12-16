import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def fill_url_keys(apps, schema_editor):
    from extension.leads import url_key

    SourcingLead = apps.get_model("extension", "SourcingLead")
    for lead in SourcingLead.objects.all():
        SourcingLead.objects.filter(pk=lead.pk).update(url_key=url_key(lead.url))


class Migration(migrations.Migration):
    dependencies = [
        ("extension", "0001_initial"),
        ("jobs", "0006_reporting_people"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="devicetoken",
            name="browser",
            field=models.CharField(blank=True, default="", max_length=60),
        ),
        migrations.AddField(
            model_name="devicetoken",
            name="renewed_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.RenameField(model_name="sourcinglead", old_name="recruiter", new_name="created_by"),
        migrations.AddField(
            model_name="sourcinglead",
            name="job",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="sourcing_leads",
                to="jobs.job",
            ),
        ),
        migrations.AddField(
            model_name="sourcinglead",
            name="url_key",
            field=models.CharField(db_index=True, default="", max_length=500),
        ),
        migrations.AddField(
            model_name="sourcinglead",
            name="status",
            field=models.CharField(
                choices=[("new", "New"), ("contacted", "Contacted"), ("applied", "Applied"), ("not_a_fit", "Not a fit")],
                default="new",
                max_length=12,
            ),
        ),
        migrations.AddField(
            model_name="sourcinglead",
            name="invited_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="sourcinglead",
            name="updated_at",
            field=models.DateTimeField(auto_now=True),
        ),
        migrations.RunPython(fill_url_keys, migrations.RunPython.noop),
    ]
