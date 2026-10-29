"""Test-only settings. The disposable Compose environment supplies every credential."""
import os
from pathlib import Path

if os.environ.get('VERIFY39_ISOLATED') != '1':
    raise RuntimeError('Use test/run_all.ps1 or test/run_all.sh; active application settings are forbidden.')
if os.environ.get('DB_HOST') != 'db' or os.environ.get('DB_NAME') not in {
        'verify39_seed', 'test_verify39_seed', 'verify39_system'}:
    raise RuntimeError('Verification requires its own disposable Compose database.')

from config.settings import *  # noqa: F403,E402

MEDIA_ROOT = Path('/tmp/verify39-media')
MAILERS = {'default': {'BACKEND': 'django.core.mail.backends.locmem.EmailBackend'}}
TEST_RUNNER = 'test.helpers.backend_runner.EvidenceRunner'
PASSWORD_HASHERS = ['django.contrib.auth.hashers.PBKDF2PasswordHasher']

if os.environ.get('VERIFY39_LIVE') == 'approved':
    INSTALLED_APPS = [*INSTALLED_APPS, 'test.helpers.apps.VerificationConfig']
    MIDDLEWARE = [*MIDDLEWARE, 'test.helpers.live_budget.BudgetMiddleware']
