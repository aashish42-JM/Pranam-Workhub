# Notifications

The app stores in-app notifications and queued email in the database. Run the
`process_notifications` management command on a recurring OS schedule; it
creates idempotent deadline/overdue reminders and delivers queued email.

The command is safe to rerun. A unique event key prevents duplicate reminder
rows, and sent emails are marked in the same database record. Failed email
remains queued, is retried after 15 minutes, and makes the command exit with an
error so the scheduler can report the failure.

## Schedule

Run every five minutes. Do not start a second copy while the previous run is
still active.

Windows Task Scheduler:

- Program: `C:\path\to\project\.venv\Scripts\python.exe`
- Arguments: `manage.py process_notifications`
- Start in: the project directory
- Configure a repeating five-minute trigger and set overlapping runs to “Do not
  start a new instance.”

Linux cron:

```cron
*/5 * * * * cd /path/to/project && /path/to/project/.venv/bin/python manage.py process_notifications
```

The command creates deadline reminders for tasks due today or tomorrow and
one overdue alert per active admin and task. Completed and approved tasks are
excluded. SMTP is configured with `EMAIL_BACKEND`,
`EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`,
`EMAIL_USE_TLS`, and `EMAIL_USE_SSL`. For SMTP, set
`EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend`; it defaults to
Django's console backend in debug mode. Set `APP_BASE_URL` to the externally
reachable WorkHub base URL for links in email.
