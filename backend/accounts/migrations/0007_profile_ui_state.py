from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0006_lifecycle"),
    ]

    operations = [
        migrations.AddField(
            model_name="profile",
            name="ui_state",
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
