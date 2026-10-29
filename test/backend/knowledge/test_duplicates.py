"""Additional regression assertions; thesis methods were permanently moved."""
from test.thesis_verification.shared.knowledge.test_duplicates import *  # noqa: F401,F403
from test.thesis_verification.shared.knowledge.test_duplicates import BinaryHashTests as _BinaryHashTestsFixture
from test.thesis_verification.shared.knowledge.test_duplicates import DuplicateApiTests as _DuplicateApiTestsFixture
from test.thesis_verification.shared.knowledge.test_duplicates import LegacyHashMigrationTests as _LegacyHashMigrationTestsFixture


class BinaryHashTests(_BinaryHashTestsFixture):
    def test_hash_is_exact_bounded_and_rewinds(self):
        """Reject unbounded reads and compare the digest with the reference bytes."""
        data = PDF + b'x' * (HASH_READ_BYTES * 2 + 3)
        class BoundedStream(io.BytesIO):
            def read(self, size=-1):
                if not 0 < size <= HASH_READ_BYTES:
                    raise AssertionError('Unbounded hash read')
                return super().read(size)
        stream = BoundedStream(data)
        stream.seek(8)
        self.assertEqual(stream_sha256(stream), hashlib.sha256(data).hexdigest())
        self.assertEqual(stream.tell(), 0)

    def test_read_failure_still_rewinds(self):
        """A broken input cannot leave a partially consumed stream for another layer."""
        stream = io.BytesIO(PDF)
        with patch.object(stream, 'read', side_effect=OSError('synthetic read failure')):
            with self.assertRaises(OSError):
                stream_sha256(stream)
        self.assertEqual(stream.tell(), 0)


class DuplicateApiTests(_DuplicateApiTestsFixture):
    def test_different_bytes_same_and_different_names_allowed(self):
        """Filename equality never prevents different binary content."""
        for name, data in (('same.pdf', PDF), ('same.pdf', PDF + b'new'), ('other.pdf', PDF + b'other')):
            self.assertEqual(self.upload(name, data).status_code, 201)
        self.assertEqual(KnowledgeSource.objects.count(), 3)
        self.assertEqual(KnowledgeSource.objects.values('content_hash').distinct().count(), 3)

    def test_every_surviving_status_reserves_the_hash(self):
        """Pending deletion and failure are reservations, not permission to reupload."""
        source = KnowledgeSource.objects.get(pk=self.upload().json()['id'])
        for state in KnowledgeSource.Status.values:
            source.status = state; source.save(update_fields=['status'])
            self.assert_duplicate(self.upload('renamed.pdf'))

    def test_hard_deletion_releases_hash(self):
        """Normal expired cleanup releases identity only after the source/file disappear."""
        source = KnowledgeSource.objects.get(pk=self.upload().json()['id'])
        deletion.request_deletion(self.admin, source.pk)
        requested = timezone.now() - timedelta(minutes=3)
        KnowledgeSource.objects.filter(pk=source.pk).update(deletion_requested_at=requested, delete_after=requested + deletion.UNDO_WINDOW)
        self.assertEqual(deletion.process_due_deletions().deleted, 1)
        self.assertEqual(self.upload().status_code, 201)

    def test_hash_is_private_and_client_cannot_supply_it(self):
        """A digest is calculated from bytes and excluded from all public source fields."""
        self.assertEqual(self.upload(content_hash='a' * 64).status_code, 400)
        response = self.upload()
        source = KnowledgeSource.objects.get(pk=response.json()['id'])
        self.assertEqual(source.content_hash, hashlib.sha256(PDF).hexdigest())
        self.assertNotIn('content_hash', response.json())
        self.assertNotIn('content_hash', self.client.get(f'/api/knowledge/sources/{source.pk}/').json())

    def test_failed_retry_keeps_identity(self):
        """Retry requeues the original source without clearing its hash reservation."""
        source = KnowledgeSource.objects.get(pk=self.upload().json()['id'])
        source.status = 'FAILED'; source.save(update_fields=['status'])
        token = self.client.get('/api/auth/csrf/').json()['csrfToken']
        response = self.client.post(f'/api/knowledge/sources/{source.pk}/retry/', {}, format='json', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 202)
        source.refresh_from_db(); self.assertEqual(source.content_hash, hashlib.sha256(PDF).hexdigest())
        self.assert_duplicate(self.upload())

    def test_unique_violation_race_maps_only_expected_constraint(self):
        """An existence-check miss is still a controlled duplicate before file storage."""
        self.upload()
        storage = KnowledgeSource._meta.get_field('file').storage
        with patch('knowledge.services.binary_already_registered', return_value=False), patch.object(storage, 'save') as save:
            self.assert_duplicate(self.upload())
        save.assert_not_called()

    def test_unrelated_integrity_error_is_not_duplicate(self):
        """Only the named hash constraint becomes DUPLICATE_SOURCE."""
        error = IntegrityError('private database detail')
        error.__cause__ = Exception()
        error.__cause__.diag = SimpleNamespace(constraint_name='unrelated_constraint')
        with patch.object(KnowledgeSource, 'save', side_effect=error), self.assertLogs('knowledge.views', level='WARNING'):
            response = self.upload()
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('DUPLICATE_SOURCE', response.content.decode())
        self.assertNotIn('private database', response.content.decode())
        self.assertFalse(KnowledgeSource.objects.exists())
        self.assertFalse(any(p.is_file() for p in Path(settings.MEDIA_ROOT).rglob('*')))

    def test_storage_failure_rolls_back_reserved_hash(self):
        """A failed storage attempt leaves no reservation that blocks a later retry."""
        storage = KnowledgeSource._meta.get_field('file').storage
        with patch.object(storage, 'save', side_effect=OSError('synthetic storage failure')), self.assertLogs('knowledge.views', level='WARNING'):
            self.assertEqual(self.upload().status_code, 503)
        self.assertFalse(KnowledgeSource.objects.exists())
        self.assertEqual(self.upload().status_code, 201)

    def test_legacy_null_copy_still_blocks_when_canonical_is_gone(self):
        """Unhashed legacy bytes remain reserved without modifying that legacy row."""
        source = KnowledgeSource.objects.get(pk=self.upload().json()['id'])
        KnowledgeSource.objects.filter(pk=source.pk).update(content_hash=None)
        self.assert_duplicate(self.upload('another-name.pdf'))
        source.refresh_from_db(); self.assertIsNone(source.content_hash)

    def test_websites_remain_repeatable_with_null_hash(self):
        """URL duplicates are outside the file identity policy."""
        for _ in range(2):
            token = self.client.get('/api/auth/csrf/').json()['csrfToken']
            response = self.client.post('/api/knowledge/sources/website/', {'source_url': 'https://example.com/scala'}, format='json', HTTP_X_CSRFTOKEN=token)
            self.assertEqual(response.status_code, 201)
        self.assertEqual(KnowledgeSource.objects.filter(content_hash__isnull=True).count(), 2)


class LegacyHashMigrationTests(_LegacyHashMigrationTestsFixture):
    def test_staged_migration_preserves_duplicates_and_prefers_citation_relationship(self):
        """Backfill one oldest indexed copy unless a cited copy is safer to retain."""
        parent = Path(settings.BASE_DIR) / 'media'; parent.mkdir(exist_ok=True)
        with TemporaryDirectory(prefix='duplicate-migration-', dir=parent) as directory, override_settings(MEDIA_ROOT=directory):
            old = [('knowledge', '0004_ingestion_queue')]
            latest = [('knowledge', '0007_source_binary_hash_constraints')]
            executor = MigrationExecutor(connection); executor.migrate(old)
            try:
                historical = executor.loader.project_state(old + [('chat', '0002_citation_chunk')]).apps
                Source = historical.get_model('knowledge', 'KnowledgeSource')
                # Other apps remain at their current schema during this isolated
                # knowledge rollback; use their current models for fixture inserts.
                User = get_user_model()
                Conversation = apps.get_model('chat', 'Conversation')
                Message = apps.get_model('chat', 'Message')
                Citation = apps.get_model('chat', 'Citation')
                from django.core.files.base import ContentFile
                copies = []
                for i in range(4):
                    source = Source(title=f'legacy-{i}', source_type='PDF', status='INDEXED')
                    source.file.save(f'legacy-{i}.pdf', ContentFile(PDF), save=True)
                    copies.append(source)
                # A separate duplicate group tests the documented oldest rule.
                oldest = Source(title='oldest', source_type='PDF', status='INDEXED')
                oldest.file.save('oldest.pdf', ContentFile(PDF + b'other'), save=True)
                newer = Source(title='newer', source_type='PDF', status='FAILED')
                newer.file.save('newer.pdf', ContentFile(PDF + b'other'), save=True)
                unavailable = Source.objects.create(title='missing', source_type='PDF', file='knowledge_sources/missing.pdf')
                user = User.objects.create(email='migration@example.com', password='!')
                chat = Conversation.objects.create(owner=user, title_ciphertext=b'synthetic-encrypted-fixture')
                message = Message.objects.create(conversation=chat, sequence=0, role='ASSISTANT', tier='TIER_1', content_ciphertext=b'synthetic-encrypted-fixture')
                citation = Citation.objects.create(message=message, source_id=copies[1].pk, source_identifier_snapshot=copies[1].pk, source_title_snapshot='legacy-1', source_type_snapshot='PDF', position=1)
                executor = MigrationExecutor(connection); executor.migrate(latest)
                hashes = dict(KnowledgeSource.objects.values_list('pk', 'content_hash'))
                self.assertEqual(hashes[copies[1].pk], hashlib.sha256(PDF).hexdigest())
                for row in [copies[0], copies[2], copies[3], newer, unavailable]:
                    self.assertIsNone(hashes[row.pk])
                self.assertEqual(hashes[oldest.pk], hashlib.sha256(PDF + b'other').hexdigest())
                self.assertEqual(KnowledgeSource.objects.count(), 7)
                self.assertEqual(Citation.objects.get(pk=citation.pk).source_id, copies[1].pk)
                self.assertEqual(len([p for p in Path(directory).rglob('*') if p.is_file()]), 6)
                with self.assertRaises(IntegrityError), transaction.atomic():
                    KnowledgeSource.objects.create(title='race', source_type='PDF', file='knowledge_sources/unused.pdf', content_hash=hashlib.sha256(PDF).hexdigest())
            finally:
                MigrationExecutor(connection).migrate(latest)
