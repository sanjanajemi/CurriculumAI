"""Run the unchanged verification suites inside one toolchain container.

Compose supplies a separate tmpfs PostgreSQL service. No Docker socket, host Python,
Node.js, browser, Git checkout or normal application volumes are needed at runtime.
"""
import argparse
import base64
from datetime import datetime, timezone
from http.client import HTTPException
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import threading
import time
from urllib.error import URLError
from urllib.request import urlopen
import uuid

from test.helpers.run_suite import CATEGORIES, ROOT, SPEC, THESIS, Run, clean_environment, json_write, source_identity


class DockerRun(Run):
    def __init__(self, options):
        if os.environ.get('VERIFY39_DOCKER_ONLY') != '1' or str(ROOT) != '/workspace':
            raise RuntimeError('This entry point is only for the isolated Docker verifier.')
        if (os.environ.get('DB_HOST'), os.environ.get('DB_NAME'), os.environ.get('DB_USER')) != ('db', 'verify39_seed', 'verify39'):
            raise RuntimeError('Refusing a non-verification database.')
        if Path('/var/run/docker.sock').exists():
            raise RuntimeError('The verifier must not have access to the Docker engine socket.')
        self.options = options
        self.cases = json.loads((THESIS / 'cases.json').read_text(encoding='utf-8'))
        assert len(self.cases) == 39 and len({c['id'] for c in self.cases}) == 39
        self.id = os.environ.get('VERIFY39_DOCKER_RUN_ID') or ('docker-thesis-' + datetime.now(timezone.utc).strftime('%Y%m%dt%H%M%Sz-') + uuid.uuid4().hex[:6])
        if not self.id.startswith('docker-thesis-') or any(c not in 'abcdefghijklmnopqrstuvwxyz0123456789-' for c in self.id):
            raise RuntimeError('Invalid verification run ID.')
        self.directory = SPEC / 'reports' / self.id
        self.logs, self.results, self.screenshots = [self.directory / n for n in ('logs', 'results', 'screenshots')]
        for path in (self.logs, self.results, self.screenshots):
            path.mkdir(parents=True, exist_ok=False)
        self.started = datetime.now(timezone.utc).isoformat()
        self.steps = []
        self.records = {c['id']: {'status': 'NOT_EXECUTED', 'actual': 'Outside this invocation.'} for c in self.cases}
        self.before = source_identity()
        self.provenance = json.loads((ROOT / 'source-provenance.json').read_text())
        self.revision = 'source-tree-sha256:' + self.provenance['fingerprint']
        self.git_before = self.git_status()
        self.env = {**clean_environment(),
            'PYTHONPATH': '/workspace:/workspace/backend', 'VERIFY39_ISOLATED': '1',
            'VERIFY39_RESULTS': str(self.results), 'DJANGO_SETTINGS_MODULE': 'test.helpers.settings',
            'DJANGO_SECRET_KEY': secrets.token_urlsafe(48),
            'CHAT_ENCRYPTION_KEY': base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(),
            'DJANGO_DEBUG': 'True', 'DJANGO_ALLOWED_HOSTS': 'testserver,localhost,127.0.0.1',
            'DB_HOST': 'db', 'DB_PORT': '5432', 'DB_NAME': 'verify39_seed',
            'DB_USER': 'verify39', 'DB_PASSWORD': 'synthetic-disposable-only',
            'OPENAI_API_KEY': '', 'OPENAI_CHAT_MODEL': 'gpt-6-luna',
            'EMBEDDING_MODEL': 'text-embedding-3-small', 'DEFAULT_FROM_EMAIL': 'verification@example.invalid',
            'PASSWORD_RESET_CONFIRM_URL': 'http://127.0.0.1:18639/reset-password',
            'HOME': '/tmp', 'XDG_CACHE_HOME': '/tmp/cache'}
        self.runtime = {}
        self.prepared = False
        self.project_started = self.live_executed = self.live_services_started = False
        self.system_media = None
        self.processes = []

    def git_status(self):
        return 'Git is not copied into the image; exact build-source hashes identify this execution.'

    def matrix_path(self):
        return self.directory / 'TEST_CASE_MATRIX.md'

    def manage(self, arguments):
        return [sys.executable, ROOT / 'backend/manage.py', *arguments, '--settings=test.helpers.settings']

    def backend_command(self, labels):
        return self.manage(['test', *labels, '--noinput', '--verbosity=2'])

    def prepare_backend(self):
        if self.prepared:
            return
        import psycopg
        with psycopg.connect(host='db', dbname='verify39_seed', user='verify39', password='synthetic-disposable-only') as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT version(), (SELECT extversion FROM pg_extension WHERE extname='vector')")
                row = cursor.fetchone()
                if not row[1]:
                    raise RuntimeError('The disposable database lacks pgvector.')
                (self.logs / 'database-version.log').write_text(str(row))
        self.step('python-version', [sys.executable, '--version'])
        self.step('node-version', ['node', '--version'])
        self.step('python-dependencies', [sys.executable, '-m', 'pip', 'freeze'])
        self.step('thesis-layout-integrity', [sys.executable, '-m', 'test.helpers.check_thesis_layout'])
        self.prepared = True

    def checks(self):
        self.prepare_backend()
        self.step('frontend-eslint', ['node', ROOT / 'frontend/node_modules/eslint/bin/eslint.js', '.'], cwd=ROOT / 'frontend')
        self.step('all-test-javascript-eslint', ['node', SPEC / 'helpers/lint_frontend.mjs'])
        # Keep the image immutable; output and Vite's config loader use temporary storage.
        self.step('frontend-build', ['node', ROOT / 'frontend/node_modules/vite/bin/vite.js', 'build',
            '--configLoader', 'runner', '--outDir', '/tmp/thesis-production-build'], cwd=ROOT / 'frontend')
        for name, arguments in [('django-check', ['check']), ('migration-drift', ['makemigrations', '--check', '--dry-run'])]:
            self.step(name, self.manage(arguments))

    def start_process(self, name, command, env):
        output = (self.logs / (name + '.log')).open('w', encoding='utf-8')
        process = subprocess.Popen([str(x) for x in command], cwd=ROOT / 'backend',
            env={**self.env, **env}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding='utf-8', errors='replace')
        def collect():
            try:
                for line in process.stdout:
                    for key in ('OPENAI_API_KEY', 'VERIFY39_SYSTEM_PASSWORD'):
                        if env.get(key):
                            line = line.replace(env[key], '[REDACTED]')
                    output.write(line)
                    output.flush()
            finally:
                output.close()
        thread = threading.Thread(target=collect, daemon=True)
        thread.start()
        self.processes.append((process, thread))

    @staticmethod
    def port():
        with socket.socket() as reservation:
            reservation.bind(('127.0.0.1', 0))
            return reservation.getsockname()[1]

    @staticmethod
    def ready(url):
        deadline = time.monotonic() + 60
        while True:
            try:
                with urlopen(url, timeout=2) as response:
                    if response.status == 200:
                        return
            except (URLError, HTTPException, ConnectionError, TimeoutError):
                pass
            if time.monotonic() > deadline:
                raise RuntimeError('An isolated system process did not become ready.')
            time.sleep(0.2)

    def system(self, selected):
        if os.environ.get('VERIFY39_DOCKER_LIVE') != 'approved' or not self.options.approve_live:
            raise RuntimeError('Live requests require the separate opt-in Compose file and --approve-live.')
        key, model = os.environ.get('OPENAI_API_KEY'), os.environ.get('OPENAI_CHAT_MODEL')
        if not key or not model:
            raise RuntimeError('Explicit private provider configuration is missing.')
        self.prepare_backend()
        import psycopg
        # Never drop or reuse an existing database. A fresh Compose project owns this server.
        with psycopg.connect(host='db', dbname='verify39_seed', user='verify39', password='synthetic-disposable-only', autocommit=True) as connection:
            connection.execute('CREATE DATABASE verify39_system TEMPLATE template1')
        api_port, front_port = self.port(), self.port()
        url = f'http://127.0.0.1:{front_port}'
        password = secrets.token_urlsafe(24)
        live = {'DB_NAME': 'verify39_system', 'VERIFY39_LIVE': 'approved',
            'OPENAI_API_KEY': key, 'OPENAI_CHAT_MODEL': model, 'VERIFY39_SYSTEM_PASSWORD': password,
            'CSRF_TRUSTED_ORIGINS': url, 'CORS_ALLOWED_ORIGINS': url}
        self.step('live-system-migrations', self.manage(['migrate', '--noinput']), env=live)
        for name, script in [('live-synthetic-fixtures', 'system_bootstrap.py'), ('live-budget-offline-preflight', 'budget_selfcheck.py')]:
            self.step(name, self.manage(['shell', '-c', f'from pathlib import Path; exec(Path("/workspace/test/helpers/{script}").read_text())']), env=live)
        self.start_process('live-api', self.manage(['runserver', f'127.0.0.1:{api_port}', '--noreload']), live)
        self.ready(f'http://127.0.0.1:{api_port}/api/auth/csrf/')
        self.start_process('live-worker', self.manage(['process_ingestion_queue', '--watch', '--poll-seconds', '1']), live)
        # Real production build/preview, with the existing frontend proxy and no API interception.
        self.step('live-frontend-build', ['node', ROOT / 'frontend/node_modules/vite/bin/vite.js', 'build',
            '--configLoader', 'runner', '--outDir', '/tmp/thesis-live-build'], cwd=ROOT / 'frontend')
        frontend = {'DEV_API_TARGET': f'http://127.0.0.1:{api_port}'}
        self.start_process('live-frontend', ['node', ROOT / 'frontend/node_modules/vite/bin/vite.js',
            'preview', '--config', ROOT / 'frontend/vite.config.js', '--configLoader', 'runner',
            '--host', '127.0.0.1', '--port', str(front_port), '--strictPort', '--outDir', '/tmp/thesis-live-build'], frontend)
        self.ready(url + '/api/auth/csrf/')
        if self.options.check_live_startup:
            json_write(self.results / 'offline-live-startup.json', {
                'api_ready': True, 'frontend_proxy_ready': True, 'worker_started': True,
                'synthetic_fixtures_created': True, 'budget_mock_transport_preflight': 'PASS',
                'provider_requests': 0, 'system_scenarios_executed': 0,
                'note': 'Startup plumbing only; no upload, question or real credentials supplied.'})
            print('Offline live-runtime startup PASS; no system questions or provider requests.', flush=True)
            return
        self.live_executed = True
        env = {'VERIFY39_LIVE': 'approved', 'VERIFY39_RESULTS': str(self.results),
            'VERIFY39_SYSTEM_URL': url, 'VERIFY39_SCREENSHOTS': str(self.screenshots),
            'VERIFY39_SYSTEM_PASSWORD': password, 'VERIFY39_SYSTEM_FIXTURES': str(self.results / 'system-fixtures')}
        try:
            self.step('live-system-browser', ['node', ROOT / 'frontend/node_modules/playwright/cli.js',
                'test', '--config', SPEC / 'playwright.config.mjs', '--grep', '(' + '|'.join(c['id'] for c in selected) + ') '], env=env)
        finally:
            report = self.results / 'system.json'
            if report.exists():
                def visit(suites):
                    for suite in suites:
                        for spec in suite.get('specs', []):
                            identifier = spec['title'].split(' ')[0]
                            if identifier not in {c['id'] for c in selected}:
                                continue
                            trials = [r for test in spec['tests'] for r in test['results']]
                            if trials:
                                status = 'NOT_EXECUTED' if all(r['status'] == 'skipped' for r in trials) else ('PASS' if all(r['status'] == 'passed' for r in trials) else 'FAIL')
                                self.records[identifier] = {'status': status, 'actual': spec['title'],
                                    'evidence': report.relative_to(ROOT).as_posix()}
                        visit(suite.get('suites', []))
                visit(json.loads(report.read_text())['suites'])

    def finish(self):
        for process, thread in reversed(self.processes):
            process.terminate()
            try:
                process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
            thread.join(timeout=5)
        ledger = Path('/tmp/verify39-media/provider-budget.json')
        if ledger.exists():
            (self.results / 'provider-usage.json').write_bytes(ledger.read_bytes())
        failed = super().finish()
        path = self.results / 'summary.json'
        summary = json.loads(path.read_text())
        summary.update({'git_revision': None, 'source_image_fingerprint': self.provenance['fingerprint'],
            'docker_only': True, 'host_requirements': 'Docker Engine and Compose only',
            'browser': 'Linux Chromium installed for the pinned Playwright package'})
        json_write(path, summary)
        for name in ('SUMMARY.md', 'TEST_CASE_MATRIX.md'):
            path = self.directory / name
            text = path.read_text().replace('revision:', 'image source fingerprint:')
            path.write_text(text)
        json_write(self.results / 'image-source-provenance.json', self.provenance)
        return failed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--category', choices=['all', 'backend', *CATEGORIES, 'browser', 'system', 'regression', 'checks'], default='all')
    parser.add_argument('--scope', choices=['thesis', 'all'], default='thesis')
    parser.add_argument('--case', default='')
    parser.add_argument('--approve-live', action='store_true')
    parser.add_argument('--check-live-startup', action='store_true',
                        help='Offline startup/SDK-mock check only; no system questions or actual credentials')
    options = parser.parse_args()
    if options.check_live_startup:
        options.category, options.approve_live = 'system', True
        os.environ.update({'VERIFY39_DOCKER_LIVE': 'approved',
            'OPENAI_API_KEY': 'synthetic-offline-startup-not-a-real-key', 'OPENAI_CHAT_MODEL': 'gpt-6-luna'})
    run = DockerRun(options)
    selected = [c for c in run.cases if not options.case or c['id'] == options.case]
    if not selected:
        parser.error('Unknown case ID.')
    errors = []
    for case in selected:
        if case['category'] == 'system_test' and options.category in {'all', 'system'}:
            run.records[case['id']] = {'status': 'BLOCKED', 'actual': 'Live OpenAI execution requires explicit opt-in; no request made.'}
    backend = [c for c in selected if c['checks'] and (options.category in {'all', 'backend'} or CATEGORIES.get(options.category) == c['category'] or options.case)]
    browser = [c for c in selected if c['category'] == 'browser_test' and (options.category in {'all', 'browser'} or options.case)]
    system = [c for c in selected if c['category'] == 'system_test' and (options.category in {'all', 'system'} or options.case)]
    actions = ([lambda: run.backend(backend)] if backend else []) + ([lambda: run.browser(browser)] if browser else [])
    if options.category == 'regression' or options.category == 'all' and options.scope == 'all':
        actions.append(run.regress)
    if options.category in {'all', 'checks'}:
        actions.append(run.checks)
    if system and options.approve_live:
        actions.append(lambda: run.system(system))
    try:
        for action in actions:
            try:
                action()
            except (RuntimeError, OSError) as error:
                errors.append(str(error))
                print(str(error), flush=True)
    finally:
        failed = run.finish()
    return 1 if errors or failed else 0


if __name__ == '__main__':
    sys.exit(main())
