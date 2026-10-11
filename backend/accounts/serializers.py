"""Explicit input/output contracts; password fields are write-only and activity timestamps
are excluded.

Belongs to accounts.
"""

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers


class LoginSerializer(serializers.Serializer):
    """Explicit API field contract for Login.

    Declared fields limit accepted or returned data; service logic enforces the business
    operation.
    """
    email = serializers.EmailField(max_length=254)
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate_email(self, value):
        """Canonicalize the validated email before authentication."""
        return get_user_model().objects.normalize_email(value)


class CurrentUserSerializer(serializers.ModelSerializer):
    """Explicit API field contract for Current User.

    Declared fields limit accepted or returned data; service logic enforces the business
    operation.
    """
    role = serializers.SerializerMethodField()

    class Meta:
        """Django schema/serialization options; constraints and field allowlists are part
        of the application contract.
        """
        model = get_user_model()
        fields = ('id', 'email', 'role')
        read_only_fields = fields

    def get_role(self, user) -> str:
        """Derive the client role label from the account's staff flag, not client-submitted
        data.
        """
        return 'admin' if user.is_staff else 'student'


class RegistrationEmailSerializer(serializers.Serializer):
    """Explicit API field contract for Registration Email.

    Declared fields limit accepted or returned data; service logic enforces the business
    operation.
    """
    email = serializers.EmailField(max_length=254)

    def validate_email(self, value):
        """Canonicalize registration/reset identity using the custom user manager."""
        return get_user_model().objects.normalize_email(value)


class VerifyCodeSerializer(RegistrationEmailSerializer):
    """Explicit API field contract for Verify Code.

    Declared fields limit accepted or returned data; service logic enforces the business
    operation.
    """
    code = serializers.RegexField(r'\A[0-9]{6}\Z', trim_whitespace=False, write_only=True)


class CompleteRegistrationSerializer(RegistrationEmailSerializer):
    """Explicit API field contract for Complete Registration.

    Declared fields limit accepted or returned data; service logic enforces the business
    operation.
    """
    password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=1024)
    password_confirm = serializers.CharField(write_only=True, trim_whitespace=False, max_length=1024)

    def validate(self, attrs):
        """Check matching passwords and Django password policy against an unsaved
        candidate; no user row is created here.
        """
        if attrs['password'] != attrs['password_confirm']:
            raise serializers.ValidationError({'password_confirm': 'Passwords do not match.'})
        try:
            # Unsaved candidate supports email-similarity validation without creating a User.
            validate_password(attrs['password'], user=get_user_model()(email=attrs['email']))
        except DjangoValidationError as exc:
            raise serializers.ValidationError({'password': exc.messages}) from None
        return attrs


class ResetLinkSerializer(serializers.Serializer):
    """Explicit API field contract for Reset Link.

    Declared fields limit accepted or returned data; service logic enforces the business
    operation.
    """
    uid = serializers.CharField(max_length=64, trim_whitespace=False, write_only=True)
    token = serializers.CharField(max_length=128, trim_whitespace=False, write_only=True)


class PasswordPairSerializer(serializers.Serializer):
    """Explicit API field contract for Password Pair.

    Declared fields limit accepted or returned data; service logic enforces the business
    operation.
    """
    password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=1024)
    password_confirm = serializers.CharField(write_only=True, trim_whitespace=False, max_length=1024)


class ResetPasswordSerializer(ResetLinkSerializer, PasswordPairSerializer):
    """Explicit API field contract for Reset Password.

    Declared fields limit accepted or returned data; service logic enforces the business
    operation.
    """
    pass


class AdminPasswordSerializer(PasswordPairSerializer):
    """Explicit API field contract for Admin Password.

    Declared fields limit accepted or returned data; service logic enforces the business
    operation.
    """
    current_password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=1024)


class DeleteAccountSerializer(serializers.Serializer):
    """Explicit API field contract for Delete Account.

    Declared fields limit accepted or returned data; service logic enforces the business
    operation.
    """
    confirm = serializers.BooleanField()
    current_password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=1024)

    def validate_confirm(self, value):
        """Require a literal affirmative deletion confirmation before account management is
        called.
        """
        if value is not True:
            raise serializers.ValidationError('Explicit account-deletion confirmation is required.')
        return value


class AdminProfileSerializer(serializers.ModelSerializer):
    """Explicit API field contract for Admin Profile.

    Declared fields limit accepted or returned data; service logic enforces the business
    operation.
    """
    class Meta:
        """Django schema/serialization options; constraints and field allowlists are part
        of the application contract.
        """
        model = get_user_model()
        fields = ('email', 'phone_number', 'password_changed_at')
        read_only_fields = fields


class AdminProfileUpdateSerializer(serializers.Serializer):
    """Explicit API field contract for Admin Profile Update.

    Declared fields limit accepted or returned data; service logic enforces the business
    operation.
    """
    phone_number = serializers.CharField(max_length=32, allow_blank=True, required=False)

    def validate(self, attrs):
        """Block the old email-update bypass while retaining backend phone support."""
        if 'email' in self.initial_data:
            raise serializers.ValidationError({'email': 'Use Change email address to verify your new email first.'})
        if not {'email', 'phone_number'}.intersection(attrs):
            raise serializers.ValidationError('Provide phone_number to update.')
        return attrs


class AdminCurrentPasswordSerializer(serializers.Serializer):
    """Password proof is input-only; the server establishes a bounded session grant."""
    current_password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=1024)


class AdminEmailCodeSerializer(serializers.Serializer):
    """Recipient comes from the password-confirmed challenge, never this request."""
    code = serializers.RegexField(r'\A[0-9]{6}\Z', trim_whitespace=False, write_only=True)


class StudentStatusSerializer(serializers.ModelSerializer):
    """Explicit API field contract for Student Status.

    Declared fields limit accepted or returned data; service logic enforces the business
    operation.
    """
    status = serializers.CharField(source='activity_status', read_only=True)

    class Meta:
        """Django schema/serialization options; constraints and field allowlists are part
        of the application contract.
        """
        model = get_user_model()
        fields = ('email', 'status')
        read_only_fields = fields


class StudentEmailUpdateSerializer(RegistrationEmailSerializer):
    """Compatibility input for the blocked legacy password-only email endpoint."""
    current_password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=1024)

    def validate(self, attrs):
        """A valid-looking legacy request still cannot skip new-mailbox verification."""
        raise serializers.ValidationError({'email': 'Use Change email address to verify your new email first.'})


class StudentPasswordChangeSerializer(PasswordPairSerializer):
    """Authenticated password changes require current-password proof, never an email code."""
    current_password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=1024)


class StudentAccountSerializer(serializers.Serializer):
    """Safe owner profile with authoritative server timing for the undo countdown."""
    email = serializers.EmailField()
    password_changed_at = serializers.DateTimeField(allow_null=True, read_only=True)
    deletion_requested_at = serializers.DateTimeField(allow_null=True)
    delete_after = serializers.DateTimeField(allow_null=True)
    can_undo = serializers.BooleanField()
    server_time = serializers.DateTimeField()


class PasswordCodeReceiptSerializer(serializers.Serializer):
    """Receipt contains timing only; neither the code nor its hash is returned."""
    detail = serializers.CharField()
    resend_after = serializers.DateTimeField()
    expires_at = serializers.DateTimeField()
    server_time = serializers.DateTimeField()


class StudentPasswordChangedSerializer(serializers.Serializer):
    """Return the committed owner snapshot so the UI need not replay after a failed read."""
    detail = serializers.CharField()
    account = StudentAccountSerializer(read_only=True)
