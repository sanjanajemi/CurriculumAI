"""Student security/deletion regressions using isolated users and in-memory email.

No real mailbox, credential, conversation or AI provider is used by these tests.
The original deletion assertions remain, with new mailbox-proof account tests.
"""
import re
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.contrib.auth.hashers import check_password
from django.core import mail
from django.core.cache import cache
from django.db import DatabaseError, IntegrityError
from django.utils import timezone
from rest_framework.test import APIClient

from chat.models import Conversation
from chat.services import create_conversation
from accounts import student_account
from accounts.models import StudentEmailChangeVerification, PasswordChangeVerification
from accounts.student_account import process_pending_account_deletions
from .test_account_management import PhaseFiveTestCase


class StudentAccountTests(PhaseFiveTestCase):
    """Assert owner proof, new mailbox proof, secure password changes and deletion grace."""

    def setUp(self):
        super().setUp()
        self.client.force_login(self.student)

    def confirm(self, **changes):
        return self.mutate('account/email/confirm-password/', {'current_password': self.password, **changes})

    def send_code(self, email='updated@example.com'):
        return self.mutate('account/email/request-code/', {'email': email})

    def code(self):
        return re.search(r'\b[0-9]{6}\b', mail.outbox[-1].body).group(0)

    def issue_code(self):
        self.assertEqual(self.confirm().status_code, 200)
        self.assertEqual(self.send_code().status_code, 202)
        return self.code()

    def verify(self, code, **changes):
        return self.mutate('account/email/verify/', {'code': code, **changes})

    def change(self, **changes):
        return self.mutate('account/password/', {'current_password': self.password,
            'password': self.new_password, 'password_confirm': self.new_password, **changes})

    def schedule(self):
        return self.mutate('account/', {'current_password': self.password, 'confirm': True}, method='delete')

    def test_get_is_read_only_owner_snapshot_and_timestamp_private(self):
        response = self.client.get('/api/auth/account/')
        self.assertEqual(set(response.json()), {'email', 'password_changed_at', 'deletion_requested_at', 'delete_after', 'can_undo', 'server_time'})
        self.assertEqual(response.json()['email'], self.student.email)
        self.assertIsNone(response.json()['password_changed_at'])
        self.assertNotIn('password_changed_at', self.client.get('/api/auth/me/').json())
        self.client.force_login(self.admin)
        self.assertNotIn('password_changed_at', str(self.client.get('/api/auth/admin/users/').json()))

    def test_password_required_wrong_proof_never_creates_a_grant(self):
        self.assertEqual(self.mutate('account/email/confirm-password/', {}).status_code, 400)
        self.assertEqual(self.confirm(current_password='wrong').status_code, 400)
        self.assertFalse(StudentEmailChangeVerification.objects.exists())
        self.assertNotIn(student_account.EMAIL_CHANGE_SESSION_KEY, self.client.session)
        self.assertEqual(len(mail.outbox), 0)

    def test_correct_password_rotates_session_and_keeps_grant_server_side(self):
        key = self.client.session.session_key
        response = self.confirm()
        self.assertEqual(response.status_code, 200)
        self.assertNotEqual(key, self.client.session.session_key)
        grant = self.client.session[student_account.EMAIL_CHANGE_SESSION_KEY]
        self.assertNotEqual(StudentEmailChangeVerification.objects.get(user=self.student).grant_hash, grant)
        self.assertNotIn(grant, response.content.decode())
        self.assertEqual(self.client.get('/api/auth/me/').json()['role'], 'student')

    def test_direct_steps_legacy_email_and_legacy_password_proof_cannot_bypass(self):
        self.assertEqual(self.send_code().status_code, 409)
        self.assertEqual(self.verify('000000').status_code, 409)
        self.assertEqual(self.mutate('account/', {'email': 'new@example.com', 'current_password': self.password}, method='patch').status_code, 400)
        with self.assertRaises(Exception) as failure:
            student_account.change_email(self.student.pk, 'new@example.com', self.password)
        self.assertIsInstance(failure.exception, student_account.EmailVerificationRequired)
        self.assertEqual(self.mutate('account/password/request-code/', {}).status_code, 410)
        self.assertEqual(self.mutate('account/password/', {'code': '123456', 'password': self.new_password, 'password_confirm': self.new_password}).status_code, 400)
        self.student.refresh_from_db()
        self.assertEqual(self.student.email, 'student@example.com')
        self.assertTrue(self.student.check_password(self.password))
        self.assertEqual(len(mail.outbox), 0)

    def test_invalid_same_and_duplicate_addresses_do_not_send_or_change_email(self):
        self.confirm()
        for email in ('invalid', ' STUDENT@EXAMPLE.COM ', self.other.email.upper(), self.admin.email):
            self.assertEqual(self.send_code(email).status_code, 400)
        self.assertEqual(len(mail.outbox), 0)
        self.student.refresh_from_db()
        self.assertEqual(self.student.email, 'student@example.com')

    def test_code_goes_only_to_new_email_is_hashed_not_returned_and_expires_in_ten_minutes(self):
        self.confirm()
        response = self.send_code(' Updated@EXAMPLE.COM ')
        self.assertEqual(response.status_code, 202)
        self.assertEqual(mail.outbox[-1].to, ['updated@example.com'])
        self.assertNotIn(self.student.email, mail.outbox[-1].to)
        challenge = StudentEmailChangeVerification.objects.get(user=self.student)
        self.assertTrue(check_password(self.code(), challenge.code_hash))
        self.assertNotEqual(challenge.code_hash, self.code())
        self.assertNotIn(self.code(), response.content.decode())
        self.assertNotIn('code_hash', response.json())
        self.assertEqual(challenge.expires_at - timezone.datetime.fromisoformat(response.json()['server_time']), timedelta(minutes=10))
        self.student.refresh_from_db()
        self.assertEqual(self.student.email, 'student@example.com')
        self.assertEqual(self.verify('000000' if self.code() != '000000' else '111111').status_code, 400)

    def test_attempt_counts_commit_and_fifth_blocks_even_correct_code(self):
        code = self.issue_code()
        wrong = '000000' if code != '000000' else '111111'
        for attempt in range(1, 6):
            self.assertEqual(self.verify(wrong).status_code, 400)
            self.assertEqual(StudentEmailChangeVerification.objects.get(user=self.student).attempt_count, attempt)
        self.assertEqual(self.verify(code).status_code, 400)
        self.student.refresh_from_db()
        self.assertEqual(self.student.email, 'student@example.com')

    def test_code_expiry_and_browser_proof_expiry_are_enforced(self):
        code = self.issue_code()
        StudentEmailChangeVerification.objects.filter(user=self.student).update(expires_at=timezone.now())
        self.assertEqual(self.verify(code).status_code, 400)
        StudentEmailChangeVerification.objects.filter(user=self.student).update(password_verified_until=timezone.now())
        self.assertEqual(self.send_code().status_code, 409)
        self.assertEqual(self.verify(code).status_code, 409)

    def test_resend_cooldown_survives_reconfirmation_and_recipient_change(self):
        self.issue_code()
        self.assertEqual(self.send_code().status_code, 429)
        self.confirm()
        self.assertEqual(self.send_code('another@example.com').status_code, 429)
        self.assertEqual(len(mail.outbox), 1)
        with patch('accounts.email_change.timezone.now', return_value=timezone.now() + timedelta(seconds=61)):
            self.assertEqual(self.send_code().status_code, 202)

    def test_resend_replaces_old_code_and_resets_attempts(self):
        with patch('accounts.email_change.secrets.randbelow', return_value=123456):
            old = self.issue_code()
        StudentEmailChangeVerification.objects.filter(user=self.student).update(resend_after=timezone.now(), attempt_count=4)
        with patch('accounts.email_change.secrets.randbelow', return_value=654321):
            self.assertEqual(self.send_code().status_code, 202)
        self.assertEqual(StudentEmailChangeVerification.objects.get(user=self.student).attempt_count, 0)
        self.assertEqual(self.verify(old).status_code, 400)
        self.assertEqual(self.verify('654321').status_code, 200)

    def test_other_student_or_browser_cannot_use_this_grant(self):
        code = self.issue_code()
        other_browser = APIClient(enforce_csrf_checks=True)
        other_browser.force_login(self.student)
        self.assertEqual(self.mutate('account/email/verify/', {'code': code}, client=other_browser).status_code, 409)
        self.client.force_login(self.other)
        self.assertEqual(self.verify(code).status_code, 409)
        self.student.refresh_from_db()
        self.assertEqual(self.student.email, 'student@example.com')

    def test_completion_updates_same_owner_role_permissions_history_session_and_login(self):
        conversation = create_conversation(self.student)
        group = Group.objects.create(name='Synthetic users')
        permission = Permission.objects.first()
        self.student.groups.add(group); self.student.user_permissions.add(permission)
        count = get_user_model().objects.count()
        response = self.verify(self.issue_code(), user_id=self.other.pk, email='unverified@example.com', is_staff=True)
        self.assertEqual(response.status_code, 200)
        self.student.refresh_from_db(); self.other.refresh_from_db()
        self.assertEqual(get_user_model().objects.count(), count)
        self.assertEqual(self.student.email, 'updated@example.com')
        self.assertEqual(self.other.email, 'other@example.com')
        self.assertFalse(self.student.is_staff or self.student.is_superuser)
        self.assertEqual(Conversation.objects.get(pk=conversation.pk).owner_id, self.student.pk)
        self.assertTrue(self.student.groups.filter(pk=group.pk).exists())
        self.assertTrue(self.student.user_permissions.filter(pk=permission.pk).exists())
        self.assertFalse(StudentEmailChangeVerification.objects.filter(user=self.student).exists())
        self.assertNotIn(student_account.EMAIL_CHANGE_SESSION_KEY, self.client.session)
        self.assertEqual(self.verify('000000').status_code, 409)
        self.assertEqual(self.client.get('/api/auth/me/').json()['email'], 'updated@example.com')
        self.mutate('logout/', {})
        self.assertEqual(self.mutate('login/', {'email': 'student@example.com', 'password': self.password}).status_code, 401)
        self.assertEqual(self.mutate('login/', {'email': 'updated@example.com', 'password': self.password}).status_code, 200)

    def test_uniqueness_recheck_and_database_race_preserve_original_account(self):
        code = self.issue_code()
        with patch.object(get_user_model(), 'save', side_effect=IntegrityError('private SQL')):
            response = self.verify(code)
        self.assertEqual(response.status_code, 400)
        self.assertNotIn('private', response.content.decode())
        self.student.refresh_from_db()
        self.assertEqual(self.student.email, 'student@example.com')
        get_user_model().objects.create_user('updated@example.com', self.password)
        self.assertEqual(self.verify(code).status_code, 400)

    def test_delivery_failure_rolls_back_code_and_preserves_identity(self):
        self.confirm()
        with patch('accounts.student_account.send_mail', side_effect=RuntimeError('private SMTP password')):
            response = self.send_code()
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('private', response.content.decode())
        challenge = StudentEmailChangeVerification.objects.get(user=self.student)
        self.assertEqual(challenge.code_hash, '')
        self.assertIsNone(challenge.resend_after)
        self.student.refresh_from_db()
        self.assertEqual(self.student.email, 'student@example.com')

    def test_password_checks_current_confirmation_policy_and_same_without_side_effects(self):
        for changes in ({'current_password': 'wrong'}, {'password_confirm': 'different'},
                        {'password': '12345678', 'password_confirm': '12345678'},
                        {'password': self.password, 'password_confirm': self.password}):
            self.assertEqual(self.change(**changes).status_code, 400)
            self.student.refresh_from_db()
            self.assertTrue(self.student.check_password(self.password))
            self.assertIsNone(self.student.password_changed_at)
        self.assertEqual(self.mutate('account/password/', {'password': self.new_password, 'password_confirm': self.new_password}).status_code, 400)

    def test_password_is_hashed_timestamp_server_controlled_preserves_role_history_and_session(self):
        conversation = create_conversation(self.student)
        another = APIClient(enforce_csrf_checks=True); another.force_login(self.student)
        group = Group.objects.create(name='Synthetic retained role'); self.student.groups.add(group)
        start = timezone.now(); key = self.client.session.session_key
        response = self.change(user_id=self.other.pk, is_staff=True, password_changed_at='2099-01-01T00:00:00Z')
        self.assertEqual(response.status_code, 200)
        self.student.refresh_from_db(); self.other.refresh_from_db()
        self.assertTrue(self.student.check_password(self.new_password))
        self.assertNotEqual(self.student.password, self.new_password)
        self.assertTrue(self.other.check_password(self.password))
        self.assertGreaterEqual(self.student.password_changed_at, start)
        self.assertLessEqual(self.student.password_changed_at, timezone.now())
        self.assertEqual(response.json()['account']['password_changed_at'], self.client.get('/api/auth/account/').json()['password_changed_at'])
        self.assertFalse(self.student.is_staff or self.student.is_superuser)
        self.assertTrue(self.student.groups.filter(pk=group.pk).exists())
        self.assertEqual(Conversation.objects.get(pk=conversation.pk).owner_id, self.student.pk)
        self.assertNotEqual(key, self.client.session.session_key)
        self.assertEqual(self.client.get('/api/auth/me/').status_code, 200)
        self.assertEqual(another.get('/api/auth/me/').status_code, 403)
        self.assertEqual(len(mail.outbox), 0)

    def test_password_change_consumes_email_proof_and_reset_records_real_timestamp(self):
        self.issue_code()
        self.assertEqual(self.change().status_code, 200)
        self.assertEqual(self.verify('000000').status_code, 409)
        self.assertNotIn(student_account.EMAIL_CHANGE_SESSION_KEY, self.client.session)
        self.client.logout()
        _, proof = self.issue_reset()
        before = timezone.now()
        self.assertEqual(self.confirm_reset(proof, password='Another-Reset-Password!47', password_confirm='Another-Reset-Password!47').status_code, 200)
        self.student.refresh_from_db()
        self.assertGreaterEqual(self.student.password_changed_at, before)

    def test_guest_admin_and_disabled_student_denied_all_owner_endpoints(self):
        paths = ('account/email/confirm-password/', 'account/email/request-code/', 'account/email/verify/', 'account/password/', 'account/undo-delete/')
        for user in (None, self.admin):
            client = APIClient(enforce_csrf_checks=True)
            if user: client.force_login(user)
            self.assertEqual(client.get('/api/auth/account/').status_code, 403)
            for path in paths:
                self.assertEqual(self.mutate(path, {}, client=client).status_code, 403)
        get_user_model().objects.filter(pk=self.student.pk).update(is_active=False)
        self.assertEqual(self.confirm().status_code, 403)

    def test_all_mutations_require_csrf_and_reject_foreign_origin(self):
        for path in ('account/email/confirm-password/', 'account/email/request-code/', 'account/email/verify/', 'account/password/', 'account/undo-delete/'):
            self.assertEqual(self.client.post('/api/auth/' + path, {}, format='json').status_code, 403)
            self.assertEqual(self.mutate(path, {}, HTTP_ORIGIN='https://foreign.example').status_code, 403)

    def test_deletion_is_durable_idempotent_and_undo_keeps_account(self):
        """Repeated clicks cannot extend grace; undo keeps data and authenticated session."""
        first = self.schedule()
        self.assertEqual(first.status_code, 202)
        self.assertTrue(first.json()['can_undo'])
        with patch('accounts.student_account.timezone.now', return_value=timezone.now() + timedelta(seconds=30)):
            second = self.schedule()
        self.assertEqual(first.json()['delete_after'], second.json()['delete_after'])
        self.assertEqual(self.client.get('/api/auth/account/').json()['delete_after'], first.json()['delete_after'])
        self.assertEqual(process_pending_account_deletions(), (0, 0))
        self.assertEqual(self.mutate('account/undo-delete/', {}).status_code, 200)
        self.student.refresh_from_db()
        self.assertIsNone(self.student.deletion_requested_at)
        self.assertEqual(self.client.get('/api/auth/me/').status_code, 200)
        self.assertEqual(self.mutate('account/undo-delete/', {}).status_code, 409)

    def test_pending_deletion_blocks_identity_mutation_and_consumes_old_code(self):
        """Settings are paused during grace; an existing password code is invalidated."""
        self.issue_code()
        self.schedule()
        self.assertFalse(StudentEmailChangeVerification.objects.filter(user=self.student).exists())
        self.assertEqual(self.confirm().status_code, 409)
        self.assertEqual(self.send_code().status_code, 409)
        self.assertEqual(self.change().status_code, 409)

    def test_undo_rejected_at_exact_deadline_cleanup_afterwards(self):
        """Boundary timing comes from the server, with no dependence on browser activity."""
        self.schedule()
        self.student.refresh_from_db()
        at_deadline = self.student.deletion_requested_at + timedelta(minutes=2)
        with patch('accounts.student_account.timezone.now', return_value=at_deadline):
            self.assertEqual(self.mutate('account/undo-delete/', {}).status_code, 409)
            self.assertFalse(self.client.get('/api/auth/account/').json()['can_undo'])
            self.assertEqual(process_pending_account_deletions(), (1, 0))
        self.assertFalse(get_user_model().objects.filter(pk=self.student.pk).exists())
        self.assertEqual(self.client.get('/api/auth/me/').status_code, 403)

    def test_cleanup_excludes_admin_and_continues_after_failure(self):
        """Even accidental pending metadata cannot delete an administrator."""
        past = timezone.now() - timedelta(minutes=3)
        get_user_model().objects.filter(pk__in=[self.admin.pk, self.student.pk, self.other.pk]).update(deletion_requested_at=past)
        original = get_user_model().delete
        def delete(user, *args, **kwargs):
            if user.pk == self.student.pk:
                raise DatabaseError('private-db-detail')
            return original(user, *args, **kwargs)
        with patch.object(get_user_model(), 'delete', delete):
            self.assertEqual(process_pending_account_deletions(), (1, 1))
        self.assertTrue(get_user_model().objects.filter(pk=self.admin.pk).exists())
        self.assertTrue(get_user_model().objects.filter(pk=self.student.pk).exists())
        self.assertFalse(get_user_model().objects.filter(pk=self.other.pk).exists())

    def test_mutation_throttling_and_unexpected_error_redaction(self):
        """Abuse limits are account keyed; unexpected SQL details remain server-side."""
        with patch('accounts.student_account.confirm_email_password', side_effect=RuntimeError('private-db-detail')):
            response = self.confirm()
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('private-db-detail', response.content.decode())
        cache.clear()
        for _ in range(30):
            self.assertEqual(self.mutate('account/undo-delete/', {}).status_code, 409)
        self.assertEqual(self.mutate('account/undo-delete/', {}).status_code, 429)

    def test_password_email_has_dedicated_account_throttle(self):
        """Shared cache-compatible account keys limit mailbox requests independently."""
        with patch('accounts.student_account.request_email_code', return_value={'detail': 'Sent.'}) as send:
            for _ in range(10):
                self.assertEqual(self.send_code().status_code, 202)
            response = self.send_code()
        self.assertEqual(response.status_code, 429)
        self.assertEqual(send.call_count, 10)
        self.assertGreater(int(response['Retry-After']), 60)
