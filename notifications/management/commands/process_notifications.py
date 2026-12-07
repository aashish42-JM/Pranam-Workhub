import smtplib
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import F, Q
from django.urls import reverse
from django.utils import timezone

from notifications.models import Notification
from notifications.services import create_notification, notify_admins
from tasks.models import Task


RETRY_INTERVAL = timedelta(minutes=15)
EMAIL_BATCH_SIZE = 100


class EmailDeliveryError(Exception):
    pass


def queue_task_reminders():
    today = timezone.localdate()
    reminder_end = today + timedelta(days=1)
    tasks = (
        Task.objects.filter(
            deadline__gte=today,
            deadline__lte=reminder_end,
        )
        .exclude(status__in=[Task.Status.APPROVED, Task.Status.COMPLETED])
        .prefetch_related("assignment_records__employee")
    )
    assignments_seen = 0
    for task in tasks:
        for assignment in task.assignment_records.all():
            if not assignment.employee.is_active:
                continue
            assignments_seen += 1
            create_notification(
                recipient=assignment.employee,
                category=Notification.Category.DEADLINE_REMINDER,
                title="Task deadline approaching",
                message=f"'{task.title}' is due on {task.deadline:%b %d, %Y}.",
                target_url=reverse("tasks:task_detail", kwargs={"pk": task.pk}),
                dedupe_key=(
                    f"deadline:{task.pk}:{assignment.employee_id}:"
                    f"{task.deadline.isoformat()}"
                ),
            )
    return assignments_seen


def queue_overdue_task_notifications():
    today = timezone.localdate()
    admins_seen = 0
    overdue_tasks = (
        Task.objects.filter(deadline__lt=today)
        .exclude(status__in=[Task.Status.APPROVED, Task.Status.COMPLETED])
        .only("pk", "title", "deadline")
    )
    for task in overdue_tasks:
        notifications = notify_admins(
            category=Notification.Category.TASK_OVERDUE,
            title="Task is overdue",
            message=f"'{task.title}' passed its deadline on {task.deadline:%b %d, %Y}.",
            target_url=reverse("tasks:task_detail", kwargs={"pk": task.pk}),
            dedupe_key=f"overdue:task:{task.pk}",
        )
        admins_seen += len(notifications)
    return admins_seen


def deliver_queued_emails(limit=EMAIL_BATCH_SIZE):
    now = timezone.now()
    retry_before = now - RETRY_INTERVAL
    notification_ids = list(
        Notification.objects.filter(email_status=Notification.EmailStatus.QUEUED)
        .filter(
            Q(email_last_attempt_at__isnull=True)
            | Q(email_last_attempt_at__lte=retry_before)
        )
        .order_by("created_at", "pk")
        .values_list("pk", flat=True)[:limit]
    )
    sent_count = 0
    skipped_count = 0
    failures = []

    for notification_id in notification_ids:
        with transaction.atomic():
            claimed = (
                Notification.objects.filter(
                    pk=notification_id,
                    email_status=Notification.EmailStatus.QUEUED,
                )
                .filter(
                    Q(email_last_attempt_at__isnull=True)
                    | Q(email_last_attempt_at__lte=retry_before)
                )
                .update(
                    email_attempts=F("email_attempts") + 1,
                    email_last_attempt_at=now,
                )
            )
        if not claimed:
            continue

        notification = Notification.objects.select_related("recipient").get(
            pk=notification_id
        )
        if not notification.recipient.email:
            Notification.objects.filter(pk=notification.pk).update(
                email_status=Notification.EmailStatus.SKIPPED,
                email_error="Recipient has no email address.",
            )
            skipped_count += 1
            continue

        try:
            delivered = send_mail(
                subject=f"Pranam WorkHub: {notification.title}",
                message=(
                    f"{notification.message}\n\n"
                    f"Open in Pranam WorkHub: "
                    f"{settings.APP_BASE_URL}{notification.target_url}"
                ),
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[notification.recipient.email],
                fail_silently=False,
            )
            if delivered != 1:
                raise EmailDeliveryError("Email backend did not confirm delivery.")
        except (EmailDeliveryError, OSError, smtplib.SMTPException) as exc:
            Notification.objects.filter(pk=notification.pk).update(
                email_error=str(exc)[:2000]
            )
            failures.append(f"Notification {notification.pk}: {exc}")
        else:
            Notification.objects.filter(pk=notification.pk).update(
                email_status=Notification.EmailStatus.SENT,
                email_sent_at=now,
                email_error="",
            )
            sent_count += 1
    return sent_count, skipped_count, failures


class Command(BaseCommand):
    help = "Queue deadline/overdue alerts and deliver pending notification emails."

    def add_arguments(self, parser):
        parser.add_argument(
            "--limit",
            type=int,
            default=EMAIL_BATCH_SIZE,
            help="Maximum number of queued emails to process in this run.",
        )

    def handle(self, *args, **options):
        limit = options["limit"]
        if limit < 1:
            raise CommandError("--limit must be at least 1.")

        reminder_count = queue_task_reminders()
        overdue_count = queue_overdue_task_notifications()
        sent_count, skipped_count, failures = deliver_queued_emails(limit=limit)
        self.stdout.write(
            self.style.SUCCESS(
                "Notification run complete: "
                f"{reminder_count} due assignment(s), "
                f"{overdue_count} overdue admin alert(s), "
                f"{sent_count} email(s) sent, "
                f"{skipped_count} email(s) skipped."
            )
        )
        if failures:
            for failure in failures:
                self.stderr.write(self.style.ERROR(failure))
            raise CommandError(
                f"{len(failures)} email(s) failed; queued messages will retry after 15 minutes."
            )
