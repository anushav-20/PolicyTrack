"""Celery application and tasks.

Run a worker:  celery -A app.worker worker --loglevel=info
Run the scheduler (weekly summaries, reminders):  celery -A app.worker beat --loglevel=info
"""
from celery import Celery
from celery.schedules import crontab

from app.core.config import settings
from app.services import notifications

celery_app = Celery("policytrack", broker=settings.redis_url)
celery_app.conf.update(
    task_always_eager=settings.celery_eager,
    task_eager_propagates=True,
    task_acks_late=True,
    task_default_retry_delay=60,
    timezone="UTC",
    beat_schedule={
        "weekly-summary": {"task": "app.worker.weekly_summary", "schedule": crontab(hour=8, minute=0, day_of_week="mon")},
        "due-reminders": {"task": "app.worker.send_due_reminders", "schedule": crontab(minute="*/5")},
    },
)


@celery_app.task(bind=True, max_retries=5)
def deliver_email(self, outbox_id: int):
    try:
        return notifications.deliver_email(outbox_id)
    except Exception as exc:  # SMTP outage: retry with exponential backoff
        raise self.retry(exc=exc, countdown=60 * 2 ** self.request.retries)


def _send_all(ids: list[int]) -> None:
    for outbox_id in ids:
        deliver_email.delay(outbox_id)


@celery_app.task
def bill_status_changed(bill_id: int, old_status: str, new_status: str):
    _send_all(notifications.on_status_change(bill_id, old_status, new_status))


@celery_app.task
def bill_assigned(org_id: int, bill_id: int, assignee_id: int, assigned_by_name: str):
    _send_all(notifications.on_assignment(org_id, bill_id, assignee_id, assigned_by_name))


@celery_app.task
def bill_commented(org_id: int, bill_id: int, author_id: int, author_name: str):
    notifications.on_comment(org_id, bill_id, author_id, author_name)


@celery_app.task
def send_due_reminders():
    return notifications.send_due_reminders()


@celery_app.task
def weekly_summary():
    return notifications.weekly_summary()
