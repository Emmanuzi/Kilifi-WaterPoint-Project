"""Shared role-based dashboard destination helpers."""

from django.urls import reverse

ADMINISTRATOR_DASHBOARD_URL_NAME = "admin-report-queue"
TECHNICIAN_DASHBOARD_URL_NAME = "technician-jobs"


def get_dashboard_url_name(user):
    """Return the dashboard URL name for an authenticated staff user."""
    if not getattr(user, "is_authenticated", False):
        return None
    if getattr(user, "is_administrator", False):
        return ADMINISTRATOR_DASHBOARD_URL_NAME
    if getattr(user, "is_technician", False):
        return TECHNICIAN_DASHBOARD_URL_NAME
    return None


def get_dashboard_url(user):
    """Return the dashboard URL for an authenticated staff user, if any."""
    url_name = get_dashboard_url_name(user)
    if url_name is None:
        return None
    return reverse(url_name)
