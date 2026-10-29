"""Thesis case FT01: actual assertions moved from test.backend.accounts.test_account_management."""
from test.thesis_verification.shared.accounts.test_account_management import *  # noqa: F401,F403
from test.thesis_verification.shared.accounts.test_account_management import PasswordRecoveryTests as _PasswordRecoveryTestsFixture


class PasswordRecoveryTests(_PasswordRecoveryTestsFixture):
    def test_request_reset_then_new_password_login_and_token_replay_rejected(self):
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
