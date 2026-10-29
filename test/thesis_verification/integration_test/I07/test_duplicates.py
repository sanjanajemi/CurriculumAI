"""Thesis case I07: actual assertions moved from test.backend.knowledge.test_duplicates."""
from test.thesis_verification.shared.knowledge.test_duplicates import *  # noqa: F401,F403
from test.thesis_verification.shared.knowledge.test_duplicates import DuplicateConcurrencyTests as _DuplicateConcurrencyTestsFixture


class DuplicateConcurrencyTests(_DuplicateConcurrencyTestsFixture):
    #Final — Chapter 5 §5.3: concurrent binary-duplicate reservation permits one upload
    def test_two_simultaneous_uploads_only_one_stored_and_queued(self):
        """Force both existence checks to miss; uniqueness admits exactly one upload."""
        parent = Path(settings.BASE_DIR) / 'media'; parent.mkdir(exist_ok=True)
        admins = [get_user_model().objects.create_superuser(f'race-{i}@example.com') for i in range(2)]
        barrier = Barrier(2)
        def miss(*args):
            barrier.wait(timeout=15)
            return False
        def submit(pk):
            try:
                client = APIClient(); client.force_login(get_user_model().objects.get(pk=pk))
                response = client.post('/api/knowledge/sources/upload/', {'file': SimpleUploadedFile('race.pdf', PDF)}, format='multipart')
                return response.status_code, response.json()
            finally:
                connections['default'].close()
        with TemporaryDirectory(prefix='duplicate-race-', dir=parent) as directory, override_settings(MEDIA_ROOT=directory):
            with patch('knowledge.services.binary_already_registered', side_effect=miss), ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(submit, [a.pk for a in admins]))
            self.assertEqual(sorted(r[0] for r in results), [201, 409])
            self.assertEqual(next(r[1]['code'] for r in results if r[0] == 409), 'DUPLICATE_SOURCE')
            self.assertEqual(KnowledgeSource.objects.count(), 1)
            self.assertEqual(KnowledgeSource.objects.get().status, 'QUEUED')
            self.assertEqual(DocumentChunk.objects.count(), 0)
            self.assertEqual(len([p for p in Path(directory).rglob('*') if p.is_file()]), 1)
