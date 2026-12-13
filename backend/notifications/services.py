from .models import Notification


def notify(user, type_, title, body="", data=None) -> Notification:
    """Create an in-app notification. (Email delivery is added in Phase 4.)"""
    return Notification.objects.create(user=user, type=type_, title=title, body=body, data=data or {})
