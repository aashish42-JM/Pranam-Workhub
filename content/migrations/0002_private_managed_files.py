import django.db.models
import pranam_workhub.storage
from django.db import migrations
from pranam_workhub.private_media_migrations import move_model_files


def move_managed_files_to_private_storage(apps, schema_editor):
    move_model_files(apps, schema_editor, "content", "ManagedFile", "file")


def restore_managed_files_to_media_storage(apps, schema_editor):
    move_model_files(
        apps, schema_editor, "content", "ManagedFile", "file", reverse=True
    )


class Migration(migrations.Migration):
    dependencies = [("content", "0001_initial")]

    operations = [
        migrations.AlterField(
            model_name="managedfile",
            name="file",
            field=django.db.models.FileField(
                storage=pranam_workhub.storage.private_media_storage,
                upload_to="file_management/%Y/%m/",
            ),
        ),
        migrations.RunPython(
            move_managed_files_to_private_storage,
            restore_managed_files_to_media_storage,
        ),
    ]
