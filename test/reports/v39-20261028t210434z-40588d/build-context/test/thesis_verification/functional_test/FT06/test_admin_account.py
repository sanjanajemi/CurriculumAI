"""Thesis case FT06: actual assertions moved from test.backend.accounts.test_admin_account."""
from test.thesis_verification.shared.accounts.test_admin_account import *  # noqa: F401,F403
from test.thesis_verification.shared.accounts.test_admin_account import AdminAccountSecurityTests as _AdminAccountSecurityTestsFixture


class AdminAccountSecurityTests(_AdminAccountSecurityTestsFixture):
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
