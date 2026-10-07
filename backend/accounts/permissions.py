"""Role boundaries: enabled staff administer sources; enabled non-staff/non-superusers own
student chats.

Belongs to accounts; see docs/VIVA_GUIDE.md for the end-to-end design.
"""

from rest_framework.permissions import BasePermission


class IsAdministrator(BasePermission):
    """Active staff permission for administrator APIs; it does not grant student chat
    access.
    """

    def has_permission(self, request, view):
        """Allow only authenticated, enabled staff accounts; superuser status alone does
        not satisfy this check.
        """
        user = request.user
        return bool(user.is_authenticated and user.is_active and user.is_staff)


class IsStudent(BasePermission):
    """Enabled registered-student permission excluding staff and superuser accounts."""
    def has_permission(self, request, view):
        """Allow authenticated, enabled non-staff/non-superusers; administrators do not
        inherit student chat access.
        """
        user = request.user
        return bool(user.is_authenticated and user.is_active
                    and not user.is_staff and not user.is_superuser)
