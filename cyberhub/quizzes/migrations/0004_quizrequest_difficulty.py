from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("quizzes", "0003_quizrequest_deleted_at"),
    ]

    operations = [
        migrations.AddField(
            model_name="quizrequest",
            name="difficulty",
            field=models.CharField(choices=[("easy", "Easy"), ("medium", "Medium"), ("hard", "Hard")], default="medium", max_length=6),
        ),
    ]
