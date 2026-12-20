"""Server-side role access helpers for staff views."""

from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied


def _is_administrator(user):
    return bool(getattr(user, "is_administrator", False))


def _is_technician(user):
    return bool(getattr(user, "is_technician", False))


def _redirect_to_login(request):
    return redirect_to_login(request.get_full_path())


def _role_required(role_check):
    def decorator(view_func):
        @wraps(view_func)
        def wrapped_view(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return _redirect_to_login(request)
            if not role_check(request.user):
                raise PermissionDenied
            return view_func(request, *args, **kwargs)

        return wrapped_view

    return decorator


def administrator_required(view_func):
    """Allow only authenticated administrators and superusers."""
    return _role_required(_is_administrator)(view_func)


def technician_required(view_func):
    """Allow only authenticated technicians."""
    return _role_required(_is_technician)(view_func)


class _RoleRequiredMixin:
    """Base class-based view mixin enforcing authentication and a role check."""

    role_check = staticmethod(lambda user: False)

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return _redirect_to_login(request)
        if not self.role_check(request.user):
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)


class AdministratorRequiredMixin(_RoleRequiredMixin):
    """Class-based view mixin for administrators and superusers."""

    role_check = staticmethod(_is_administrator)


class TechnicianRequiredMixin(_RoleRequiredMixin):
    """Class-based view mixin for technicians."""

    role_check = staticmethod(_is_technician)
