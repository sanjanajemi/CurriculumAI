"""Regression tests for the accounts backend boundary.

Fixtures and provider/network mocks exercise success, failure and security
invariants without real OpenAI credit. Test names identify the individual
scenarios; isolated PostgreSQL/storage is required for database tests.
"""

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase


class UserModelTests(TestCase):
    """Regression scenarios for User Model Tests.

    Use isolated fixture data and mocked external dependencies. Assertions
    cover the behaviour named by each test, including rejected failure paths.
    """
    def test_email_identity_and_password_hash(self):
        """Verify email identity and password hash."""
        User = get_user_model()
        user = User.objects.create_user(" Student@EXAMPLE.COM ", "model-test-password")
        self.assertEqual(user.email, "student@example.com")
        self.assertEqual(User.USERNAME_FIELD, "email")
        self.assertNotIn("username", [field.name for field in User._meta.fields])
        self.assertNotEqual(user.password, "model-test-password")
        self.assertTrue(user.check_password("model-test-password"))
        self.assertIsNone(user.last_activity_at)
        self.assertFalse(user.is_staff)

    def test_database_rejects_case_variant_email_even_on_bulk_insert(self):
        """Verify database rejects case variant email even on bulk insert."""
        User = get_user_model()
        User.objects.create_user("student@example.com")
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.bulk_create([User(email="STUDENT@example.com")])

    def test_manager_rejects_missing_and_invalid_email(self):
        """Verify manager rejects missing and invalid email."""
        User = get_user_model()
        with self.assertRaises(ValueError):
            User.objects.create_user("")
        with self.assertRaises(ValidationError):
            User.objects.create_user("invalid")

    def test_superuser_flags(self):
        """Verify superuser flags."""
        User = get_user_model()
        user = User.objects.create_superuser("admin@example.com", "model-test-password")
        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_superuser)
        with self.assertRaises(ValueError):
            User.objects.create_superuser("other@example.com", is_staff=False)
