"""Additional regression assertions; thesis methods were permanently moved."""
from test.thesis_verification.shared.accounts.test_registration import *  # noqa: F401,F403
from test.thesis_verification.shared.accounts.test_registration import RegistrationTests as _RegistrationTestsFixture


class RegistrationTests(_RegistrationTestsFixture):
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
        with patch('accounts.registration.secrets.randbelow', return_value=42) as random_code:
            self.request_code()
        random_code.assert_called_once_with(1_000_000)
        self.assertEqual(self.delivered_code(), '000042')
        self.verify()

    def test_completion_without_verification_cannot_create_user(self):
        self.assertEqual(self.complete().status_code, 400)
        self.request_code()
        self.assertEqual(self.complete().status_code, 400)
        self.assertFalse(get_user_model().objects.exists())

    def test_wrong_attempts_persist_and_fifth_attempt_invalidates_code(self):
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
        self.request_code()
        expiry = PendingEmailVerification.objects.get(email=self.email).expires_at
        with patch('accounts.registration.timezone.now', return_value=expiry):
            response = self.post('verify-code', {'email': self.email, 'code': self.delivered_code()})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(get_user_model().objects.exists())

    def test_resend_cooldown_then_new_code_replaces_old_code(self):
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
        self.request_code()
        code = self.delivered_code()
        self.verify()
        self.assertEqual(self.post('verify-code', {'email': self.email, 'code': code}).status_code, 400)
        self.assertEqual(self.complete().status_code, 201)
        self.assertEqual(self.complete().status_code, 400)
        self.assertEqual(get_user_model().objects.count(), 1)

    def test_verification_rotates_session_and_other_browser_cannot_complete(self):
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
        self.request_code()
        self.verify()
        self.assertEqual(self.complete(email='someone.else@example.com').status_code, 400)
        self.assertFalse(get_user_model().objects.exists())
        self.assertEqual(self.complete().status_code, 201)

    def test_completion_grant_expires_ten_minutes_after_verification(self):
        self.request_code()
        self.verify()
        pending = PendingEmailVerification.objects.get(email=self.email)
        with patch('accounts.registration.timezone.now',
                   return_value=pending.verified_at + COMPLETION_LIFETIME):
            response = self.complete()
        self.assertEqual(response.status_code, 400)
        self.assertFalse(get_user_model().objects.exists())

    def test_resend_revokes_previous_verified_grant_in_another_session(self):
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
        self.request_code()
        self.verify()
        existing = get_user_model().objects.create_user(self.email, 'original-password')
        original_hash = existing.password
        self.assertEqual(self.complete().status_code, 400)
        existing.refresh_from_db()
        self.assertEqual(existing.password, original_hash)
        self.assertEqual(get_user_model().objects.count(), 1)

    def test_email_delivery_failure_rolls_back_and_returns_safe_retryable_error(self):
        with patch('accounts.registration.send_mail', side_effect=RuntimeError('provider-secret')):
            response = self.post('request-code', {'email': self.email})
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('provider-secret', response.content.decode())
        self.assertFalse(PendingEmailVerification.objects.exists())
        self.assertFalse(get_user_model().objects.exists())
        self.request_code()

    def test_failed_resend_preserves_previous_usable_code(self):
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
        for step in ('request-code', 'verify-code', 'complete'):
            self.assertEqual(self.client.get(f'/api/auth/register/{step}/').status_code, 405)
        self.assertEqual(self.post('request-code', {'email': 'invalid'}).status_code, 400)
        for code in ('12345', '1234567', 'abcdef', ' 123456', '١٢٣٤٥٦'):
            with self.subTest(code=code):
                response = self.post('verify-code', {'email': self.email, 'code': code})
                self.assertEqual(response.status_code, 400)
        self.assertFalse(PendingEmailVerification.objects.exists())

    def test_ip_throttle_limits_requests_across_different_emails(self):
        for _ in range(10):
            # Invalid input consumes the same IP budget without sending email.
            self.assertEqual(self.post('request-code', {'email': 'invalid'}).status_code, 400)
        response = self.post('request-code', {'email': self.email})
        self.assertEqual(response.status_code, 429)
        self.assertIn('Retry-After', response)
        self.assertFalse(PendingEmailVerification.objects.exists())

    def test_pending_email_normalization_and_database_case_uniqueness(self):
        self.request_code(' New.Student@EXAMPLE.COM ')
        self.assertEqual(PendingEmailVerification.objects.get().email, self.email)
        now = timezone.now()
        with self.assertRaises(IntegrityError), transaction.atomic():
            PendingEmailVerification.objects.bulk_create([
                PendingEmailVerification(email=self.email.upper(), expires_at=now, resend_after=now)
            ])
