from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("progress", "0003_badgeaward"),
    ]

    operations = [
        # Existing awards have already been available in the gallery.
        migrations.AddField(
            model_name="badgeaward",
            name="notification_state",
            field=models.CharField(
                choices=[("pending", "Pending popup"), ("unread", "Unread"), ("seen", "Seen")],
                default="seen",
                max_length=7,
            ),
        ),
        migrations.AlterField(
            model_name="badgeaward",
            name="notification_state",
            field=models.CharField(
                choices=[("pending", "Pending popup"), ("unread", "Unread"), ("seen", "Seen")],
                default="pending",
                max_length=7,
            ),
        ),
    ]
