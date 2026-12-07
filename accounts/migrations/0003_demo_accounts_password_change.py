from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0002_employeeprofile"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="is_demo_account",
            field=models.BooleanField(
                default=False,
                help_text="Marks accounts created for local development demos.",
            ),
        ),
        migrations.AddField(
            model_name="user",
            name="must_change_password",
            field=models.BooleanField(
                default=False,
                help_text="Require the user to change their password before using the workspace.",
            ),
        ),
    ]
