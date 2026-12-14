from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("progress", "0006_activityevent_aster_command_completed"),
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
                    ("aster_command_completed", "Aster command completed"),
                    ("command_favorite_milestone", "Command favorites milestone"),
                ],
                max_length=30,
            ),
        ),
    ]
