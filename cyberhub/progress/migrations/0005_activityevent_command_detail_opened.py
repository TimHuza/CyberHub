from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("progress", "0004_badgeaward_notification_state"),
    ]

    operations = [
        migrations.AlterField(
            model_name="activityevent",
            name="kind",
            field=models.CharField(
                choices=[
                    ("note_created", "Note created"),
                    ("quiz_imported", "Quiz imported"),
                    ("quiz_completed", "Quiz completed"),
                    ("tab_viewed", "Command tab viewed"),
                    ("command_detail_opened", "Command detail opened"),
                ],
                max_length=30,
            ),
        ),
    ]
