from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("progress", "0007_activityevent_command_favorite_milestone"),
    ]

    operations = [
        migrations.AddField(
            model_name="badgeaward",
            name="is_featured",
            field=models.BooleanField(default=False),
        ),
        migrations.AddConstraint(
            model_name="badgeaward",
            constraint=models.UniqueConstraint(
                fields=("user",), condition=models.Q(is_featured=True), name="progress_one_featured_badge"
            ),
        ),
    ]
