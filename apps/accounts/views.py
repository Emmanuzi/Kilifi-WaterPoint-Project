from django.contrib.auth.views import LoginView

from .dashboard import get_dashboard_url


class StaffLoginView(LoginView):
    """Login view that sends staff to their role dashboard by default."""

    template_name = "accounts/login.html"
    redirect_authenticated_user = True

    def get_default_redirect_url(self):
        return get_dashboard_url(self.request.user) or super().get_default_redirect_url()
