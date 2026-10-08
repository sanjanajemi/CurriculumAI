"""Regression tests for the accounts backend boundary.

Fixtures and provider/network mocks exercise success, failure and security
invariants without real OpenAI credit. Test names identify the individual
scenarios; isolated PostgreSQL/storage is required for database tests.
"""

import re
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password
from django.conf import settings
from django.core import mail
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from .models import PendingEmailVerification
from .registration import (
    CODE_LIFETIME, COMPLETION_LIFETIME, MAX_INCORRECT_ATTEMPTS,
    REGISTRATION_SESSION_KEY, RESEND_COOLDOWN,
)


@override_settings(
    MAILERS={'default': {'BACKEND': 'django.core.mail.backends.locmem.EmailBackend'}},
    CACHES={'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        'LOCATION': 'registration-tests',
    }},
)
class RegistrationTests(TestCase):
    """Regression scenarios for Registration Tests.

    Use isolated fixture data and mocked external dependencies. Assertions
    cover the behaviour named by each test, including rejected failure paths.
    """
    email = 'new.student@example.com'
    password = 'Vivid-Orbit!Quartz-47'

    def setUp(self):
        """Prepare isolated RegistrationTests fixtures for repeatable regression checks."""
        cache.clear()
        self.client = APIClient(enforce_csrf_checks=True)

    def tearDown(self):
        """Release this test fixture's resources without deleting unrelated application
        data.
        """
        cache.clear()

    def post(self, step, data, client=None):
        """Submit a controlled registration API payload with the fixture session/CSRF
        state.
        """
        client = client or self.client
        token = client.get('/api/auth/csrf/').json()['csrfToken']
        return client.post(
            f'/api/auth/register/{step}/', data, format='json', HTTP_X_CSRFTOKEN=token
        )

    def request_code(self, email=None):
        """Request a fixture email-verification challenge through the API."""
        response = self.post('request-code', {'email': email or self.email})
        self.assertEqual(response.status_code, 202)
        return response

    def delivered_code(self):
        """Read the verification code from Django's isolated test mail outbox."""
        match = re.search(r'code is: ([0-9]{6})', mail.outbox[-1].body)
        self.assertIsNotNone(match)
        return match.group(1)

    def verify(self):
        """Submit the fixture verification code and retain the resulting session grant."""
        response = self.post('verify-code', {'email': self.email, 'code': self.delivered_code()})
        self.assertEqual(response.status_code, 200)
        return response

    def complete(self, **changes):
        """Exercise account completion using the fixture client's verified session."""
        data = {'email': self.email, 'password': self.password, 'password_confirm': self.password}
        data.update(changes)
        return self.post('complete', data)

    def test_full_flow_creates_student_only_after_verification_and_logs_in(self):
        """Account completion authenticates immediately without a second login request."""
        self.request_code(' New.Student@EXAMPLE.COM ')
        self.assertFalse(get_user_model().objects.exists())
        self.verify()
        self.assertFalse(get_user_model().objects.exists())
        self.assertEqual(self.client.get('/api/auth/me/').status_code, 403)
        response = self.complete(is_staff=True, is_superuser=True, role='admin')
        self.assertEqual(response.status_code, 201)
        user = get_user_model().objects.get(email=self.email)
        self.assertTrue(user.check_password(self.password))
        self.assertNotEqual(user.password, self.password)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertTrue(user.is_active)
        self.assertIsNotNone(user.last_activity_at)
        self.assertIsNotNone(user.last_login)
        self.assertEqual(response.json()['user'], {
            'id': user.pk, 'email': self.email, 'role': 'student',
        })
        self.assertNotIn(self.password, response.content.decode())
        self.assertIn('no-store', response['Cache-Control'])
        self.assertFalse(PendingEmailVerification.objects.exists())
        self.assertNotIn(REGISTRATION_SESSION_KEY, self.client.session)
        self.assertEqual(self.client.session['_auth_user_id'], str(user.pk))
        self.assertEqual(set(response.json()), {'user', 'detail', 'csrfToken'})
        self.assertEqual(self.client.get('/api/auth/me/').json(), response.json()['user'])

    def test_completion_rotates_session_and_csrf_and_allows_student_chat(self):
        """Old session/CSRF credentials cannot authorize the newly registered account."""
        self.request_code()
        self.verify()
        old_key = self.client.session.session_key
        old_token = self.client.get('/api/auth/csrf/').json()['csrfToken']
        response = self.complete()
        self.assertEqual(response.status_code, 201)
        self.assertNotEqual(self.client.session.session_key, old_key)
        self.assertEqual(self.client.post('/api/chat/conversations/', {}, format='json',
                                          HTTP_X_CSRFTOKEN=old_token).status_code, 403)
        created = self.client.post('/api/chat/conversations/', {}, format='json',
                                    HTTP_X_CSRFTOKEN=response.json()['csrfToken'])
        self.assertEqual(created.status_code, 201)
        stranger = APIClient(enforce_csrf_checks=True)
        stranger.cookies[settings.SESSION_COOKIE_NAME] = old_key
        self.assertEqual(stranger.get('/api/auth/me/').status_code, 403)
        self.assertNotIn(REGISTRATION_SESSION_KEY, self.client.session)

    def test_failed_completion_never_authenticates_an_unverified_user(self):
        """Registration errors must not establish identity before the verification gate."""
        self.assertEqual(self.complete().status_code, 400)
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertEqual(self.client.get('/api/auth/me/').status_code, 403)
        self.assertFalse(get_user_model().objects.exists())

    def test_code_is_hashed_only_and_expires_after_ten_minutes(self):
        """Verify code is hashed only and expires after ten minutes."""
        now = timezone.now()
        with patch('accounts.registration.timezone.now', return_value=now):
            response = self.request_code()
        code = self.delivered_code()
        pending = PendingEmailVerification.objects.get(email=self.email)
        self.assertTrue(check_password(code, pending.code_hash))
        self.assertNotEqual(pending.code_hash, code)
        self.assertEqual(pending.expires_at, now + CODE_LIFETIME)
        self.assertEqual(pending.resend_after, now + RESEND_COOLDOWN)
        self.assertEqual(pending.attempt_count, 0)
        self.assertIsNone(pending.verified_at)
        self.assertEqual(mail.outbox[-1].to, [self.email])
        self.assertNotIn(code, response.content.decode())
        self.assertNotIn('code', [field.name for field in pending._meta.fields])
        self.assertFalse(get_user_model().objects.exists())

    def test_secure_random_generation_preserves_leading_zeroes(self):
        """Verify secure random generation preserves leading zeroes."""
        with patch('accounts.registration.secrets.randbelow', return_value=42) as random_code:
            self.request_code()
        random_code.assert_called_once_with(1_000_000)
        self.assertEqual(self.delivered_code(), '000042')
        self.verify()

    def test_completion_without_verification_cannot_create_user(self):
        """Verify completion without verification cannot create user."""
        self.assertEqual(self.complete().status_code, 400)
        self.request_code()
        self.assertEqual(self.complete().status_code, 400)
        self.assertFalse(get_user_model().objects.exists())

    def test_wrong_attempts_persist_and_fifth_attempt_invalidates_code(self):
        """Verify wrong attempts persist and fifth attempt invalidates code."""
        self.request_code()
        code = self.delivered_code()
        wrong = '999999' if code != '999999' else '000000'
        for count in range(1, MAX_INCORRECT_ATTEMPTS + 1):
            response = self.post('verify-code', {'email': self.email, 'code': wrong})
            self.assertEqual(response.status_code, 400)
            pending = PendingEmailVerification.objects.get(email=self.email)
            self.assertEqual(pending.attempt_count, count)
        self.assertEqual(pending.code_hash, '')
        self.assertEqual(self.post('verify-code', {'email': self.email, 'code': code}).status_code, 400)
        self.assertNotIn(REGISTRATION_SESSION_KEY, self.client.session)
        self.assertFalse(get_user_model().objects.exists())

    def test_correct_code_after_one_incorrect_attempt_still_verifies(self):
        """Verify correct code after one incorrect attempt still verifies."""
        self.request_code()
        code = self.delivered_code()
        wrong = '999999' if code != '999999' else '000000'
        self.assertEqual(self.post('verify-code', {'email': self.email, 'code': wrong}).status_code, 400)
        self.verify()
        pending = PendingEmailVerification.objects.get(email=self.email)
        self.assertEqual(pending.attempt_count, 1)
        self.assertIsNotNone(pending.verified_at)
        self.assertEqual(pending.code_hash, '')

    def test_expired_code_is_rejected_at_expiry_boundary(self):
        """Verify expired code is rejected at expiry boundary."""
        self.request_code()
        expiry = PendingEmailVerification.objects.get(email=self.email).expires_at
        with patch('accounts.registration.timezone.now', return_value=expiry):
            response = self.post('verify-code', {'email': self.email, 'code': self.delivered_code()})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(get_user_model().objects.exists())

    def test_resend_cooldown_then_new_code_replaces_old_code(self):
        """Verify resend cooldown then new code replaces old code."""
        with patch('accounts.registration.secrets.randbelow', return_value=123456):
            self.request_code()
        pending = PendingEmailVerification.objects.get(email=self.email)
        response = self.post('request-code', {'email': self.email.upper()})
        self.assertEqual(response.status_code, 429)
        self.assertGreater(int(response['Retry-After']), 0)
        self.assertEqual(len(mail.outbox), 1)
        with patch('accounts.registration.timezone.now', return_value=pending.resend_after), \
                patch('accounts.registration.secrets.randbelow', return_value=654321):
            self.request_code()
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(PendingEmailVerification.objects.count(), 1)
        self.assertEqual(self.post('verify-code', {'email': self.email, 'code': '123456'}).status_code, 400)
        self.verify()

    def test_used_code_cannot_be_verified_twice(self):
        """Verify used code cannot be verified twice."""
        self.request_code()
        code = self.delivered_code()
        self.verify()
        self.assertEqual(self.post('verify-code', {'email': self.email, 'code': code}).status_code, 400)
        self.assertEqual(self.complete().status_code, 201)
        self.assertEqual(self.complete().status_code, 400)
        self.assertEqual(get_user_model().objects.count(), 1)

    def test_verification_rotates_session_and_other_browser_cannot_complete(self):
        """Verify verification rotates session and other browser cannot complete."""
        self.request_code()
        session = self.client.session
        session['marker'] = 'before-verification'
        session.save()
        old_key = session.session_key
        self.verify()
        self.assertNotEqual(self.client.session.session_key, old_key)
        stranger = APIClient(enforce_csrf_checks=True)
        response = self.post('complete', {
            'email': self.email, 'password': self.password, 'password_confirm': self.password,
        }, client=stranger)
        self.assertEqual(response.status_code, 400)
        self.assertFalse(get_user_model().objects.exists())
        self.assertEqual(self.complete().status_code, 201)

    def test_completion_cannot_change_verified_email(self):
        """Verify completion cannot change verified email."""
        self.request_code()
        self.verify()
        self.assertEqual(self.complete(email='someone.else@example.com').status_code, 400)
        self.assertFalse(get_user_model().objects.exists())
        self.assertEqual(self.complete().status_code, 201)

    def test_completion_grant_expires_ten_minutes_after_verification(self):
        """Verify completion grant expires ten minutes after verification."""
        self.request_code()
        self.verify()
        pending = PendingEmailVerification.objects.get(email=self.email)
        with patch('accounts.registration.timezone.now',
                   return_value=pending.verified_at + COMPLETION_LIFETIME):
            response = self.complete()
        self.assertEqual(response.status_code, 400)
        self.assertFalse(get_user_model().objects.exists())

    def test_resend_revokes_previous_verified_grant_in_another_session(self):
        """Verify resend revokes previous verified grant in another session."""
        self.request_code()
        self.verify()
        pending = PendingEmailVerification.objects.get(email=self.email)
        another_browser = APIClient(enforce_csrf_checks=True)
        with patch('accounts.registration.timezone.now', return_value=pending.resend_after):
            response = self.post('request-code', {'email': self.email}, client=another_browser)
        self.assertEqual(response.status_code, 202)
        self.assertEqual(self.complete().status_code, 400)
        self.assertFalse(get_user_model().objects.exists())

    def test_password_confirmation_and_django_validators_allow_retry(self):
        """Verify password confirmation and django validators allow retry."""
        self.request_code()
        self.verify()
        self.assertEqual(self.complete(password_confirm='different-password').status_code, 400)
        for weak in ('12345678', 'short', 'password', self.email):
            with self.subTest(password=weak):
                response = self.complete(password=weak, password_confirm=weak)
                self.assertEqual(response.status_code, 400)
                self.assertIn('password', response.json())
                self.assertFalse(get_user_model().objects.exists())
        self.assertEqual(self.complete().status_code, 201)

    def test_already_registered_email_has_same_receipt_and_cooldown(self):
        """Verify already registered email has same receipt and cooldown."""
        existing = get_user_model().objects.create_user('existing@example.com', self.password)
        original_hash = existing.password
        new_response = self.request_code()
        response = self.request_code('EXISTING@example.com')
        self.assertEqual(response.json(), new_response.json())
        self.assertEqual(len(mail.outbox), 2)
        self.assertNotIn('code is:', mail.outbox[-1].body)
        self.assertEqual(self.post('request-code', {'email': existing.email}).status_code, 429)
        existing.refresh_from_db()
        self.assertEqual(existing.password, original_hash)
        self.assertEqual(get_user_model().objects.count(), 1)

    def test_account_created_elsewhere_between_verification_and_completion_is_preserved(self):
        """Verify account created elsewhere between verification and completion is
        preserved.
        """
        self.request_code()
        self.verify()
        existing = get_user_model().objects.create_user(self.email, 'original-password')
        original_hash = existing.password
        self.assertEqual(self.complete().status_code, 400)
        existing.refresh_from_db()
        self.assertEqual(existing.password, original_hash)
        self.assertEqual(get_user_model().objects.count(), 1)

    def test_email_delivery_failure_rolls_back_and_returns_safe_retryable_error(self):
        """Verify email delivery failure rolls back and returns safe retryable error."""
        with patch('accounts.registration.send_mail', side_effect=RuntimeError('provider-secret')):
            response = self.post('request-code', {'email': self.email})
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('provider-secret', response.content.decode())
        self.assertFalse(PendingEmailVerification.objects.exists())
        self.assertFalse(get_user_model().objects.exists())
        self.request_code()

    def test_failed_resend_preserves_previous_usable_code(self):
        """Verify failed resend preserves previous usable code."""
        self.request_code()
        pending = PendingEmailVerification.objects.get(email=self.email)
        original_hash = pending.code_hash
        with patch('accounts.registration.timezone.now', return_value=pending.resend_after), \
                patch('accounts.registration.send_mail', return_value=0):
            response = self.post('request-code', {'email': self.email})
        self.assertEqual(response.status_code, 503)
        pending.refresh_from_db()
        self.assertEqual(pending.code_hash, original_hash)
        self.verify()

    def test_registration_posts_require_csrf_and_reject_foreign_origin(self):
        """Verify registration posts require csrf and reject foreign origin."""
        payloads = {
            'request-code': {'email': self.email},
            'verify-code': {'email': self.email, 'code': '123456'},
            'complete': {'email': self.email, 'password': self.password, 'password_confirm': self.password},
        }
        for step, payload in payloads.items():
            with self.subTest(step=step):
                response = self.client.post(f'/api/auth/register/{step}/', payload, format='json')
                self.assertEqual(response.status_code, 403)
                token = self.client.get('/api/auth/csrf/').json()['csrfToken']
                response = self.client.post(
                    f'/api/auth/register/{step}/', payload, format='json',
                    HTTP_X_CSRFTOKEN=token, HTTP_ORIGIN='https://untrusted.example',
                )
                self.assertEqual(response.status_code, 403)
        self.assertFalse(PendingEmailVerification.objects.exists())
        self.assertFalse(get_user_model().objects.exists())

    def test_input_validation_and_post_only_contract(self):
        """Verify input validation and post only contract."""
        for step in ('request-code', 'verify-code', 'complete'):
            self.assertEqual(self.client.get(f'/api/auth/register/{step}/').status_code, 405)
        self.assertEqual(self.post('request-code', {'email': 'invalid'}).status_code, 400)
        for code in ('12345', '1234567', 'abcdef', ' 123456', '١٢٣٤٥٦'):
            with self.subTest(code=code):
                response = self.post('verify-code', {'email': self.email, 'code': code})
                self.assertEqual(response.status_code, 400)
        self.assertFalse(PendingEmailVerification.objects.exists())

    def test_ip_throttle_limits_requests_across_different_emails(self):
        """Verify ip throttle limits requests across different emails."""
        for _ in range(10):
            # Invalid input consumes the same IP budget without sending email.
            self.assertEqual(self.post('request-code', {'email': 'invalid'}).status_code, 400)
        response = self.post('request-code', {'email': self.email})
        self.assertEqual(response.status_code, 429)
        self.assertIn('Retry-After', response)
        self.assertFalse(PendingEmailVerification.objects.exists())

    def test_pending_email_normalization_and_database_case_uniqueness(self):
        """Verify pending email normalization and database case uniqueness."""
        self.request_code(' New.Student@EXAMPLE.COM ')
        self.assertEqual(PendingEmailVerification.objects.get().email, self.email)
        now = timezone.now()
        with self.assertRaises(IntegrityError), transaction.atomic():
            PendingEmailVerification.objects.bulk_create([
                PendingEmailVerification(email=self.email.upper(), expires_at=now, resend_after=now)
            ])
