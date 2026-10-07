"""Email-only Django identity and a separate hashed-code registration challenge.

Belongs to accounts; see docs/VIVA_GUIDE.md for the end-to-end design.
"""

import uuid

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.core.validators import validate_email
from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone


class UserManager(BaseUserManager):
    """Create and find email-only Django accounts.

    Canonical email identity is enforced here; passwords go through Django hashing.
    The database uniqueness constraint remains a second defence against races.
    """
    use_in_migrations = True

    @classmethod
    def normalize_email(cls, email):
        """Trim and lowercase the complete email identity so authentication and uniqueness
        use one canonical spelling.
        """
        return super().normalize_email(email.strip()).lower() if email else ""

    def create_user(self, email, password=None, **extra_fields):
        """Validate the email, hash the password through Django and save the email-only
        account using the manager's database alias.
        """
        email = self.normalize_email(email)
        if not email:
            raise ValueError("An email address is required.")
        validate_email(email)
        user = self.model(email=email, **extra_fields)
        # Django stores a salted password hash; login verifies it without recovering
        # the original password. Chat encryption must never be used for passwords.
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        """Require all administrator flags to be true before delegating to the normal
        hashed-password account creation path.
        """
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)
        for flag in ("is_staff", "is_superuser", "is_active"):
            if extra_fields.get(flag) is not True:
                raise ValueError(f"Superuser must have {flag}=True.")
        return self.create_user(email, password, **extra_fields)

    def get_by_natural_key(self, email):
        """Look up the canonical email case-insensitively for Django's authentication
        backend.
        """
        return self.get(email__iexact=self.normalize_email(email))


class User(AbstractBaseUser, PermissionsMixin):
    """Registered email-only account, including enabled/staff permission flags.

    AbstractBaseUser supplies password hashing and session authentication metadata;
    PermissionsMixin supplies Django permission relationships. There is no username.
    last_activity_at is internal; activity labels are separate from is_active.
    """
    email = models.EmailField(unique=True)
    phone_number = models.CharField(max_length=32, blank=True)
    is_staff = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    date_joined = models.DateTimeField(default=timezone.now)
    # Internal metadata, never an administrator-facing activity timestamp.
    last_activity_at = models.DateTimeField(null=True, blank=True)

    objects = UserManager()

    # Django's identity setting keeps its historical name; it selects email and
    # does not introduce a username field or a second student login identity.
    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    class Meta:
        """Django schema/serialization options; constraints and field allowlists are part
        of the application contract.
        """
        constraints = [
            # Application normalization alone cannot prevent concurrent or bulk
            # writes from introducing case-variant duplicate account identities.
            models.UniqueConstraint(Lower("email"), name="account_email_case_unique"),
            models.CheckConstraint(
                condition=~models.Q(email=""), name="account_email_not_empty"
            ),
        ]

    def save(self, *args, **kwargs):
        """Normalize email on ordinary model saves; the SQL expression constraint also
        covers bypassed save paths.
        """
        self.email = UserManager.normalize_email(self.email)
        super().save(*args, **kwargs)

    def __str__(self):
        """Provide Django's account display label; this is not permission to expose student
        email in usage reports.
        """
        return self.email


class PendingEmailVerification(models.Model):
    """Pending hashed-code challenge; no User exists until completion succeeds.

    Expiry, failed attempts, resend time and verified time enforce one-time use.
    The completion grant is also matched to server-managed browser session state.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(unique=True)
    code_hash = models.CharField(max_length=128, blank=True)
    expires_at = models.DateTimeField()
    attempt_count = models.PositiveSmallIntegerField(default=0)
    resend_after = models.DateTimeField()
    verified_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        """Django schema/serialization options; constraints and field allowlists are part
        of the application contract.
        """
        constraints = [
            models.UniqueConstraint(Lower('email'), name='pending_email_case_unique'),
            models.CheckConstraint(
                condition=~models.Q(email=''), name='pending_email_not_empty'
            ),
        ]

    def save(self, *args, **kwargs):
        """Normalize the pending challenge's email using the same identity rule as the
        final user account.
        """
        self.email = UserManager.normalize_email(self.email)
        super().save(*args, **kwargs)

    def __str__(self):
        """Display a challenge identifier without exposing its code hash or mailbox."""
        return f'Pending verification {self.pk}'
