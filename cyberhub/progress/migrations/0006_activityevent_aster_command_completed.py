from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("progress", "0005_activityevent_command_detail_opened"),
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
                ],
                max_length=30,
            ),
        ),
        migrations.AlterField(
            model_name="activityevent",
            name="source",
            field=models.CharField(
                choices=[
                    ("ntt", "Note Taker"),
                    ("qef", "Quiz Exam Forge"),
                    ("clv", "Command Library Vault"),
                    ("aim", "Aster"),
                ],
                max_length=10,
            ),
        ),
    ]
