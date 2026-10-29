"""Thesis case I06: actual assertions moved from test.fixtures.integration."""
from test.thesis_verification.shared.extra.test_integration import *  # noqa: F401,F403
from test.thesis_verification.shared.extra.test_integration import RestartPersistenceTests as _RestartPersistenceTestsFixture


class RestartPersistenceTests(_RestartPersistenceTestsFixture):
    def test_configuration_survives_stopping_and_restarting_django_server(self):
        """Two actual WSGI processes read committed settings through the real HTTP API."""
        from qa.models import GenerationModelChange
        admin = get_user_model().objects.create_user('restart39@example.invalid', is_staff=True)
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(admin)
        token = client.get('/api/auth/csrf/').json()['csrfToken']
        path = '/api/qa/admin/model-configuration/'
        response = client.patch(path, {'tier_1_model_id': 'gpt-6-sol',
                                      'tier_2_model_id': 'gpt-5.4-mini', 'confirm': True},
                                format='json', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(GenerationModelChange.objects.count(), 2)
        child_env = dict(os.environ, DB_NAME=connection.settings_dict['NAME'])
        self.assertEqual(child_env['DB_NAME'], 'test_verify39_seed')
        with socket.socket() as reservation:
            reservation.bind(('127.0.0.1', 0))
            port = reservation.getsockname()[1]
        cookie = client.cookies['sessionid'].value
        seen = []
        for _ in range(2):
            process = subprocess.Popen([sys.executable, str(Path('/app/manage.py')),
                'runserver', f'127.0.0.1:{port}', '--noreload', '--settings=test.helpers.settings'],
                env=child_env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                deadline = time.monotonic() + 20
                while True:
                    try:
                        request = Request(f'http://127.0.0.1:{port}{path}', headers={'Cookie': f'sessionid={cookie}'})
                        with urlopen(request, timeout=1) as result:
                            self.assertEqual(result.status, 200)
                            payload = json.load(result)
                        seen.append((payload['tier_1_model_id'], payload['tier_2_model_id']))
                        break
                    except URLError:
                        if process.poll() is not None or time.monotonic() >= deadline:
                            self.fail('Disposable Django server did not become ready.')
                        time.sleep(0.1)  # Readiness polling, not an assumed processing delay.
            finally:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
        self.assertEqual(seen, [('gpt-6-sol', 'gpt-5.4-mini')] * 2)
        self.assertEqual(GenerationModelChange.objects.count(), 2)
