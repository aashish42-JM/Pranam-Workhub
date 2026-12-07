import csv
import json
import os
import re
import shutil
import stat
import subprocess
import tarfile
import tempfile
from datetime import timezone as datetime_timezone
from pathlib import Path

from django.conf import settings
from django.core.files.storage import FileSystemStorage, storages
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.utils import timezone
from botocore.exceptions import ClientError
from storages.backends.s3 import S3Storage


class Command(BaseCommand):
    help = "Back up the PostgreSQL database and private media storage."

    def add_arguments(self, parser):
        parser.add_argument(
            "--destination",
            default=os.getenv("WORKHUB_BACKUP_ROOT", ""),
            help="Restricted local backup directory (or WORKHUB_BACKUP_ROOT).",
        )

    def handle(self, *args, **options):
        if connection.vendor != "postgresql":
            raise CommandError("WorkHub backups require a PostgreSQL database.")

        destination = options["destination"]
        if not destination:
            raise CommandError(
                "Set WORKHUB_BACKUP_ROOT or pass --destination to a restricted backup directory."
            )

        backup_root = Path(destination).expanduser().resolve()
        self._validate_backup_root(backup_root)
        backup_root.mkdir(parents=True, exist_ok=True)
        windows_identity = self._windows_user_identity() if os.name == "nt" else None
        self._restrict_permissions(backup_root, True, windows_identity)

        timestamp = timezone.now().astimezone(datetime_timezone.utc).strftime(
            "%Y%m%dT%H%M%SZ"
        )
        backup_name = f"pranam-workhub-{timestamp}"
        staging = backup_root / f".{backup_name}.incomplete"
        completed = backup_root / backup_name
        if staging.exists() or completed.exists():
            raise CommandError(f"Backup path already exists for timestamp {timestamp}.")
        staging.mkdir(mode=stat.S_IRWXU)
        self._restrict_permissions(staging, True, windows_identity)

        database_dump = staging / "database.dump"
        self._dump_database(database_dump, windows_identity)
        media_storage = storages["private_media"]
        public_media_archive = staging / "public-media.tar.gz"
        self._archive_directory(
            Path(settings.MEDIA_ROOT),
            public_media_archive,
            "media",
        )
        self._restrict_permissions(public_media_archive, False, windows_identity)
        manifest = {
            "created_at": timezone.now().astimezone(datetime_timezone.utc).isoformat(),
            "database_dump": "database.dump",
            "public_media_archive": public_media_archive.name,
            "media_backend": (
                "s3" if isinstance(media_storage, S3Storage) else "filesystem"
            ),
        }

        if isinstance(media_storage, FileSystemStorage):
            media_archive = staging / "private-media.tar.gz"
            self._archive_directory(
                Path(media_storage.location),
                media_archive,
                "private_media",
            )
            manifest["media_archive"] = media_archive.name
            self._restrict_permissions(media_archive, False, windows_identity)
        elif isinstance(media_storage, S3Storage):
            self._validate_s3_backup_bucket(media_storage)
            manifest["media_object_count"] = self._copy_s3_media(
                media_storage, backup_name
            )
            manifest["s3_backup_bucket"] = os.getenv(
                "WORKHUB_BACKUP_S3_BUCKET", ""
            ).strip()
            manifest["s3_backup_prefix"] = (
                f"{self._s3_backup_prefix()}/"
                f"{backup_name}"
            )
            self._upload_s3_database_dump(database_dump, backup_name)
            self._upload_s3_public_media_archive(public_media_archive, backup_name)
        else:
            raise CommandError(
                f"Unsupported private media backend: {media_storage.__class__.__name__}."
            )

        manifest_path = staging / "COMPLETED.json"
        manifest_path.write_text(
            json.dumps(manifest, indent=2) + "\n",
            encoding="utf-8",
        )
        self._restrict_permissions(database_dump, False, windows_identity)
        self._restrict_permissions(manifest_path, False, windows_identity)

        if isinstance(media_storage, S3Storage):
            self._upload_s3_manifest(manifest_path, backup_name)

        staging.rename(completed)
        self.stdout.write(self.style.SUCCESS(f"Backup completed: {completed}"))

    def _validate_backup_root(self, backup_root):
        protected_roots = (
            Path(settings.MEDIA_ROOT).resolve(),
            Path(settings.PRIVATE_MEDIA_ROOT).resolve(),
        )
        for protected_root in protected_roots:
            if (
                backup_root == protected_root
                or protected_root in backup_root.parents
                or backup_root in protected_root.parents
            ):
                raise CommandError(
                    "The backup directory must be separate from and outside "
                    "both MEDIA_ROOT and PRIVATE_MEDIA_ROOT."
                )

    def _dump_database(self, destination, windows_identity):
        database = settings.DATABASES["default"]
        command = [
            os.getenv("PG_DUMP_BIN", "pg_dump"),
            "--format=custom",
            "--no-owner",
            "--no-acl",
            "--no-password",
            "--host",
            database.get("HOST") or "localhost",
            "--port",
            str(database.get("PORT") or "5432"),
            "--username",
            database.get("USER") or "",
            "--dbname",
            database["NAME"],
            "--file",
            str(destination),
        ]
        child_environment = os.environ.copy()
        options = database.get("OPTIONS", {})
        for option, variable in (
            ("sslmode", "PGSSLMODE"),
            ("sslrootcert", "PGSSLROOTCERT"),
            ("sslcert", "PGSSLCERT"),
            ("sslkey", "PGSSLKEY"),
        ):
            if options.get(option):
                child_environment[variable] = str(options[option])

        passfile = child_environment.get("PGPASSFILE")
        temporary_passfile = None
        if passfile:
            if not Path(passfile).is_file():
                raise CommandError("PGPASSFILE does not point to a readable file.")
            self._restrict_permissions(Path(passfile), False, windows_identity)
        else:
            temporary_passfile = self._create_passfile(
                database,
                destination.parent,
                windows_identity,
            )
            child_environment["PGPASSFILE"] = str(temporary_passfile)

        try:
            subprocess.run(
                command,
                check=True,
                capture_output=True,
                text=True,
                env=child_environment,
            )
        except subprocess.CalledProcessError as exc:
            detail = (exc.stderr or exc.stdout or "").strip()
            raise CommandError(
                f"pg_dump failed with exit code {exc.returncode}: {detail}"
            ) from exc
        except FileNotFoundError as exc:
            raise CommandError(
                f"pg_dump executable was not found: {command[0]!r}."
            ) from exc
        finally:
            if temporary_passfile is not None:
                temporary_passfile.unlink(missing_ok=True)

        if not destination.is_file() or destination.stat().st_size == 0:
            raise CommandError("pg_dump completed without creating a valid database dump.")
        self._restrict_permissions(destination, False, windows_identity)

    @staticmethod
    def _escape_pgpass(value):
        return str(value).replace("\\", "\\\\").replace(":", "\\:")

    def _create_passfile(self, database, directory, windows_identity):
        values = (
            database.get("HOST") or "*",
            database.get("PORT") or "*",
            database.get("NAME") or "*",
            database.get("USER") or "*",
            database.get("PASSWORD") or "",
        )
        fd, filename = tempfile.mkstemp(prefix=".pgpass-", dir=directory)
        path = Path(filename)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as passfile:
                passfile.write(":".join(self._escape_pgpass(value) for value in values))
                passfile.write("\n")
            self._restrict_permissions(path, False, windows_identity)
        except (OSError, CommandError):
            path.unlink(missing_ok=True)
            raise
        return path

    @staticmethod
    def _windows_user_identity():
        try:
            result = subprocess.run(
                ["whoami", "/user", "/fo", "csv", "/nh"],
                check=True,
                capture_output=True,
                text=True,
            )
        except (OSError, subprocess.CalledProcessError) as exc:
            raise CommandError("Could not determine the current Windows user SID.") from exc
        rows = list(csv.reader(result.stdout.splitlines()))
        account = rows[0][0].strip() if rows and rows[0] else ""
        sid = rows[0][-1].strip() if rows and rows[0] else ""
        if not re.fullmatch(r"S-1-\d+(?:-\d+)+", sid):
            raise CommandError("Windows returned an invalid user SID.")
        if not account:
            raise CommandError("Windows did not return the current account name.")
        return account, sid

    @staticmethod
    def _restrict_permissions(path, is_directory, windows_identity):
        if os.name == "nt":
            icacls = shutil.which("icacls")
            if not icacls or not windows_identity:
                raise CommandError("icacls and the current Windows SID are required.")
            account, sid = windows_identity
            grant = f"*{sid}:" + (
                "(OI)(CI)F" if is_directory else "F"
            )
            try:
                for command in (
                    [icacls, str(path), "/reset"],
                    [icacls, str(path), "/inheritance:r"],
                    [icacls, str(path), "/grant:r", grant],
                ):
                    subprocess.run(
                        command,
                        check=True,
                        capture_output=True,
                        text=True,
                    )
                result = subprocess.run(
                    [icacls, str(path)],
                    check=True,
                    capture_output=True,
                    text=True,
                )
            except (OSError, subprocess.CalledProcessError) as exc:
                raise CommandError(
                    f"Could not restrict Windows ACLs for {path}."
                ) from exc

            entries = [
                line.strip()
                for line in result.stdout.splitlines()
                if re.search(r":\(", line)
            ]
            if (
                len(entries) != 1
                or (
                    f"*{sid}:".casefold() not in entries[0].casefold()
                    and f"{account}:".casefold() not in entries[0].casefold()
                )
                or "(I)" in entries[0]
            ):
                raise CommandError(
                    f"Windows ACL verification failed for {path}; backup stopped."
                )
            return

        mode = stat.S_IRWXU if is_directory else stat.S_IRUSR | stat.S_IWUSR
        try:
            os.chmod(path, mode)
            actual_mode = stat.S_IMODE(path.stat().st_mode)
        except OSError as exc:
            raise CommandError(
                f"Could not restrict permissions for {path}: {exc}"
            ) from exc
        if actual_mode & (stat.S_IRWXG | stat.S_IRWXO):
            raise CommandError(f"Permissions are not private for {path}; backup stopped.")

    @staticmethod
    def _archive_directory(root, destination, archive_name):
        def exclude_links(tar_info):
            if tar_info.issym() or tar_info.islnk():
                return None
            return tar_info

        with tarfile.open(destination, mode="w:gz") as archive:
            if root.is_dir():
                archive.add(root, arcname=archive_name, filter=exclude_links)

    def _copy_s3_media(self, media_storage, backup_name):
        source_bucket = media_storage.bucket_name
        source_prefix = (media_storage.location or "").strip("/")
        backup_bucket = os.getenv("WORKHUB_BACKUP_S3_BUCKET", "").strip()
        if not source_prefix:
            raise CommandError(
                "S3 private media must use a non-empty location prefix before backups can run."
            )
        if not backup_bucket:
            raise CommandError("Set WORKHUB_BACKUP_S3_BUCKET for S3 media backups.")
        if source_bucket == backup_bucket:
            raise CommandError(
                "WORKHUB_BACKUP_S3_BUCKET must be separate from the live media bucket."
            )

        client = media_storage.connection.meta.client
        backup_prefix = self._s3_backup_prefix()
        destination_prefix = f"{backup_prefix}/{backup_name}/media"
        copied = 0
        paginator = client.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=source_bucket, Prefix=f"{source_prefix}/"):
            for item in page.get("Contents", []):
                source_key = item["Key"]
                relative_key = source_key[len(source_prefix) :].lstrip("/")
                if not relative_key:
                    continue
                client.copy_object(
                    Bucket=backup_bucket,
                    Key=f"{destination_prefix}/{relative_key}",
                    CopySource={"Bucket": source_bucket, "Key": source_key},
                    **self._s3_encryption_args(),
                )
                copied += 1
        return copied

    def _validate_s3_backup_bucket(self, media_storage):
        backup_bucket = os.getenv("WORKHUB_BACKUP_S3_BUCKET", "").strip()
        if not backup_bucket:
            raise CommandError("Set WORKHUB_BACKUP_S3_BUCKET for S3 media backups.")
        if backup_bucket == media_storage.bucket_name:
            raise CommandError(
                "WORKHUB_BACKUP_S3_BUCKET must be separate from the live media bucket."
            )

        client = media_storage.connection.meta.client
        try:
            public_access = client.get_public_access_block(Bucket=backup_bucket)[
                "PublicAccessBlockConfiguration"
            ]
        except ClientError as exc:
            if (
                exc.response.get("Error", {}).get("Code")
                == "NoSuchPublicAccessBlockConfiguration"
            ):
                raise CommandError(
                    "The S3 backup bucket must block all public access."
                ) from exc
            raise
        required_flags = (
            "BlockPublicAcls",
            "IgnorePublicAcls",
            "BlockPublicPolicy",
            "RestrictPublicBuckets",
        )
        if not all(public_access.get(flag) is True for flag in required_flags):
            raise CommandError(
                "All four S3 backup-bucket public-access-block settings must be enabled."
            )

        try:
            policy_public = client.get_bucket_policy_status(Bucket=backup_bucket)[
                "PolicyStatus"
            ]["IsPublic"]
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "NoSuchBucketPolicy":
                policy_public = False
            else:
                raise
        if policy_public:
            raise CommandError("The S3 backup-bucket policy is public.")

        acl = client.get_bucket_acl(Bucket=backup_bucket)
        public_groups = {
            "http://acs.amazonaws.com/groups/global/AllUsers",
            "http://acs.amazonaws.com/groups/global/AuthenticatedUsers",
        }
        if any(
            grant.get("Grantee", {}).get("URI") in public_groups
            for grant in acl.get("Grants", [])
        ):
            raise CommandError("The S3 backup bucket has a public ACL grant.")

        try:
            encryption = client.get_bucket_encryption(Bucket=backup_bucket)[
                "ServerSideEncryptionConfiguration"
            ]
        except ClientError as exc:
            if (
                exc.response.get("Error", {}).get("Code")
                == "ServerSideEncryptionConfigurationNotFoundError"
            ):
                raise CommandError(
                    "The S3 backup bucket must enforce server-side encryption."
                ) from exc
            raise
        algorithms = {
            rule.get("ApplyServerSideEncryptionByDefault", {}).get(
                "SSEAlgorithm"
            )
            for rule in encryption.get("Rules", [])
        }
        if not algorithms.intersection({"AES256", "aws:kms", "aws:kms:dsse"}):
            raise CommandError(
                "The S3 backup bucket must have server-side encryption configured."
            )

    @staticmethod
    def _s3_backup_prefix():
        return (
            os.getenv("WORKHUB_BACKUP_S3_PREFIX", "pranam-workhub").strip("/")
            or "pranam-workhub"
        )

    def _upload_s3_database_dump(self, database_dump, backup_name):
        media_storage = storages["private_media"]
        backup_bucket = os.getenv("WORKHUB_BACKUP_S3_BUCKET", "").strip()
        backup_prefix = self._s3_backup_prefix()
        key = f"{backup_prefix}/{backup_name}/database.dump"
        media_storage.connection.meta.client.upload_file(
            str(database_dump),
            backup_bucket,
            key,
            ExtraArgs=self._s3_encryption_args(),
        )

    def _upload_s3_public_media_archive(self, archive_path, backup_name):
        media_storage = storages["private_media"]
        backup_bucket = os.getenv("WORKHUB_BACKUP_S3_BUCKET", "").strip()
        backup_prefix = self._s3_backup_prefix()
        key = f"{backup_prefix}/{backup_name}/public-media.tar.gz"
        media_storage.connection.meta.client.upload_file(
            str(archive_path),
            backup_bucket,
            key,
            ExtraArgs=self._s3_encryption_args(),
        )

    def _upload_s3_manifest(self, manifest_path, backup_name):
        media_storage = storages["private_media"]
        backup_bucket = os.getenv("WORKHUB_BACKUP_S3_BUCKET", "").strip()
        backup_prefix = self._s3_backup_prefix()
        key = f"{backup_prefix}/{backup_name}/COMPLETED.json"
        media_storage.connection.meta.client.upload_file(
            str(manifest_path),
            backup_bucket,
            key,
            ExtraArgs={
                **self._s3_encryption_args(),
                "ContentType": "application/json",
            },
        )

    @staticmethod
    def _s3_encryption_args():
        kms_key_id = os.getenv("WORKHUB_BACKUP_S3_KMS_KEY_ID", "").strip()
        if kms_key_id:
            return {
                "ServerSideEncryption": "aws:kms",
                "SSEKMSKeyId": kms_key_id,
            }
        return {"ServerSideEncryption": "AES256"}
