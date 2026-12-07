import django.db.models
import pranam_workhub.storage
from django.db import migrations
from pranam_workhub.private_media_migrations import move_model_files


def move_avatars_to_private_storage(apps, schema_editor):
    move_model_files(apps, schema_editor, "accounts", "EmployeeProfile", "avatar")


def restore_avatars_to_media_storage(apps, schema_editor):
    move_model_files(
        apps, schema_editor, "accounts", "EmployeeProfile", "avatar", reverse=True
    )


class Migration(migrations.Migration):
    dependencies = [("accounts", "0003_demo_accounts_password_change")]

    operations = [
        migrations.AlterField(
            model_name="employeeprofile",
            name="avatar",
            field=django.db.models.ImageField(
                blank=True,
                null=True,
                storage=pranam_workhub.storage.private_media_storage,
                upload_to="avatars/",
            ),
        ),
        migrations.RunPython(
            move_avatars_to_private_storage,
            restore_avatars_to_media_storage,
        ),
    ]
