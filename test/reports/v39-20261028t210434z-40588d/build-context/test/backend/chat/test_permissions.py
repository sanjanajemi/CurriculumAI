"""Owner-only chat API checks, including guest/admin and cross-user denial."""

from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.test import TestCase
from rest_framework.exceptions import NotAuthenticated, PermissionDenied
from rest_framework.test import APIRequestFactory, force_authenticate
from rest_framework.views import APIView

from accounts.permissions import IsAdministrator
from chat.models import Conversation
from chat.permissions import IsConversationOwner
from chat.selectors import conversations_for_user


class OwnershipPermissionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        """Prepare isolated OwnershipPermissionTests fixtures for repeatable regression
        checks.
        """
        User = get_user_model()
        cls.owner = User.objects.create_user('owner@example.com')
        cls.other = User.objects.create_user('other@example.com')
        cls.admin = User.objects.create_superuser('admin@example.com')
        cls.disabled = User.objects.create_user('disabled@example.com', is_active=False)
        cls.owned = Conversation.objects.create(owner=cls.owner, title_ciphertext=b'opaque')
        cls.other_chat = Conversation.objects.create(owner=cls.other, title_ciphertext=b'opaque')

    def test_only_enabled_staff_passes_admin_permission(self):
        permission = IsAdministrator()
        for user in (AnonymousUser(), self.owner, self.other, self.disabled):
            with self.subTest(user=str(user)):
                self.assertFalse(permission.has_permission(SimpleNamespace(user=user), None))
        self.assertTrue(permission.has_permission(SimpleNamespace(user=self.admin), None))
        self.admin.is_active = False
        self.assertFalse(permission.has_permission(SimpleNamespace(user=self.admin), None))

    def test_foreign_chat_is_denied_even_to_superuser(self):
        view = APIView()
        view.permission_classes = [IsConversationOwner]
        factory = APIRequestFactory()
        owned_request = factory.get('/')
        force_authenticate(owned_request, user=self.owner)
        view.check_object_permissions(view.initialize_request(owned_request), self.owned)
        for user in (AnonymousUser(), self.other, self.admin, self.disabled):
            with self.subTest(user=str(user)):
                request = factory.get('/')
                if user.is_authenticated:
                    force_authenticate(request, user=user)
                with self.assertRaises((NotAuthenticated, PermissionDenied)):
                    view.check_object_permissions(view.initialize_request(request), self.owned)

    def test_list_and_detail_query_scope_excludes_other_owners(self):
        self.assertEqual(list(conversations_for_user(self.owner)), [self.owned])
        self.assertFalse(conversations_for_user(self.owner).filter(pk=self.other_chat.pk).exists())
        self.assertFalse(conversations_for_user(self.admin).filter(pk=self.owned.pk).exists())
        self.assertFalse(conversations_for_user(AnonymousUser()).exists())
        self.assertFalse(conversations_for_user(self.disabled).exists())
