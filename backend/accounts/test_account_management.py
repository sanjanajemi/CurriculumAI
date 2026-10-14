"""Regression tests for the accounts backend boundary.

Fixtures and provider/network mocks exercise success, failure and security
invariants without real OpenAI credit. Test names identify the individual
scenarios; isolated PostgreSQL/storage is required for database tests.
"""

import re
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from django.core.cache import cache
from django.core.servers.basehttp import WSGIRequestHandler
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from chat.models import Citation, Conversation, Message
from knowledge.models import KnowledgeSource
from .models import PendingEmailVerification


@override_settings(
    MAILERS={'default': {'BACKEND': 'django.core.mail.backends.locmem.EmailBackend'}},
    CACHES={'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'phase-five-tests',
    }},
)
class PhaseFiveTestCase(TestCase):
    """Regression scenarios for Phase Five Test Case.

    Use isolated fixture data and mocked external dependencies. Assertions
    cover the behaviour named by each test, including rejected failure paths.
    """
    password = 'Original-Orbit!Quartz-47'
    new_password = 'Changed-Orbit!Quartz-86'

    @classmethod
    def setUpTestData(cls):
        """Prepare isolated PhaseFiveTestCase fixtures for repeatable regression checks."""
        User = get_user_model()
        cls.student = User.objects.create_user('student@example.com', cls.password)
        cls.other = User.objects.create_user('other@example.com', cls.password)
        cls.admin = User.objects.create_superuser('admin@example.com', cls.password)

    def setUp(self):
        """Prepare isolated PhaseFiveTestCase fixtures for repeatable regression checks."""
        cache.clear()
        self.client = APIClient(enforce_csrf_checks=True)

    def tearDown(self):
        """Release this test fixture's resources without deleting unrelated application
        data.
        """
        cache.clear()

    def mutate(self, path, data, method='post', client=None, **headers):
        """Send a session/CSRF-aware API mutation with controlled fixture input."""
        client = client or self.client
        token = client.get('/api/auth/csrf/').json()['csrfToken']
        return getattr(client, method)(
            '/api/auth/' + path, data, format='json', HTTP_X_CSRFTOKEN=token, **headers
        )

    def issue_reset(self, email=None, **headers):
        """Capture a reset link delivered to the fixture mailbox."""
        response = self.mutate('password-reset/request/', {'email': email or self.student.email}, **headers)
        self.assertEqual(response.status_code, 202)
        link = re.search(r'https?://\S+', mail.outbox[-1].body).group(0)
        query = parse_qs(urlsplit(link).fragment)
        return link, {'uid': query['uid'][0], 'token': query['token'][0]}

    def confirm_reset(self, proof, **changes):
        """Submit controlled reset credentials and replacement passwords through the API."""
        data = {**proof, 'password': self.new_password, 'password_confirm': self.new_password}
        data.update(changes)
        return self.mutate('password-reset/confirm/', data)

    def change_admin_email(self, email):
        """Use both current-password and NEW-mailbox proof; capture only a synthetic code."""
        self.assertEqual(self.mutate('admin/email/confirm-password/', {'current_password': self.password}).status_code, 200)
        self.assertEqual(self.mutate('admin/email/request-code/', {'email': email}).status_code, 202)
        code = re.search(r'\b[0-9]{6}\b', mail.outbox[-1].body).group(0)
        return self.mutate('admin/email/verify/', {'code': code})


class PasswordRecoveryTests(PhaseFiveTestCase):
    """Regression scenarios for Password Recovery Tests.

    Use isolated fixture data and mocked external dependencies. Assertions
    cover the behaviour named by each test, including rejected failure paths.
    """
    def test_request_reset_then_new_password_login_and_token_replay_rejected(self):
        """Verify request reset then new password login and token replay rejected."""
        response = self.mutate('password-reset/request/', {'email': ' Student@EXAMPLE.COM '})
        self.assertEqual(response.status_code, 202)
        self.assertEqual(mail.outbox[-1].to, [self.student.email])
        link = re.search(r'https?://\S+', mail.outbox[-1].body).group(0)
        query = parse_qs(urlsplit(link).fragment)
        proof = {key: query[key][0] for key in ('uid', 'token')}
        self.assertTrue(default_token_generator.check_token(self.student, proof['token']))
        self.assertNotIn(proof['token'], response.content.decode())
        self.assertNotIn(self.password, mail.outbox[-1].body)
        preview = self.mutate('password-reset/validate/', proof)
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(preview['Referrer-Policy'], 'no-referrer')
        self.assertIn('no-store', preview['Cache-Control'])
        self.student.refresh_from_db()
        self.assertTrue(self.student.check_password(self.password))  # Validation never resets a password.
        response = self.confirm_reset(proof)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get('/api/auth/me/').status_code, 403)
        self.student.refresh_from_db()
        self.assertTrue(self.student.check_password(self.new_password))
        self.assertFalse(self.student.check_password(self.password))
        self.assertEqual(self.confirm_reset(proof).status_code, 400)
        self.assertEqual(self.mutate('login/', {
            'email': self.student.email, 'password': self.password,
        }).status_code, 401)
        self.assertEqual(self.mutate('login/', {
            'email': self.student.email, 'password': self.new_password,
        }).status_code, 200)

    def test_unknown_disabled_and_unusable_accounts_share_receipt_without_email(self):
        """Verify unknown disabled and unusable accounts share receipt without email."""
        User = get_user_model()
        User.objects.create_user('disabled@example.com', self.password, is_active=False)
        User.objects.create_user('unusable@example.com')
        response = self.mutate('password-reset/request/', {'email': self.student.email})
        for email in ('unknown@example.com', 'disabled@example.com', 'unusable@example.com'):
            reply = self.mutate('password-reset/request/', {'email': email})
            self.assertEqual(reply.status_code, 202)
            self.assertEqual(reply.json(), response.json())
        self.assertEqual(len(mail.outbox), 1)
        self.issue_reset(self.admin.email)
        self.assertEqual(len(mail.outbox), 2)

    def test_duplicate_requests_share_cooldown_without_new_email(self):
        """Verify duplicate requests share cooldown without new email."""
        self.issue_reset()
        response = self.mutate('password-reset/request/', {'email': self.student.email.upper()})
        self.assertEqual(response.status_code, 202)
        self.assertEqual(len(mail.outbox), 1)

    @override_settings(ALLOWED_HOSTS=['testserver', 'untrusted.example'])
    def test_reset_link_uses_configured_destination_instead_of_request_host(self):
        """Verify reset link uses configured destination instead of request host."""
        link, _ = self.issue_reset(HTTP_HOST='untrusted.example')
        self.assertTrue(link.startswith(settings.PASSWORD_RESET_CONFIRM_URL + '#'))
        self.assertEqual(urlsplit(link).query, '')
        self.assertNotIn('untrusted.example', link)

    def test_invalid_uid_tampered_token_and_wrong_user_cannot_reset_password(self):
        """Verify invalid uid tampered token and wrong user cannot reset password."""
        _, proof = self.issue_reset()
        for changed in (
            {'uid': 'invalid'}, {'uid': 'LTU'},
            {'token': proof['token'][:-1] + ('0' if proof['token'][-1] != '0' else '1')},
        ):
            with self.subTest(changed=changed):
                self.assertEqual(self.confirm_reset({**proof, **changed}).status_code, 400)
        from django.utils.encoding import force_bytes
        from django.utils.http import urlsafe_base64_encode
        self.assertEqual(self.confirm_reset({**proof, 'uid': urlsafe_base64_encode(force_bytes(self.other.pk))}).status_code, 400)
        self.student.refresh_from_db()
        self.other.refresh_from_db()
        self.assertTrue(self.student.check_password(self.password))
        self.assertTrue(self.other.check_password(self.password))

    def test_expired_token_is_rejected(self):
        """Verify expired token is rejected."""
        _, proof = self.issue_reset()
        future = datetime.now() + timedelta(seconds=settings.PASSWORD_RESET_TIMEOUT + 2)
        with patch.object(default_token_generator, '_now', return_value=future):
            self.assertEqual(self.confirm_reset(proof).status_code, 400)
        self.student.refresh_from_db()
        self.assertTrue(self.student.check_password(self.password))

    def test_password_mismatch_and_django_validation_preserve_unused_link(self):
        """Verify password mismatch and django validation preserve unused link."""
        _, proof = self.issue_reset()
        self.assertEqual(self.confirm_reset(proof, password_confirm='different').status_code, 400)
        for weak in ('12345678', 'short', 'password', self.student.email):
            self.assertEqual(self.confirm_reset(proof, password=weak, password_confirm=weak).status_code, 400)
        self.assertEqual(self.confirm_reset(proof).status_code, 200)

    def test_reset_invalidates_existing_sessions_on_the_next_request(self):
        """Verify reset invalidates existing sessions on the next request."""
        self.client.force_login(self.student)
        another = APIClient(enforce_csrf_checks=True)
        another.force_login(self.student)
        _, proof = self.issue_reset()
        self.assertEqual(self.confirm_reset(proof).status_code, 200)
        self.assertEqual(self.client.get('/api/auth/me/').status_code, 403)
        self.assertEqual(another.get('/api/auth/me/').status_code, 403)

    def test_user_disabled_after_email_cannot_use_link(self):
        """Verify user disabled after email cannot use link."""
        _, proof = self.issue_reset()
        get_user_model().objects.filter(pk=self.student.pk).update(is_active=False)
        self.assertEqual(self.confirm_reset(proof).status_code, 400)

    def test_delivery_failure_is_generic_and_does_not_change_password(self):
        """Verify delivery failure is generic and does not change password."""
        with patch('accounts.recovery.send_mail', side_effect=RuntimeError('provider-secret')):
            response = self.mutate('password-reset/request/', {'email': self.student.email})
        unknown = self.mutate('password-reset/request/', {'email': 'unknown@example.com'})
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json(), unknown.json())
        self.assertNotIn('provider-secret', response.content.decode())
        self.student.refresh_from_db()
        self.assertTrue(self.student.check_password(self.password))

    def test_reset_posts_require_csrf_and_reject_foreign_origin(self):
        """Verify reset posts require csrf and reject foreign origin."""
        for path, payload in (
            ('password-reset/request/', {'email': self.student.email}),
            ('password-reset/validate/', {'uid': 'abc', 'token': 'abc'}),
            ('password-reset/confirm/', {'uid': 'abc', 'token': 'abc',
             'password': self.new_password, 'password_confirm': self.new_password}),
        ):
            self.assertEqual(self.client.post('/api/auth/' + path, payload, format='json').status_code, 403)
            self.assertEqual(self.mutate(path, payload, HTTP_ORIGIN='https://untrusted.example').status_code, 403)

    def test_request_ip_throttle_and_email_input_validation(self):
        """Verify request ip throttle and email input validation."""
        for _ in range(10):
            self.assertEqual(self.mutate('password-reset/request/', {'email': 'invalid'}).status_code, 400)
        reply = self.mutate('password-reset/request/', {'email': self.student.email})
        self.assertEqual(reply.status_code, 429)
        self.assertIn('Retry-After', reply)

    def test_new_email_links_keep_proof_out_of_http_request_target(self):
        """Fragments retain usable email proof without putting it in the server request URL."""
        link, proof = self.issue_reset()
        parts = urlsplit(link)
        self.assertEqual(parts.query, '')
        request_target = parts.path + ('?' + parts.query if parts.query else '')
        self.assertNotIn(proof['token'], request_target)
        self.assertNotIn('token=', request_target)
        self.assertEqual(parse_qs(parts.fragment)['token'][0], proof['token'])

    def test_validation_is_repeatable_and_does_not_consume_or_expose_proof(self):
        """Checking a valid proof is non-mutating; only password completion invalidates it."""
        _, proof = self.issue_reset()
        for _ in range(2):
            response = self.mutate('password-reset/validate/', proof)
            self.assertEqual(response.status_code, 200)
            self.assertNotIn(proof['token'], response.content.decode())
            self.assertEqual(response.wsgi_request.get_full_path(), '/api/auth/password-reset/validate/')
        self.student.refresh_from_db()
        self.assertTrue(self.student.check_password(self.password))
        self.assertEqual(self.confirm_reset(proof).status_code, 200)
        response = self.mutate('password-reset/validate/', proof)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {'detail': 'Invalid or expired password reset link.'})

    def test_validation_rejects_invalid_expired_and_wrong_account_proofs_generically(self):
        """The body-only check retains Django expiry/account binding and generic failures."""
        from django.utils.encoding import force_bytes
        from django.utils.http import urlsafe_base64_encode
        _, proof = self.issue_reset()
        for changed in ({'uid': 'invalid'}, {'token': 'synthetic-invalid-proof'},
                        {'uid': urlsafe_base64_encode(force_bytes(self.other.pk))}):
            response = self.mutate('password-reset/validate/', {**proof, **changed})
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.json(), {'detail': 'Invalid or expired password reset link.'})
        future = datetime.now() + timedelta(seconds=settings.PASSWORD_RESET_TIMEOUT + 2)
        with patch.object(default_token_generator, '_now', return_value=future):
            self.assertEqual(self.mutate('password-reset/validate/', proof).status_code, 400)

    def test_reset_credentials_are_not_accepted_through_get(self):
        """Both reset API steps require CSRF-protected POST bodies rather than URL proof."""
        for path in ('password-reset/validate/', 'password-reset/confirm/'):
            self.assertEqual(self.client.get('/api/auth/' + path).status_code, 405)
            self.assertEqual(self.mutate(path, {}).status_code, 400)

    def test_validation_and_completion_access_logs_do_not_contain_proof(self):
        """Capture the real Django access-log formatter for body-only fixture requests."""
        from types import SimpleNamespace
        _, proof = self.issue_reset()
        responses = [self.mutate('password-reset/validate/', proof), self.confirm_reset(proof)]
        with self.assertLogs('django.server', level='INFO') as captured:
            for response in responses:
                request = response.wsgi_request
                self.assertNotIn(proof['token'], request.get_full_path())
                handler = SimpleNamespace(request=request, log_date_time_string=lambda: 'synthetic-time')
                WSGIRequestHandler.log_message(handler, '"%s" %s %s',
                    f'{request.method} {request.get_full_path()} HTTP/1.1', str(response.status_code), '0')
        self.assertEqual(len(captured.records), 2)
        self.assertTrue(all(response.status_code == 200 for response in responses))
        self.assertNotIn(proof['token'], ''.join(captured.output))
        self.assertNotIn('token=', ''.join(captured.output))


class AccountManagementTests(PhaseFiveTestCase):
    """Regression scenarios for Account Management Tests.

    Use isolated fixture data and mocked external dependencies. Assertions
    cover the behaviour named by each test, including rejected failure paths.
    """
    def test_student_and_anonymous_cannot_access_admin_management(self):
        """Verify student and anonymous cannot access admin management."""
        for authenticated in (False, True):
            if authenticated:
                self.client.force_login(self.student)
            for path in ('admin/profile/', 'admin/users/'):
                self.assertEqual(self.client.get('/api/auth/' + path).status_code, 403)
            self.assertEqual(self.mutate('admin/profile/', {'phone_number': '123'}, method='patch').status_code, 403)
            self.assertEqual(self.mutate('admin/password/', {
                'current_password': self.password, 'password': self.new_password,
                'password_confirm': self.new_password,
            }).status_code, 403)

    def test_admin_profile_and_phone_update_are_self_scoped_without_privilege_fields(self):
        """Verify admin profile and phone update are self scoped without privilege fields."""
        self.client.force_login(self.admin)
        response = self.client.get('/api/auth/admin/profile/')
        self.assertEqual(response.json(), {'email': self.admin.email, 'phone_number': '', 'password_changed_at': None})
        response = self.mutate('admin/profile/', {
            'phone_number': '+45 12345678', 'id': self.student.pk, 'is_staff': False, 'is_superuser': False,
        }, method='patch')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.json()), {'email', 'phone_number', 'password_changed_at'})
        self.admin.refresh_from_db()
        self.student.refresh_from_db()
        self.assertEqual(self.admin.phone_number, '+45 12345678')
        self.assertTrue(self.admin.is_staff)
        self.assertTrue(self.admin.is_superuser)
        self.assertEqual(self.student.phone_number, '')

    def test_admin_email_change_requires_current_password_normalizes_and_changes_login(self):
        """Verify admin email change requires current password normalizes and changes
        login.
        """
        self.client.force_login(self.admin)
        self.assertEqual(self.mutate('admin/profile/', {'email': 'new.admin@example.com'}, method='patch').status_code, 400)
        self.assertEqual(self.mutate('admin/profile/', {
            'email': 'new.admin@example.com', 'current_password': 'incorrect',
        }, method='patch').status_code, 400)
        response = self.change_admin_email(' New.Admin@EXAMPLE.COM ')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['email'], 'new.admin@example.com')
        self.assertEqual(self.client.get('/api/auth/me/').json()['email'], 'new.admin@example.com')
        self.mutate('logout/', {})
        self.assertEqual(self.mutate('login/', {'email': 'admin@example.com', 'password': self.password}).status_code, 401)
        self.assertEqual(self.mutate('login/', {'email': 'NEW.ADMIN@example.com', 'password': self.password}).status_code, 200)

    def test_duplicate_email_and_invalid_profile_input_do_not_modify_accounts(self):
        """Verify duplicate email and invalid profile input do not modify accounts."""
        self.client.force_login(self.admin)
        self.assertEqual(self.mutate('admin/profile/', {
            'email': self.student.email.upper(), 'phone_number': '123', 'current_password': self.password,
        }, method='patch').status_code, 400)
        for payload in ({'email': 'invalid'}, {'phone_number': 'x' * 33}, {'is_staff': False}):
            self.assertEqual(self.mutate('admin/profile/', payload, method='patch').status_code, 400)
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.email, 'admin@example.com')
        self.assertEqual(self.admin.phone_number, '')

    def test_admin_password_change_requires_password_and_confirmation_then_retains_only_current_session(self):
        """Verify admin password change requires password and confirmation then retains
        only current session.
        """
        self.client.force_login(self.admin)
        another = APIClient(enforce_csrf_checks=True)
        another.force_login(self.admin)
        old_key = self.client.session.session_key
        data = {'current_password': self.password, 'password': self.new_password,
                'password_confirm': self.new_password}
        for changes in ({'current_password': 'incorrect'}, {'password_confirm': 'different'},
                        {'password': '12345678', 'password_confirm': '12345678'}):
            self.assertEqual(self.mutate('admin/password/', {**data, **changes}).status_code, 400)
        self.assertEqual(self.mutate('admin/password/', data).status_code, 200)
        self.assertNotEqual(self.client.session.session_key, old_key)
        self.assertEqual(self.client.get('/api/auth/me/').status_code, 200)
        self.assertEqual(another.get('/api/auth/me/').status_code, 403)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.check_password(self.new_password))
        self.assertFalse(self.admin.check_password(self.password))

    def test_admin_email_and_password_changes_invalidate_previous_reset_tokens(self):
        """Verify admin email and password changes invalidate previous reset tokens."""
        self.client.force_login(self.admin)
        _, proof = self.issue_reset(self.admin.email)
        self.assertEqual(self.change_admin_email('new.admin@example.com').status_code, 200)
        self.assertEqual(self.mutate('password-reset/validate/', proof).status_code, 400)
        _, next_proof = self.issue_reset('new.admin@example.com')
        self.assertEqual(self.mutate('admin/password/', {
            'current_password': self.password, 'password': self.new_password,
            'password_confirm': self.new_password,
        }).status_code, 200)
        self.assertEqual(self.mutate('password-reset/validate/', next_proof).status_code, 400)

    def test_student_deletion_requires_confirmation_and_current_password(self):
        """Verify student deletion requires confirmation and current password."""
        self.client.force_login(self.student)
        for payload in ({'current_password': self.password},
                        {'confirm': False, 'current_password': self.password},
                        {'confirm': True, 'current_password': 'incorrect'}):
            self.assertEqual(self.mutate('account/', payload, method='delete').status_code, 400)
            self.assertTrue(get_user_model().objects.filter(pk=self.student.pk).exists())

    def test_student_self_deletion_cascades_only_owned_history_preserves_corpus_and_invalidates_sessions(self):
        """Verify student self deletion cascades only owned history preserves corpus and
        invalidates sessions.
        """
        source = KnowledgeSource.objects.create(
            title='Opaque fixture', source_type='PDF', file='knowledge_sources/fixture.pdf',
            uploaded_by=self.student,
        )
        conversation = Conversation.objects.create(owner=self.student, title_ciphertext=b'opaque')
        other_chat = Conversation.objects.create(owner=self.other, title_ciphertext=b'opaque')
        message = Message.objects.create(
            conversation=conversation, sequence=0, role='ASSISTANT', tier='TIER_1', content_ciphertext=b'opaque',
        )
        citation = Citation.objects.create(
            message=message, source=source, position=0, source_identifier_snapshot=source.pk,
            source_title_snapshot=source.title, source_type_snapshot='PDF',
        )
        now = timezone.now()
        PendingEmailVerification.objects.create(email=self.student.email, expires_at=now, resend_after=now)
        self.client.force_login(self.student)
        another = APIClient(enforce_csrf_checks=True)
        another.force_login(self.student)
        response = self.mutate('account/', {
            'confirm': True, 'current_password': self.password, 'id': self.other.pk,
        }, method='delete')
        self.assertEqual(response.status_code, 202)
        self.assertTrue(get_user_model().objects.filter(pk=self.student.pk).exists())
        self.assertTrue(Conversation.objects.filter(pk=conversation.pk).exists())
        self.assertEqual(self.client.get('/api/auth/me/').status_code, 200)
        from .student_account import process_pending_account_deletions
        with patch('accounts.student_account.timezone.now', return_value=timezone.now() + timedelta(minutes=2, seconds=1)):
            self.assertEqual(process_pending_account_deletions(), (1, 0))
        self.assertFalse(get_user_model().objects.filter(pk=self.student.pk).exists())
        self.assertFalse(Conversation.objects.filter(pk=conversation.pk).exists())
        self.assertFalse(Message.objects.filter(pk=message.pk).exists())
        self.assertFalse(Citation.objects.filter(pk=citation.pk).exists())
        self.assertFalse(PendingEmailVerification.objects.filter(email=self.student.email).exists())
        self.assertTrue(Conversation.objects.filter(pk=other_chat.pk).exists())
        self.assertTrue(get_user_model().objects.filter(pk=self.other.pk).exists())
        source.refresh_from_db()
        self.assertIsNone(source.uploaded_by_id)
        self.assertEqual(self.client.get('/api/auth/me/').status_code, 403)
        self.assertEqual(another.get('/api/auth/me/').status_code, 403)

    def test_staff_and_superuser_cannot_delete_admin_account(self):
        """Verify staff and superuser cannot delete admin account."""
        staff = get_user_model().objects.create_user('staff@example.com', self.password, is_staff=True)
        super_only = get_user_model().objects.create_user('super@example.com', self.password, is_superuser=True)
        for user in (self.admin, staff, super_only):
            self.client.force_login(user)
            self.assertEqual(self.mutate('account/', {
                'confirm': True, 'current_password': self.password,
            }, method='delete').status_code, 403)
            self.assertTrue(get_user_model().objects.filter(pk=user.pk).exists())

    def test_admin_user_list_exposes_email_and_activity_status_only_with_90_day_boundary(self):
        """Verify admin user list exposes email and activity status only with 90 day
        boundary.
        """
        now = timezone.now()
        User = get_user_model()
        User.objects.filter(pk=self.student.pk).update(last_activity_at=now - timedelta(days=90))
        User.objects.filter(pk=self.other.pk).update(last_activity_at=now - timedelta(days=90, seconds=1))
        User.objects.create_user('never@example.com')
        User.objects.create_user('future@example.com', last_activity_at=now + timedelta(days=1))
        User.objects.create_user('disabled@example.com', is_active=False, last_activity_at=now)
        self.client.force_login(self.admin)
        with patch('accounts.selectors.timezone.now', return_value=now):
            response = self.client.get('/api/auth/admin/users/')
        self.assertEqual(response.status_code, 200)
        rows = response.json()['results']
        self.assertTrue(all(set(row) == {'email', 'status'} for row in rows))
        statuses = {row['email']: row['status'] for row in rows}
        self.assertEqual(statuses[self.student.email], 'Active')
        self.assertEqual(statuses[self.other.email], 'Inactive')
        self.assertEqual(statuses['never@example.com'], 'Inactive')
        self.assertEqual(statuses['future@example.com'], 'Inactive')
        self.assertEqual(statuses['disabled@example.com'], 'Active')
        self.assertNotIn(self.admin.email, statuses)
        self.assertNotIn('last_activity_at', response.content.decode())

    def test_admin_user_list_paginates_without_changing_student_activity(self):
        """Verify admin user list paginates without changing student activity."""
        User = get_user_model()
        User.objects.bulk_create([User(email=f'bulk{i:03}@example.com', password='!') for i in range(51)])
        self.client.force_login(self.admin)
        response = self.client.get('/api/auth/admin/users/')
        self.assertEqual(response.json()['count'], 53)
        self.assertEqual(len(response.json()['results']), 50)
        self.assertIsNotNone(response.json()['next'])
        next_page = self.client.get('/api/auth/admin/users/?page=2')
        self.assertEqual(len(next_page.json()['results']), 3)
        self.student.refresh_from_db()
        self.assertIsNone(self.student.last_activity_at)

    def test_account_mutations_require_csrf_and_disabled_sessions_are_denied(self):
        """Verify account mutations require csrf and disabled sessions are denied."""
        self.client.force_login(self.admin)
        self.assertEqual(self.client.patch('/api/auth/admin/profile/', {'phone_number': '123'}, format='json').status_code, 403)
        self.assertEqual(self.client.post('/api/auth/admin/password/', {
            'current_password': self.password, 'password': self.new_password,
            'password_confirm': self.new_password,
        }, format='json').status_code, 403)
        self.client.force_login(self.student)
        self.assertEqual(self.client.delete('/api/auth/account/', {
            'confirm': True, 'current_password': self.password,
        }, format='json').status_code, 403)
        User = get_user_model()
        User.objects.filter(pk=self.student.pk).update(is_active=False)
        self.assertEqual(self.mutate('account/', {
            'confirm': True, 'current_password': self.password,
        }, method='delete').status_code, 403)
