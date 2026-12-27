from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("quizzes", "0005_quiz_question_types")]

    operations = [
        migrations.AddField(
            model_name="quizrequest",
            name="notebooklm_notebook_id",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AddField(
            model_name="quizrequest",
            name="notebooklm_profile",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
    ]
