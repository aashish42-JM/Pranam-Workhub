import django.db.models
import pranam_workhub.storage
from django.db import migrations
from pranam_workhub.private_media_migrations import move_model_files


def move_client_uploads_to_private_storage(apps, schema_editor):
    move_model_files(apps, schema_editor, "clients", "Client", "logo")
    move_model_files(apps, schema_editor, "clients", "ClientBrandAsset", "file")


def restore_client_uploads_to_media_storage(apps, schema_editor):
    move_model_files(
        apps, schema_editor, "clients", "Client", "logo", reverse=True
    )
    move_model_files(
        apps, schema_editor, "clients", "ClientBrandAsset", "file", reverse=True
    )


class Migration(migrations.Migration):
    dependencies = [("clients", "0001_initial")]

    operations = [
        migrations.AlterField(
            model_name="client",
            name="logo",
            field=django.db.models.ImageField(
                blank=True,
                null=True,
                storage=pranam_workhub.storage.private_media_storage,
                upload_to="clients/logos/",
            ),
        ),
        migrations.AlterField(
            model_name="clientbrandasset",
            name="file",
            field=django.db.models.FileField(
                storage=pranam_workhub.storage.private_media_storage,
                upload_to="clients/brand_assets/%Y/%m/",
            ),
        ),
        migrations.RunPython(
            move_client_uploads_to_private_storage,
            restore_client_uploads_to_media_storage,
        ),
    ]
