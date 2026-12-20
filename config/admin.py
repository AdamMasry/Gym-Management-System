from django.contrib.admin import AdminSite
from django.core.exceptions import PermissionDenied

from accounts.models import User


class NabdAdminSite(AdminSite):
    """A receptionist gets a 403 here, even if someone ticks "staff status" for them."""

    def has_permission(self, request):
        if request.user.is_authenticated and request.user.role == User.Role.RECEPTIONIST:
            raise PermissionDenied
        return super().has_permission(request)
