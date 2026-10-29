"""Student/guest QA access; administrators cannot use student conversation privileges."""
from rest_framework.permissions import BasePermission

from accounts.permissions import IsStudent


class IsGuestOrStudent(BasePermission):
    """Reuse the existing enabled-student boundary while allowing anonymous questions."""
    def has_permission(self, request, view):
        """Check server-authenticated roles, never a role supplied in the request body."""
        return not request.user.is_authenticated or IsStudent().has_permission(request, view)
