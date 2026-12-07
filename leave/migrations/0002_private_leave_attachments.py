import django.db.models
import leave.models
import pranam_workhub.storage
from django.core.validators import FileExtensionValidator
from django.db import migrations
from pranam_workhub.private_media_migrations import move_model_files


def move_leave_attachments_to_private_storage(apps, schema_editor):
    move_model_files(apps, schema_editor, "leave", "LeaveRequest", "attachment")


def restore_leave_attachments_to_media_storage(apps, schema_editor):
    move_model_files(
        apps, schema_editor, "leave", "LeaveRequest", "attachment", reverse=True
    )


class Migration(migrations.Migration):
    dependencies = [("leave", "0001_initial")]

    operations = [
        migrations.AlterField(
            model_name="leaverequest",
            name="attachment",
            field=django.db.models.FileField(
                blank=True,
                storage=pranam_workhub.storage.private_media_storage,
                upload_to="leave_attachments/%Y/%m/",
                validators=[
                    FileExtensionValidator(
                        allowed_extensions=[
                            "pdf",
                            "png",
                            "jpg",
                            "jpeg",
                            "doc",
                            "docx",
                        ]
                    ),
                    leave.models.validate_attachment_size,
                ],
            ),
        ),
        migrations.RunPython(
            move_leave_attachments_to_private_storage,
            restore_leave_attachments_to_media_storage,
        ),
    ]
