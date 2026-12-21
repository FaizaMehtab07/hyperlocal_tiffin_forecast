from functools import wraps

from django.contrib.auth.decorators import login_required
from django.shortcuts import render


def role_required(allowed_role):
    """Allow access only to authenticated users with the specified role."""

    def decorator(view_func):
        @login_required
        @wraps(view_func)
        def _wrapped_view(request, *args, **kwargs):
            if request.user.role != allowed_role:
                return render(request, "403.html", status=403)
            return view_func(request, *args, **kwargs)

        return _wrapped_view

    return decorator
