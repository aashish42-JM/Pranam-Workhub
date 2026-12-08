# Pranam WorkHub production readiness

## Current release status

**No production deployment has taken place.** No production domain, host,
PostgreSQL service, object-storage account, secret manager, SMTP provider, or
operating-system scheduler has been configured or verified from this workspace.
Do not treat this guide as evidence of a live launch.

The application no longer exposes `/media/` from Django, including in
development. Employee avatars, client logos and brand assets, managed content
files, leave attachments, and task attachments use private storage and
authorized application routes. Do not configure a web server, CDN, or bucket
policy to serve either the private-media root or the legacy `MEDIA_ROOT`
publicly.

## Readiness verification checkpoint (2026-12-07)

- `python manage.py check` passed in the configured local environment.
- `python manage.py makemigrations --check --dry-run` reported no changes.
- `python manage.py showmigrations --plan` against the local SQLite database
  showed these five media migrations pending: `accounts.0004`,
  `clients.0002`, `content.0002`, `leave.0002`, and `tasks.0002`. This is a
  local database result, not evidence about a production database.
- `python manage.py test` passed all 68 tests in 451.797 seconds, including
  the private-media and backup/ACL coverage. The backup tests use a mocked
  `pg_dump`; this does not verify a real PostgreSQL or S3 integration.
- Local browser smoke test: `/` redirected to the sign-in page; `/login/`
  returned 200 and the CSS, JavaScript, and logo assets loaded successfully.
  This used the local development server and is not a production-host test.
- The process environment had no production PostgreSQL, CA, S3, or SMTP
  settings configured. No production endpoint, certificate, bucket, or
  recipient was available to test. No production backup, restore, email, MFA,
  scheduler, or deployment verification is claimed. Loading production
  settings also stopped at the expected guard because `DJANGO_SECRET_KEY`
  was unset; no production secret was supplied.

## Completed and tested

- Production settings require explicit hosts and HTTPS origins, PostgreSQL,
  SMTP, HTTPS `APP_BASE_URL`, secure cookies, and a positive HSTS duration.
  PostgreSQL connections require `verify-full` and a valid provider CA bundle.
- Static files use manifest storage in production. The application writes
  request and authentication audit logs to stdout/stderr.
- Task attachments, avatars, client logos, client brand assets, managed files,
  and leave attachments have private storage aliases. Direct `FieldFile.url`
  generation is rejected; downloads/images go through authenticated,
  permission-checked views with private/no-store and `nosniff` headers.
- The blanket Django `/media/` route has been removed. Focused tests cover
  authorized and unauthorized access, direct-media URL rejection, and the
  owner/admin or assigned-client boundaries for these uploads.
- The `tasks.0002` migration and the new account/client/content/leave media
  migrations copy files to private storage, update database paths, and retain
  the legacy source copies. They can resume after a partial copy and reverse
  by copying files back. A focused migration-helper test verifies copying and
  rerun behavior.
- `backup_workhub` creates a PostgreSQL custom-format dump and archives legacy
  `MEDIA_ROOT` files plus filesystem-backed private media. For S3-backed
  private media, it copies the private objects to a separate backup bucket and
  uploads the database dump and legacy-media archive. It writes a completion
  manifest last. Local backup ACL/mode restrictions are applied and verified;
  S3 backups fail closed unless the target bucket's public-access block,
  policy status, ACL, and encryption are safe. Tests cover filesystem backups
  with a mocked `pg_dump` and rejection of an unsafe S3 public-access setting.
  The Windows ACL helper was also verified with real `icacls` on a temporary
  directory and file. No real database or S3 service was available for
  integration testing.
- The previous task-upload validation, authorized downloads, task workflow
  audit history, and notification scheduling command remain in place.

## Implemented but requiring configuration

### Application, domain, and HTTPS

- Select a production host and set `DJANGO_SETTINGS_MODULE=
  pranam_workhub.settings_production`.
- Provide `DJANGO_SECRET_KEY` from a secret manager; do not store real secrets
  in `.env`, source control, or this guide.
- Set exact comma-separated `DJANGO_ALLOWED_HOSTS`, HTTPS-only
  `CSRF_TRUSTED_ORIGINS`, and an HTTPS `APP_BASE_URL` whose hostname is in
  `DJANGO_ALLOWED_HOSTS`.
- Configure DNS, TLS certificates, and a reverse proxy that redirects HTTP to
  HTTPS, overwrites `X-Forwarded-Proto`, and prevents public access to the
  application server port. The app trusts this header. Keep HSTS subdomains
  and preload disabled until every affected hostname is HTTPS-ready.
- Provide a non-root application service, process manager, health monitoring,
  resource limits, graceful restarts, and a production error-log destination.
  Django logs to stdout; retention, access control, and alerting belong to the
  host/platform configuration.

### PostgreSQL, static files, and private media

- Set `DB_ENGINE=postgresql`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`,
  and `DB_PORT`. Restrict database ingress to the application network and use
  a least-privilege application role. Production requires
  `DB_SSLMODE=verify-full` and `DB_SSLROOTCERT` pointing to a valid PEM CA
  bundle from the database provider; startup fails if either requirement is
  not met. The certificate and hostname are verified by libpq.
- Set `PRIVATE_MEDIA_STORAGE_BACKEND=filesystem` and mount
  `PRIVATE_MEDIA_ROOT` on durable storage outside both `MEDIA_ROOT` and the
  web root, or set it to `s3` and configure
  `AWS_STORAGE_BUCKET_NAME`, `AWS_S3_REGION_NAME`, and optional
  `AWS_S3_ENDPOINT_URL`. The S3 bucket must block public access; grant the
  application only the required object operations. The application never
  generates public or signed file URLs.
- Preserve `PRIVATE_TASK_STORAGE_BACKEND` only when migrating an older
  deployment; `PRIVATE_MEDIA_STORAGE_BACKEND` is the current setting and
  controls all private uploads.
- Run `collectstatic --noinput` during release and serve only `STATIC_ROOT`.
  Do not point a web server or CDN at `MEDIA_ROOT` or `PRIVATE_MEDIA_ROOT`.
- Production object-store encryption, versioning, replication, bucket policy,
  IAM, and lifecycle rules must be set in the selected provider. Django does
  not provision or verify them.

### SMTP and notification scheduling

- Set `EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend`,
  `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, a
  verified `DEFAULT_FROM_EMAIL`, and exactly one of `EMAIL_USE_TLS=True` or
  `EMAIL_USE_SSL=True`. Confirm password-reset and notification delivery with
  the real provider.
- Register `python manage.py process_notifications` with one OS scheduler
  every five minutes. Capture output and alert on non-zero exit. See
  [notifications/README.md](./notifications/README.md); the command is
  implemented but no scheduler has been registered here.

### Automated backups, retention, and recovery

`python manage.py backup_workhub` requires PostgreSQL, `pg_dump` on the
application host, and a restricted local staging directory outside both media
roots. Set `WORKHUB_BACKUP_ROOT` or pass `--destination`. The command supplies
database credentials through a temporary `PGPASSFILE` (not command-line
arguments) unless the host already supplies `PGPASSFILE`; supplied passfiles
are also restricted and verified before `pg_dump` runs.

- For filesystem private storage, each completed backup contains
  `database.dump`, `private-media.tar.gz`, `public-media.tar.gz`, and
  `COMPLETED.json`.
- For S3 private storage, the command requires `WORKHUB_BACKUP_S3_BUCKET` to
  name a **different** bucket from the live media bucket. It copies private
  objects under `WORKHUB_BACKUP_S3_PREFIX`, uploads the database dump and
  legacy `MEDIA_ROOT` archive, and writes `COMPLETED.json` last. Before
  uploading, the command requires all four bucket-level public-access blocks,
  a non-public bucket policy and ACL, and default server-side encryption. Set
  `WORKHUB_BACKUP_S3_KMS_KEY_ID` for SSE-KMS; otherwise uploads request AES-256
  server-side encryption. The deployment role still needs narrowly scoped
  permissions; the command cannot prove that IAM grants are least-privilege.
  The current object-copy implementation expects the backup bucket to use the
  same region/endpoint as the configured S3 client; use provider replication
  for cross-region copies.
- Keep the local staging volume encrypted and access-restricted. The command
  does not encrypt filesystem archives itself. On Windows it applies and
  verifies an owner-only NTFS ACL with `icacls`; on POSIX it applies and
  verifies owner-only modes. If restrictions cannot be verified, the backup
  stops. Review and restrict any older files already present in the backup
  directory separately. Configure separate-bucket versioning/replication,
  lifecycle retention, monitoring, and failure alerts. The command does not
  schedule jobs or prune old local backups.
- Schedule daily (or more frequently according to the recovery-point
  objective) as the application service account. For Windows Task Scheduler,
  use the virtualenv's `python.exe`, set `manage.py backup_workhub
  --destination <restricted-backup-path>` as the arguments, set the project
  root as “Start in”, and configure failure alerts. On Linux, use cron or a
  systemd timer with the production environment supplied by the service
  manager. Keep backup and notification schedules independent.
- Quiesce file uploads and database writes during a coordinated backup or
  migration. The PostgreSQL dump and a live media copy are not a distributed
  atomic snapshot. S3 versioning/replication helps recover object history but
  does not replace a tested restore.

#### Safe media migration procedure

The pending `tasks.0002_alter_taskattachment_file` migration is
non-atomic because database rows and file storage cannot share a transaction.
It now copies rather than deleting the old files. The other private-media
migrations follow the same copy/update pattern. Before applying any of them:

The five reviewed migrations and their direct migration dependencies are:

| Migration | Direct dependency | Change |
| --- | --- | --- |
| `accounts.0004_private_employee_avatars` | `accounts.0003_demo_accounts_password_change` | Changes `EmployeeProfile.avatar` to private-media storage, then copies each existing avatar and updates its database path. |
| `clients.0002_private_client_uploads` | `clients.0001_initial` | Changes `Client.logo` and `ClientBrandAsset.file` to private-media storage, then copies both kinds of existing upload and updates their paths. |
| `content.0002_private_managed_files` | `content.0001_initial` | Changes `ManagedFile.file` to private-media storage, then copies existing managed files and updates their paths. |
| `leave.0002_private_leave_attachments` | `leave.0001_initial` | Changes `LeaveRequest.attachment` to private-media storage while retaining its validators, then copies existing attachments and updates their paths. |
| `tasks.0002_alter_taskattachment_file` | `tasks.0001_initial` | Changes `TaskAttachment.file` to the private task storage while retaining its validator, then copies existing attachments and updates their paths. This migration explicitly sets `atomic = False`. |

These are separate app migration branches with no direct dependencies on one
another; Django applies their prerequisites and orders the global plan. Storage
copies are external side effects and cannot be rolled back by a database
transaction. The shared migration helper checks source/destination contents,
can reuse an identical destination copy on retry, and fails if both copies
are missing. Its reverse operation copies back to the legacy storage. The
migrations do not delete the original files. Review the target environment's
`migrate --plan` output immediately before applying: do not infer production
state from this workspace's SQLite plan.

Use this gated production sequence; **do not migrate unless both the backup
and an isolated restore have been verified**:

1. Confirm application/database/media configuration against the intended
   production release. Resolve the real production database hostname and
   validate the provider's actual CA bundle and chain from the application
   host. Connect using `DB_SSLMODE=verify-full` and the configured root
   certificate, then verify the PostgreSQL session negotiated TLS (for
   example, query `pg_stat_ssl` for `pg_backend_pid()`). A PEM parse or Django
   configuration check alone does not verify connectivity, hostname
   matching, expiry, trust chain, or negotiated TLS.
2. Verify a backup destination outside both media roots, sufficient space,
   access restrictions, `pg_dump`, and a separate encrypted/public-access-
   blocked S3 backup bucket when using S3. Restrict its IAM role and configure
   versioning/replication and retention independently.
3. Enter maintenance mode, stop the notification/backup schedulers, and stop
   all application workers and upload/write traffic. This is necessary because
   the database dump and a media copy do not form an atomic snapshot.
4. Run `python manage.py backup_workhub --destination <restricted-path>`.
   Require a completed manifest. Validate the dump with
   `pg_restore --list`; validate archive readability and contents for
   filesystem media. For S3, confirm the manifest, database dump, legacy
   archive, and every copied private object in the separate backup bucket.
   Compare object counts and representative object hashes/reads against the
   source. Stop if anything is missing or the command/verification fails.
5. Restore that exact snapshot into an isolated staging PostgreSQL database
   and staging media bucket/filesystem. Verify database object counts and
   representative legacy and private files by hash/read. On this isolated
   restored copy, apply the exact reviewed pending migration plan, then start
   the staging application and test login, private-media permissions, and
   downloads. Record migration/restore duration and confirm recovery
   objectives. Do not use production as the first restore target.
6. Only after the restore passes, review `python manage.py migrate --plan`
   using the actual production settings. Save the reviewed plan as release
   evidence, then apply `python manage.py migrate --noinput` in the approved
   change window. Apply through the release's normal controlled process, not
   from a developer workstation.
7. Keep traffic paused while running database checks and verifying admin and
   employee access for every migrated upload type. Verify unrelated accounts
   receive 403/404 and direct `/media/...` requests remain unavailable.
   Retain the original media and verified backup throughout the rollback
   window. Reconcile all source and destination paths before any separately
   approved cleanup. Never fake migration history or delete old copies to
   work around an error.

If a migration stops partway through, keep the application offline, preserve
both storage roots, inspect the reported missing path/permissions, and repair
the cause before retrying `migrate`. The migration is resumable; do not delete
files or mark the migration applied manually. To roll back a release, restore
the matching database and media snapshot or use the migration's reverse copy
only after confirming the old storage is intact. Remove the known legacy
upload prefixes (`avatars/`, `clients/logos/`, `clients/brand_assets/`,
`file_management/`, `leave_attachments/`, and `task_attachments/`) from
`MEDIA_ROOT` only after verifying their private copies and completing the
approved rollback window.

#### Restore procedure

Perform restore drills in an isolated environment first. Never overwrite
production as a first test. Restore a matching database and media backup:

1. Confirm a `COMPLETED.json` marker and inspect the dump:
   `pg_restore --list database.dump`.
2. Create an empty PostgreSQL restore database and restore with
   `pg_restore --no-owner --no-acl --dbname=<restore-db> database.dump`.
3. For filesystem media, extract the private archive into the parent of the
   configured `PRIVATE_MEDIA_ROOT` and the legacy archive into the parent of
   `MEDIA_ROOT`, preserving the `private_media/` and `media/` archive roots:
   `tar -xzf private-media.tar.gz -C <private-root-parent>` and
   `tar -xzf public-media.tar.gz -C <media-root-parent>`.
4. For S3 media backups, download `database.dump` and
   `public-media.tar.gz` from the completed backup prefix. Copy
   `<backup-prefix>/<timestamp>/media/` into a **staging** bucket's
   `private/` prefix (for example with `aws s3 sync`); configure the restored
   application to use that bucket. Verify object counts and sample object
   reads before starting the app.
5. Point a staging instance at the restored database and storage, apply any
   required migrations, run Django checks, and verify authenticated downloads,
   role boundaries, login, and static assets. Keep `/media/` unavailable.
6. Record restore duration and data loss against the recovery objectives. A
   production cutover requires an approved change window and a verified
   rollback plan.

The application does not implement a one-command restore or provision
PostgreSQL point-in-time recovery. Use the database/storage provider's
documented recovery features where required and include them in restore drills.

### Logging, permissions, and audit history

- Configure the platform to collect stdout/stderr, retain Django request
  errors, alert on 5xx responses and scheduled-command failures, and restrict
  log access. Never log passwords, reset tokens, or file contents.
- Authentication success/failure/logout events are logged without passwords.
  Task workflow history, leave approval history, and attendance corrections
  are stored in the application. Review and retain them according to policy.
- Admin delete actions use a confirmation page and a required
  “I agree” checkbox with CSRF protection. Deleting an employee moves the
  account to the admin-only Trash, blocks sign-in, and removes it from active
  employee lists. Linked task, attendance, leave, notification, and workflow
  records remain intact. The last active administrator and the signed-in
  administrator cannot be moved to Trash. Managed files and client brand
  assets remain stored while in Trash. Admins can restore items; permanent
  purge requires a separate checkbox confirmation and is blocked for employees
  with linked history. Trash has no automatic expiry. Successful moves and
  purges are recorded in the `accounts.audit` log.
- The local `create_demo_accounts` seeding command has been removed. The
  legacy `is_demo_account` field and production login guard remain so any
  existing accounts marked as demos cannot silently authenticate in
  production. Review and replace those accounts with owner-approved
  credentials before deployment; never rely on demo credentials.
- Application-level MFA is not implemented. Require MFA at the organization's
  identity provider or an authenticated access gateway before launch, at
  minimum for administrators and all accounts that can access employee or
  client data. Verify that MFA is enforced for every login path, privileged
  sessions, and recovery; define secure enrollment, lost-factor recovery,
  offboarding/revocation, break-glass controls, and audit/alerting. The
  deployment owner must test these controls against the selected identity
  provider and retain evidence; no provider or MFA enforcement is configured
  or verified by this repository.

### HSTS enablement gate

The production settings default to a one-year HSTS max-age while leaving
`SECURE_HSTS_INCLUDE_SUBDOMAINS` and `SECURE_HSTS_PRELOAD` disabled. Start with
the default host-only policy only after the production HTTPS redirect,
certificate renewal, trusted-proxy header handling, and all app routes have
been verified in a browser and with response headers. A one-year policy can
make rollback to HTTP difficult even without subdomains.

Enable `includeSubDomains` only after **every current and planned subdomain**
is permanently HTTPS-capable, has a valid/renewing certificate, and will not
need HTTP-only services. Enable `preload` only after the same review, with
`includeSubDomains`, at least one year of max-age, and the preload directive;
then deliberately submit the domain to the browser preload list. Preload
removal is not immediate and can leave clients enforcing HTTPS after an
application change. Verify all hostnames and owner approval before changing
these settings. The flags are configuration options, not verified evidence
that a production HSTS header is being served.

## Not yet implemented

- Live host, production domain/DNS, HTTPS certificate, production PostgreSQL,
  object storage, SMTP, secret-manager values, and OS-level notification and
  backup schedules have not been provisioned or verified.
- The provider CA certificate's identity, expiry, trust chain, hostname match,
  live PostgreSQL connectivity and negotiated SSL mode have not been verified.
- No real S3 bucket policy, IAM scope, encryption, object copy, backup, or
  restore has been tested. The implemented backup command's S3 safety checks
  are not a substitute for provider-side configuration or a restore drill.
- No SMTP credentials/provider or monitored test mailbox are configured; real
  email delivery, bounce handling, and password-reset delivery remain
  unverified.
- No production migration has been applied. In particular,
  `tasks.0002_alter_taskattachment_file` and the new media migrations must
  wait for a verified, restorable database **and** media backup.
- The backup command's PostgreSQL subprocess and S3 transfer paths have not
  been integration-tested against real services. No backup restore drill,
  retention policy, provider PITR, object-lock policy, or disaster-recovery
  target has been configured.
- Automated backup retention/pruning, backup integrity alerting, and a
  one-command restore tool are not implemented. Configure retention and
  alerts in the selected host/storage provider and test them.
- Infrastructure-level network policy, WAF/rate limits, database role grants,
  bucket public-access blocks/encryption/versioning/replication, TLS renewal,
  centralized log retention, and MFA are deployment responsibilities and
  remain unverified.
- No organization identity provider/access gateway was available to verify
  MFA policy, recovery, privileged access, or audit evidence.
- No launch-domain smoke test or production verification has occurred.

## Final launch checklist

- [ ] Choose infrastructure and confirm a tested database/media restore plan.
- [ ] Configure production secrets, PostgreSQL, private media, static serving,
  SMTP, DNS, TLS, logging, and least-privilege access.
- [ ] Schedule and verify database/media backups and notification processing;
  configure retention and failure alerts.
- [ ] Verify a complete backup and restore before migration.
- [ ] Apply reviewed migrations, collect static files, and run production
  checks/tests.
- [ ] Test admin and employee workflows, private media permissions, email,
  notifications, mobile layout, and error monitoring on the production
  hostname.
- [ ] Confirm rollback readiness and obtain launch approval.
- [ ] Only mark deployment complete after the production domain has actually
  been deployed and verified.

## Current readiness decision (2026-12-07)

**Not safe to deploy to production yet.** The local test suite, Django checks,
migration-drift check, migration review, and local browser smoke test passed,
but they do not prove production readiness. Required blockers remain:
production PostgreSQL connectivity and CA/SSL verification; a configured
private-media destination; a real database/media backup and isolated restore
drill before applying the five migrations; SMTP delivery; OS schedules,
retention, and failure alerts; verified external MFA; and production TLS,
domain, and HSTS response verification. Keep the migration gate closed until
the backup and restore are verified on the actual deployment configuration.
