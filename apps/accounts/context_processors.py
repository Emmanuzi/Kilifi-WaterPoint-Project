"""Template context for role-based staff navigation."""

from .dashboard import get_dashboard_url


def role_dashboard(request):
    return {
        "dashboard_url": get_dashboard_url(getattr(request, "user", None)),
    }
