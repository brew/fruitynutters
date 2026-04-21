"""Session-based notification middleware + context processor.

Notifications are stored on `request.session` keyed by a well-known name.
Views add them via `request.notifications.create(msg, type)`; templates
consume them via the `{{ notifications }}` context variable, which is
evaluated lazily (nothing is read from the session unless a template
actually renders it).
"""

DEFAULT_TYPE = "information"


class NotificationMiddleware:
    """New-style middleware (Django 1.10+): attaches `.notifications` to
    each request so views can post session-scoped flash messages."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.__class__.notifications = Notifications(request.session)
        return self.get_response(request)


class Notifications:
    SESSION_VARIABLE = "_notifications"

    def __init__(self, session):
        self.session = session

    def get(self):
        return self.session.get(self.SESSION_VARIABLE, [])

    def get_and_clear(self):
        return self.session.pop(self.SESSION_VARIABLE, [])

    def create(self, message, type=DEFAULT_TYPE):
        notifications = self.session.get(self.SESSION_VARIABLE)
        if notifications is None:
            notifications = []
            self.session[self.SESSION_VARIABLE] = notifications
        notifications.append({"content": message, "type": type})
        self.session.modified = True


def notifications(request):
    """Template context processor exposing the lazy notifications proxy."""
    if hasattr(request, "session") or hasattr(request, "user"):
        return {"notifications": LazyNotifications(request)}
    return {}


class LazyNotifications:
    """Lazy proxy — session entries are only fetched/cleared when a
    template actually iterates or truth-tests the context variable."""

    def __init__(self, request):
        self.request = request

    def __iter__(self):
        return iter(self.notifications)

    def __len__(self):
        return len(self.notifications)

    def __bool__(self):
        return bool(self.notifications)

    def __str__(self):
        return str(self.notifications)

    def __getitem__(self, *args, **kwargs):
        return self.notifications.__getitem__(*args, **kwargs)

    def _get_notifications(self):
        if hasattr(self, "_notifications"):
            return self._notifications
        self._notifications = []
        if hasattr(self.request, "session"):
            self._notifications += self.request.notifications.get_and_clear()
        return self._notifications

    notifications = property(_get_notifications)
