from core.background import run_in_background

from .models import Notification


def notify(user, type_, title, body="", data=None, email=True) -> Notification:
    """Create an in-app notification and email it after the surrounding transaction commits.

    The email is sent in the background so money-moving code never waits on SMTP/HTTP; if it
    fails or never runs, the cron job retries it (notifications.emails.due_for_email).
    """
    notification = Notification.objects.create(user=user, type=type_, title=title, body=body, data=data or {})
    if email and user.email:
        from .emails import send_notification_email

        run_in_background(send_notification_email, notification.id)
    return notification
