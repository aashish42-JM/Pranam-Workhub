import hashlib

from django.core.files.storage import default_storage, storages


def _same_storage(source_storage, destination_storage):
    source_location = getattr(source_storage, "location", None)
    destination_location = getattr(destination_storage, "location", None)
    return (
        source_storage.__class__ is destination_storage.__class__
        and getattr(source_storage, "bucket_name", None)
        == getattr(destination_storage, "bucket_name", None)
        and source_location == destination_location
    )


def _same_contents(source_storage, destination_storage, name):
    digest = hashlib.sha256()
    with source_storage.open(name, "rb") as source_file:
        for chunk in iter(lambda: source_file.read(1024 * 1024), b""):
            digest.update(chunk)
    source_digest = digest.digest()

    digest = hashlib.sha256()
    with destination_storage.open(name, "rb") as destination_file:
        for chunk in iter(lambda: destination_file.read(1024 * 1024), b""):
            digest.update(chunk)
    return source_digest == digest.digest()


def move_model_files(apps, schema_editor, app_label, model_name, field_name, reverse=False):
    model = apps.get_model(app_label, model_name)
    source_storage = storages["private_media"] if reverse else default_storage
    destination_storage = default_storage if reverse else storages["private_media"]
    if _same_storage(source_storage, destination_storage):
        return

    database_alias = schema_editor.connection.alias if schema_editor else "default"
    queryset = model.objects.using(database_alias).only("pk", field_name)
    for instance in queryset.iterator():
        file_name = getattr(instance, field_name).name
        if not file_name:
            continue

        source_exists = source_storage.exists(file_name)
        destination_exists = destination_storage.exists(file_name)
        if source_exists and destination_exists:
            if not _same_contents(source_storage, destination_storage, file_name):
                with source_storage.open(file_name, "rb") as source_file:
                    destination_name = destination_storage.save(file_name, source_file)
            else:
                destination_name = file_name
        elif source_exists:
            with source_storage.open(file_name, "rb") as source_file:
                destination_name = destination_storage.save(file_name, source_file)
        elif destination_exists:
            destination_name = file_name
        else:
            raise FileNotFoundError(
                f"{app_label}.{model_name} #{instance.pk} file {file_name!r} "
                "is missing from both source and destination storage."
            )

        model.objects.using(database_alias).filter(
            pk=instance.pk
        ).update(**{field_name: destination_name})
