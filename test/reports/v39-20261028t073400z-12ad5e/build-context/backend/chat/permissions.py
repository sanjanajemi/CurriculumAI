"""Student permission plus object ownership; administrator privileges do not grant chat
access.

Belongs to chat.
"""

from accounts.permissions import IsStudent


class IsConversationOwner(IsStudent):
    """Student role plus exact conversation ownership for persistent history operations."""

    def has_object_permission(self, request, view, conversation):
        """Combine student role permission with an exact owner-ID match for the requested
        conversation.
        """
        return self.has_permission(request, view) and conversation.owner_id == request.user.pk
