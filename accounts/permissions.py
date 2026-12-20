from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied

from .models import User


def role_required(*roles):
    """Only lets users with one of the given roles open the view.

    Users who are not logged in are sent to the login page.
    Logged-in users with another role get a 403 page.
    For the two common cases use staff_required or admin_required below.

    Usage:
        from accounts.models import User
        from accounts.permissions import role_required

        @role_required(User.Role.ADMIN, User.Role.TRAINER)
        def my_view(request):
            ...
    """

    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if request.user.role not in roles:
                raise PermissionDenied
            return view_func(request, *args, **kwargs)

        return wrapper

    return decorator


# Staff work at the front desk: check-in, recording payments, the memberships list.
STAFF_ROLES = (User.Role.ADMIN, User.Role.RECEPTIONIST)

staff_required = role_required(*STAFF_ROLES)
admin_required = role_required(User.Role.ADMIN)
