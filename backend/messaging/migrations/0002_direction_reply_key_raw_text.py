import core.fields
from django.db import migrations, models


def set_direction(apps, schema_editor):
    Message = apps.get_model("messaging", "Message")
    for message in Message.objects.select_related("thread").only("id", "author_id", "thread__person_id"):
        if message.author_id == message.thread.person_id:
            Message.objects.filter(pk=message.pk).update(direction="incoming")


class Migration(migrations.Migration):
    dependencies = [
        ("messaging", "0001_initial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="thread",
            name="kind",
            field=models.CharField(
                choices=[
                    ("candidate", "Candidate and hiring team"),
                    ("employee", "Employee"),
                    ("direct", "Direct message"),
                ],
                max_length=10,
            ),
        ),
        migrations.AddField(
            model_name="participant",
            name="reply_key",
            field=models.CharField(blank=True, max_length=24, null=True, unique=True),
        ),
        migrations.AddField(
            model_name="message",
            name="direction",
            field=models.CharField(
                choices=[("outgoing", "Outgoing"), ("incoming", "Incoming")], default="outgoing", max_length=10
            ),
        ),
        migrations.AddField(
            model_name="message",
            name="raw_text",
            field=core.fields.EncryptedTextField(blank=True, default=""),
        ),
        migrations.RunPython(set_direction, migrations.RunPython.noop),
    ]
