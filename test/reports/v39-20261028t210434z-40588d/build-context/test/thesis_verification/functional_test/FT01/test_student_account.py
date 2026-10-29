"""Thesis case FT01: actual assertions moved from test.backend.accounts.test_student_account."""
from test.thesis_verification.shared.accounts.test_student_account import *  # noqa: F401,F403
from test.thesis_verification.shared.accounts.test_student_account import StudentAccountTests as _StudentAccountTestsFixture


class StudentAccountTests(_StudentAccountTestsFixture):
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
