"""Admin own-account security regression tests with locmem email and isolated PostgreSQL.

All credentials/codes are synthetic. No SMTP, OpenAI or application data is used.
"""
import re
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.contrib.auth.hashers import check_password, make_password
from django.core import mail
from django.db import IntegrityError
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts import admin_account
from accounts.models import AdminEmailChangeVerification
from .test_account_management import PhaseFiveTestCase


class AdminAccountSecurityTests(PhaseFiveTestCase):
    """Exercise role/session/CSRF boundaries and server-side sequential proof."""

    def setUp(self):
        super().setUp()
        self.client.force_login(self.admin)

    def confirm(self, **data):
        return self.mutate('admin/email/confirm-password/', {'current_password': self.password, **data})

    def send_code(self, email='replacement@example.com'):
        return self.mutate('admin/email/request-code/', {'email': email})

    def code(self):
        """Read the isolated test outbox, never a real mailbox or production log."""
        return re.search(r'\b[0-9]{6}\b', mail.outbox[-1].body).group(0)

    def start(self):
        self.assertEqual(self.confirm().status_code, 200)
        self.assertEqual(self.send_code().status_code, 202)
        return self.code()

    def verify(self, code, **data):
        return self.mutate('admin/email/verify/', {'code': code, **data})

    def test_own_profile_unknown_password_history_and_privacy(self):
        response = self.client.get('/api/auth/admin/profile/')
        self.assertEqual(response.json()['email'], self.admin.email)
        self.assertIsNone(response.json()['password_changed_at'])
        self.assertNotIn('password_changed_at', self.client.get('/api/auth/me/').json())
        self.assertNotIn('password_changed_at', str(self.client.get('/api/auth/admin/users/').json()))
        self.assertNotIn('password', response.json())

    def test_guest_student_and_disabled_admin_are_rejected(self):
        paths = ['admin/email/confirm-password/', 'admin/email/request-code/', 'admin/email/verify/', 'admin/password/']
        payload = {'current_password': self.password, 'email': 'replacement@example.com',
                   'code': '000000', 'password': self.new_password, 'password_confirm': self.new_password}
        for user in (None, self.student):
            client = APIClient(enforce_csrf_checks=True)
            if user:
                client.force_login(user)
            for path in paths:
                self.assertEqual(self.mutate(path, payload, client=client).status_code, 403)
        get_user_model().objects.filter(pk=self.admin.pk).update(is_active=False)
        self.assertEqual(self.confirm().status_code, 403)
        self.assertEqual(len(mail.outbox), 0)

    def test_every_email_mutation_requires_csrf(self):
        for path in ('confirm-password/', 'request-code/', 'verify/'):
            self.assertEqual(self.client.post('/api/auth/admin/email/' + path, {}, format='json').status_code, 403)

    def test_incorrect_password_never_creates_a_grant(self):
        response = self.confirm(current_password='incorrect')
        self.assertEqual(response.status_code, 400)
        self.assertIn('incorrect', response.json()['current_password'])
        self.assertFalse(AdminEmailChangeVerification.objects.exists())
        self.assertNotIn(admin_account.EMAIL_CHANGE_SESSION_KEY, self.client.session)

    def test_correct_password_creates_hashed_browser_bound_proof_only(self):
        old_session = self.client.session.session_key
        response = self.confirm()
        self.assertEqual(response.json(), {'detail': 'Password confirmed. Enter your new email address.'})
        self.assertNotEqual(self.client.session.session_key, old_session)
        challenge = AdminEmailChangeVerification.objects.get(user=self.admin)
        grant = self.client.session[admin_account.EMAIL_CHANGE_SESSION_KEY]
        self.assertNotEqual(challenge.grant_hash, grant)
        self.assertNotIn(grant, response.content.decode())
        self.assertEqual(self.client.get('/api/auth/me/').json()['role'], 'admin')

    def test_direct_later_steps_and_legacy_profile_bypass_are_rejected(self):
        self.assertEqual(self.send_code().status_code, 409)
        self.assertEqual(self.verify('000000').status_code, 409)
        self.assertEqual(self.mutate('admin/profile/', {'email': 'replacement@example.com', 'current_password': self.password}, method='patch').status_code, 400)
        with self.assertRaises(Exception) as failure:
            from accounts.account_management import update_admin_profile, EmailVerificationRequired
            update_admin_profile(self.admin.pk, {'email': 'replacement@example.com', 'current_password': self.password})
        self.assertIsInstance(failure.exception, EmailVerificationRequired)
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.email, 'admin@example.com')

    def test_unverified_replacement_does_not_change_the_account(self):
        self.confirm()
        self.assertEqual(self.verify('000000').status_code, 400)
        self.send_code()
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.email, 'admin@example.com')
        self.assertEqual(get_user_model().objects.count(), 3)

    def test_invalid_same_and_duplicate_recipients_are_rejected(self):
        self.confirm()
        for email in ('invalid', ' ADMIN@EXAMPLE.COM ', self.student.email.upper()):
            self.assertEqual(self.send_code(email).status_code, 400)
        self.assertEqual(len(mail.outbox), 0)

    def test_new_email_receives_code_old_mailbox_is_never_used(self):
        self.confirm()
        response = self.send_code(' Replacement@EXAMPLE.COM ')
        self.assertEqual(response.status_code, 202)
        self.assertEqual(mail.outbox[-1].to, ['replacement@example.com'])
        self.assertNotIn(self.admin.email, mail.outbox[-1].to)
        challenge = AdminEmailChangeVerification.objects.get(user=self.admin)
        self.assertTrue(check_password(self.code(), challenge.code_hash))
        self.assertNotEqual(challenge.code_hash, self.code())
        self.assertNotIn(self.code(), response.content.decode())
        self.assertNotIn('code_hash', response.json())
        self.assertEqual(challenge.expires_at - timezone.datetime.fromisoformat(response.json()['server_time']), timedelta(minutes=10))

    def test_other_browser_and_other_admin_cannot_use_the_proof(self):
        code = self.start()
        other_browser = APIClient(enforce_csrf_checks=True)
        other_browser.force_login(self.admin)
        self.assertEqual(self.mutate('admin/email/verify/', {'code': code}, client=other_browser).status_code, 409)
        second = get_user_model().objects.create_superuser('second.admin@example.com', self.password)
        self.client.force_login(second)
        self.assertEqual(self.verify(code).status_code, 409)
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.email, 'admin@example.com')

    def test_client_user_id_or_email_cannot_override_challenge_owner_or_recipient(self):
        code = self.start()
        response = self.verify(code, user_id=self.other.pk, email='unverified@example.com')
        self.assertEqual(response.status_code, 200)
        self.admin.refresh_from_db()
        self.other.refresh_from_db()
        self.assertEqual(self.admin.email, 'replacement@example.com')
        self.assertEqual(self.other.email, 'other@example.com')

    def test_wrong_attempts_commit_and_fifth_locks_out_even_the_right_code(self):
        code = self.start()
        wrong = '000000' if code != '000000' else '111111'
        for attempt in range(1, 6):
            self.assertEqual(self.verify(wrong).status_code, 400)
            self.assertEqual(AdminEmailChangeVerification.objects.get(user=self.admin).attempt_count, attempt)
        self.assertEqual(self.verify(code).status_code, 400)
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.email, 'admin@example.com')

    def test_code_expiry_and_password_proof_expiry_are_server_enforced(self):
        code = self.start()
        AdminEmailChangeVerification.objects.filter(user=self.admin).update(expires_at=timezone.now())
        self.assertEqual(self.verify(code).status_code, 400)
        AdminEmailChangeVerification.objects.filter(user=self.admin).update(password_verified_until=timezone.now())
        self.assertEqual(self.send_code().status_code, 409)
        self.assertEqual(self.verify(code).status_code, 409)

    def test_resend_cooldown_survives_reconfirmation_and_recipient_changes(self):
        self.start()
        self.assertEqual(self.send_code().status_code, 429)
        self.confirm()
        self.assertEqual(self.send_code('another@example.com').status_code, 429)
        self.assertEqual(len(mail.outbox), 1)

    def test_resend_replaces_code_resets_attempts_and_uses_new_email_only(self):
        self.start()
        AdminEmailChangeVerification.objects.filter(user=self.admin).update(resend_after=timezone.now(), attempt_count=4)
        with patch('accounts.admin_account.secrets.randbelow', return_value=123456):
            self.assertEqual(self.send_code().status_code, 202)
        challenge = AdminEmailChangeVerification.objects.get(user=self.admin)
        self.assertEqual(challenge.attempt_count, 0)
        self.assertTrue(check_password('123456', challenge.code_hash))
        self.assertEqual(mail.outbox[-1].to, ['replacement@example.com'])

    def test_mail_send_budget_is_account_scoped(self):
        self.confirm()
        for index in range(10):
            AdminEmailChangeVerification.objects.filter(user=self.admin).update(resend_after=timezone.now())
            self.assertEqual(self.send_code(f'new{index}@example.com').status_code, 202)
        self.assertEqual(self.send_code().status_code, 429)

    def test_mail_failure_rolls_back_challenge_and_never_exposes_smtp_details(self):
        self.confirm()
        for effect in (RuntimeError('private SMTP credential'), 0):
            kwargs = {'side_effect': effect} if isinstance(effect, Exception) else {'return_value': effect}
            with patch('accounts.admin_account.send_mail', **kwargs):
                response = self.send_code()
            self.assertEqual(response.status_code, 503)
            self.assertNotIn('private', response.content.decode())
            challenge = AdminEmailChangeVerification.objects.get(user=self.admin)
            self.assertEqual(challenge.email, '')
            self.assertEqual(challenge.code_hash, '')
            self.assertIsNone(challenge.resend_after)
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.email, 'admin@example.com')

    def test_success_preserves_account_role_permissions_session_and_consumes_proof(self):
        group = Group.objects.create(name='Synthetic administration')
        permission = Permission.objects.first()
        self.admin.groups.add(group)
        self.admin.user_permissions.add(permission)
        code = self.start()
        count = get_user_model().objects.count()
        response = self.verify(code)
        self.assertEqual(response.status_code, 200)
        self.admin.refresh_from_db()
        self.assertEqual(get_user_model().objects.count(), count)
        self.assertEqual(self.admin.email, 'replacement@example.com')
        self.assertTrue(self.admin.is_staff and self.admin.is_superuser)
        self.assertTrue(self.admin.groups.filter(pk=group.pk).exists())
        self.assertTrue(self.admin.user_permissions.filter(pk=permission.pk).exists())
        self.assertEqual(self.client.get('/api/auth/me/').json()['email'], self.admin.email)
        self.assertFalse(AdminEmailChangeVerification.objects.filter(user=self.admin).exists())
        self.assertNotIn(admin_account.EMAIL_CHANGE_SESSION_KEY, self.client.session)
        self.assertEqual(self.verify(code).status_code, 409)
        self.mutate('logout/', {})
        self.assertEqual(self.mutate('login/', {'email': 'admin@example.com', 'password': self.password}).status_code, 401)
        self.assertEqual(self.mutate('login/', {'email': self.admin.email, 'password': self.password}).status_code, 200)

    def test_email_taken_between_issue_and_completion_is_not_overwritten(self):
        code = self.start()
        get_user_model().objects.create_user('replacement@example.com', self.password)
        self.assertEqual(self.verify(code).status_code, 400)
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.email, 'admin@example.com')

    def test_database_uniqueness_race_rolls_back_without_internal_details(self):
        code = self.start()
        with patch.object(get_user_model(), 'save', side_effect=IntegrityError('private SQL')):
            response = self.verify(code)
        self.assertEqual(response.status_code, 400)
        self.assertNotIn('private', response.content.decode())
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.email, 'admin@example.com')
        self.assertTrue(AdminEmailChangeVerification.objects.filter(user=self.admin).exists())

    def test_password_change_invalidates_email_grant(self):
        self.start()
        self.assertEqual(self.mutate('admin/password/', {'current_password': self.password,
            'password': self.new_password, 'password_confirm': self.new_password}).status_code, 200)
        self.assertEqual(self.verify('000000').status_code, 409)

    def test_password_validation_rejects_wrong_mismatch_weak_and_same_without_timestamp(self):
        data = {'current_password': self.password, 'password': self.new_password, 'password_confirm': self.new_password}
        for changes in ({'current_password': 'wrong'}, {'password_confirm': 'different'},
                        {'password': '12345678', 'password_confirm': '12345678'},
                        {'password': self.password, 'password_confirm': self.password}):
            response = self.mutate('admin/password/', {**data, **changes})
            self.assertEqual(response.status_code, 400)
            self.admin.refresh_from_db()
            self.assertTrue(self.admin.check_password(self.password))
            self.assertIsNone(self.admin.password_changed_at)

    def test_password_change_is_hashed_timestamped_retains_session_without_email(self):
        another = APIClient(enforce_csrf_checks=True)
        another.force_login(self.admin)
        start = timezone.now()
        self.assertEqual(self.mutate('admin/password/', {'current_password': self.password,
            'password': self.new_password, 'password_confirm': self.new_password}).status_code, 200)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.check_password(self.new_password))
        self.assertNotEqual(self.admin.password, self.new_password)
        self.assertGreaterEqual(self.admin.password_changed_at, start)
        self.assertTrue(self.admin.is_staff and self.admin.is_superuser)
        self.assertEqual(self.client.get('/api/auth/me/').status_code, 200)
        self.assertEqual(another.get('/api/auth/me/').status_code, 403)
        self.assertEqual(len(mail.outbox), 0)
        self.assertIsNotNone(self.client.get('/api/auth/admin/profile/').json()['password_changed_at'])

    def test_timestamp_records_admin_reset_and_partial_password_save_but_not_profile_updates(self):
        _, proof = self.issue_reset(self.admin.email)
        self.assertEqual(self.confirm_reset(proof).status_code, 200)
        self.admin.refresh_from_db()
        first = self.admin.password_changed_at
        self.assertIsNotNone(first)
        self.admin.phone_number = 'optional'
        self.admin.save(update_fields=['phone_number'])
        self.assertEqual(self.admin.password_changed_at, first)
        self.admin.set_password('Another-Synthetic-Password!82')
        self.admin.save(update_fields=['password'])
        self.admin.refresh_from_db()
        self.assertGreater(self.admin.password_changed_at, first)
        self.student.set_password(self.new_password)
        self.student.save()
        self.assertIsNotNone(self.student.password_changed_at)

    def test_unexpected_failures_are_safe(self):
        with patch('accounts.admin_account.confirm_password', side_effect=RuntimeError('private database exception')):
            response = self.confirm()
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('private', response.content.decode())

    @override_settings(PASSWORD_HASHERS=[
        'django.contrib.auth.hashers.PBKDF2PasswordHasher',
        'django.contrib.auth.hashers.MD5PasswordHasher',
    ])
    def test_hash_upgrade_is_not_reported_as_a_password_change(self):
        """Automatic hashing upgrades preserve the unknown historical password-change time."""
        get_user_model().objects.filter(pk=self.admin.pk).update(password=make_password(self.password, hasher='md5'))
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.check_password(self.password))
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.password.startswith('pbkdf2_sha256$'))
        self.assertIsNone(self.admin.password_changed_at)
