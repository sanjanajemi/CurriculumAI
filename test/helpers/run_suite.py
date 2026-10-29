"""Cross-platform, standard-library orchestrator for isolated selected verification.

No root .env is read. Runtime secrets are ephemeral and never written to evidence.
The ordinary Compose project, services, named volumes and database are never used.
"""
import argparse
import base64
from collections import Counter
from datetime import datetime, timezone
import hashlib
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import uuid
from urllib.error import URLError
from urllib.request import urlopen
import time
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
SPEC = ROOT / 'test'
THESIS = SPEC / 'thesis_verification'
CATEGORIES = {'unit': 'unit_test', 'integration': 'integration_test',
              'functional': 'functional_test', 'edge': 'edge_case_test'}


def clean_environment():
    allowed = {'PATH', 'SystemRoot', 'WINDIR', 'TEMP', 'TMP', 'USERPROFILE', 'HOME',
               'LOCALAPPDATA', 'APPDATA', 'PROGRAMDATA', 'ProgramFiles', 'ProgramFiles(x86)',
               'ProgramW6432', 'ComSpec', 'PATHEXT', 'DOCKER_HOST', 'DOCKER_CONTEXT',
               'DOCKER_CONFIG', 'PLAYWRIGHT_BROWSERS_PATH'}
    return {**{key: value for key, value in os.environ.items() if key.upper() in {name.upper() for name in allowed}},
            'PYTHONDONTWRITEBYTECODE': '1', 'PYTHON_DOTENV_DISABLED': '1', 'NO_COLOR': '1',
            'VITE_API_BASE_URL': ''}


def json_write(path, value):
    path.write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')


def source_identity():
    files = {}
    for directory in ('backend', 'frontend', 'test'):
        for current, dirs, names in os.walk(ROOT / directory):
            dirs[:] = [d for d in dirs if d not in {'node_modules', 'media', 'dist', '.tmp',
                '__pycache__', '.git', 'reports', 'test-results', 'playwright-report', '.verification-cache'}]
            for name in names:
                path = Path(current) / name
                if name.startswith('.env') or path.suffix in {'.pyc', '.log', '.zip'}:
                    continue
                files[path.relative_to(ROOT).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return files


class Run:
    def __init__(self, options):
        self.options = options
        self.cases = json.loads((THESIS / 'cases.json').read_text(encoding='utf-8'))
        assert len(self.cases) == 39 and len({c['id'] for c in self.cases}) == 39
        self.id = 'v39-' + datetime.now(timezone.utc).strftime('%Y%m%dt%H%M%Sz-') + uuid.uuid4().hex[:6]
        self.directory = SPEC / 'reports' / self.id
        self.logs = self.directory / 'logs'
        self.results = self.directory / 'results'
        self.screenshots = self.directory / 'screenshots'
        for folder in (self.logs, self.results, self.screenshots):
            folder.mkdir(parents=True)
        self.env = clean_environment()
        self.steps = []
        self.records = {case['id']: {'status': 'NOT_EXECUTED', 'actual': 'Outside this invocation.'} for case in self.cases}
        self.before = source_identity()
        self.revision = subprocess.check_output(['git', '-C', str(ROOT), 'rev-parse', 'HEAD'], text=True).strip()
        self.git_before = subprocess.check_output(['git', '-C', str(ROOT), 'status', '--porcelain=v1'], text=True)
        self.started = datetime.now(timezone.utc).isoformat()
        self.project_started = False
        self.live_executed = False
        self.live_services_started = False
        self.system_media = None
        self.compose = ['docker', 'compose', '--project-directory', str(SPEC),
                        '--env-file', str(SPEC / 'fixtures' / 'empty.env'),
                        '-f', str(SPEC / 'compose.verify.yaml'), '-p', self.id]

    def step(self, name, command, cwd=ROOT, env=None):
        print(f'[{self.id}] {name}', flush=True)
        start = datetime.now(timezone.utc).isoformat()
        try:
            completed = subprocess.run([str(x) for x in command], cwd=cwd,
                env={**self.env, **(env or {})}, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace')
            output, code = completed.stdout, completed.returncode
        except OSError as error:
            output, code = f'{type(error).__name__}: {error}', 127
        # Live credentials, if separately authorised, must never enter logs.
        for key in ('VERIFY39_OPENAI_API_KEY', 'VERIFY39_SYSTEM_PASSWORD'):
            secret = (env or {}).get(key)
            if secret:
                output = output.replace(secret, '[REDACTED]')
        destination = self.logs / f'{name}.log'
        destination.write_text(output, encoding='utf-8')
        self.steps.append({'name': name, 'command': [str(x) for x in command],
            'cwd': str(cwd), 'started_utc': start, 'finished_utc': datetime.now(timezone.utc).isoformat(),
            'exit_code': code, 'log': str(destination.relative_to(ROOT))})
        print(f'  exit={code}; {destination.relative_to(ROOT)}', flush=True)
        if code:
            print(output[-3500:], flush=True)
            raise RuntimeError(f'{name} failed (exit {code}); see retained log.')
        return output

    def prepare_backend(self):
        if self.project_started:
            return
        self.step('docker-readiness', ['docker', 'info', '--format', '{{.ServerVersion}}'])
        context = self.directory / 'build-context'
        shutil.copytree(ROOT / 'backend', context / 'backend', ignore=shutil.ignore_patterns(
            'media', '__pycache__', '*.pyc', '.env', '.env.*', '*.log'))
        shutil.copytree(SPEC, context / 'test', ignore=shutil.ignore_patterns('reports', '__pycache__', '*.pyc'))
        self.runtime = {
            'VERIFY39_RUN_ID': self.id, 'VERIFY39_CONTEXT': context.as_posix(),
            'VERIFY39_RESULT_DIR': self.results.as_posix(),
            'VERIFY39_CHAT_KEY': base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(),
        }
        self.step('compose-check', self.compose + ['config', '--quiet'], env=self.runtime)
        self.step('build-isolated-backend', self.compose + ['build', 'tests'], env=self.runtime)
        self.project_started = True
        self.step('start-disposable-db', self.compose + ['up', '-d', '--wait', '--wait-timeout', '120', 'db'], env=self.runtime)
        self.step('database-version', self.compose + ['exec', '-T', 'db', 'psql', '-U', 'verify39',
            '-d', 'template1', '-Atc', "SELECT version(); SELECT extversion FROM pg_extension WHERE extname='vector';"], env=self.runtime)
        self.step('python-version', self.compose + ['run', '--rm', '--no-deps', 'tests', 'python', '--version'], env=self.runtime)

    def backend(self, selected):
        try:
            self.prepare_backend()
            # Module names are stable by category, not parsed from the numeric identifier.
            groups = {'unit_test': 'UnitCases', 'integration_test': 'IntegrationCases',
                      'functional_test': 'FunctionalCases', 'edge_case_test': 'EdgeCases'}
            labels = [f"test.helpers.selection.{groups[c['category']]}.test_{c['id']}" for c in selected]
            try:
                self.step('selected-backend', self.compose + ['run', '--rm', '--no-deps', 'tests',
                    'python', 'manage.py', 'test', *labels, '--settings=test.helpers.settings',
                    '--noinput', '--verbosity=2'], env=self.runtime)
            finally:
                path = self.results / 'backend-cases.jsonl'
                if path.exists():
                    for line in path.read_text(encoding='utf-8').splitlines():
                        record = json.loads(line)
                        self.records[record['id']] = {**record,
                            'actual': f"{record['checks_executed']} real regression checks executed; {record['status']}.",
                            'evidence': path.relative_to(ROOT).as_posix()}
        except RuntimeError as error:
            for case in selected:
                if self.records[case['id']]['status'] == 'NOT_EXECUTED':
                    self.records[case['id']] = {'status': 'BLOCKED', 'actual': str(error)}
            raise

    def browser(self, selected, regression=False):
        node = shutil.which('node')
        cli = ROOT / 'frontend' / 'node_modules' / 'playwright' / 'cli.js'
        if not node or not cli.exists():
            raise RuntimeError('Install the frontend lockfile dependencies before running browser checks.')
        # Bind port 0 to select an available port without reusing a developer server.
        with socket.socket() as reservation:
            reservation.bind(('127.0.0.1', 0))
            port = reservation.getsockname()[1]
        env = {'VERIFY39_PORT': str(port), 'VERIFY39_RESULTS': str(self.results),
               'VERIFY39_SCREENSHOTS': str(self.screenshots),
               'VERIFY39_VITE_CACHE': str(self.directory / 'vite-cache')}
        if regression:
            env['VERIFY39_REGRESSION_BROWSER'] = '1'
        command = [node, cli, 'test', '--config', SPEC / 'playwright.config.mjs']
        if selected:
            command += ['--grep', '(' + '|'.join(case['id'] for case in selected) + ') ']
        try:
            self.step('existing-browser-regression' if regression else 'selected-browser', command,
                      cwd=self.directory, env=env)
        finally:
            path = self.results / ('regression-browser.json' if regression else 'browser.json')
            if path.exists():
                report = json.loads(path.read_text(encoding='utf-8'))
                def visit(suites):
                    for suite in suites:
                        for spec in suite.get('specs', []):
                            match = re.match(r'^(B\d{2}) ', spec['title'])
                            if not match:
                                continue
                            trials = [result for test in spec['tests'] for result in test['results']]
                            if not trials:
                                continue
                            status = 'PASS' if all(r['status'] == 'passed' for r in trials) else 'FAIL'
                            self.records[match[1]] = {'status': status, 'actual': spec['title'],
                                'seconds': sum(r.get('duration', 0) for r in trials) / 1000,
                                'evidence': path.relative_to(ROOT).as_posix()}
                        visit(suite.get('suites', []))
                visit(report.get('suites', []))
            for case in selected:
                if self.records[case['id']]['status'] == 'NOT_EXECUTED':
                    self.records[case['id']] = {'status': 'BLOCKED', 'actual': 'Browser runner did not execute this case; see logs.'}

    def regress(self):
        self.prepare_backend()
        # Moved regression methods have one implementation in the thesis package.
        # Include those 81 methods with the remaining 699, preserving the original 780.
        # The two additional I01/I06 methods remain in selected-thesis verification.
        moved = sorted({check for case in self.cases for check in case['regression_checks']})
        self.step('existing-backend-regression', self.compose + ['run', '--rm', '--no-deps', 'tests',
            'python', 'manage.py', 'test', 'test.backend', *moved,
            '--settings=test.helpers.settings', '--noinput', '--verbosity=2'], env=self.runtime)
        node = shutil.which('node')
        units = sorted((SPEC / 'frontend' / 'unit').glob('*.test.js'))
        self.step('existing-frontend-unit', [node, '--test', *units], cwd=ROOT / 'frontend')
        self.browser([], regression=True)

    def system(self, selected):
        """Opt-in actual containers and provider; never called by an unapproved default run."""
        if not self.options.approve_live or not self.options.live_env_file:
            return
        supplied = Path(self.options.live_env_file).resolve()
        if not supplied.is_file():
            raise RuntimeError('The explicitly supplied private live environment file does not exist.')
        # Read only explicitly selected provider inputs; never import database or mail credentials.
        provider = {}
        for line in supplied.read_text(encoding='utf-8-sig').splitlines():
            key, separator, value = line.removeprefix('export ').partition('=')
            if separator and key.strip() in {'OPENAI_API_KEY', 'OPENAI_CHAT_MODEL'}:
                provider[key.strip()] = value.strip().strip('\"\'')
        if not all(provider.get(key) for key in ('OPENAI_API_KEY', 'OPENAI_CHAT_MODEL')):
            raise RuntimeError('The private file must explicitly supply OPENAI_API_KEY and OPENAI_CHAT_MODEL.')
        self.prepare_backend()
        front_context = self.directory / 'frontend-context'
        shutil.copytree(ROOT / 'frontend', front_context, ignore=shutil.ignore_patterns(
            'node_modules', 'dist', '.tmp', 'test-results', 'playwright-report', '.env', '.env.*', '*.log'))
        self.system_media = tempfile.TemporaryDirectory(prefix='curriculumai-verify39-system-')
        media = Path(self.system_media.name).resolve()
        if not media.is_relative_to(Path(tempfile.gettempdir()).resolve()):
            raise RuntimeError('Disposable system media escaped the temporary directory.')
        media.chmod(0o777)
        if self.options.resume_budget:
            prior = Path(self.options.resume_budget).resolve()
            if not prior.is_relative_to((SPEC / 'reports').resolve()):
                raise RuntimeError('Budget continuation requires an existing verification report ledger.')
            ledger = json.loads(prior.read_text())
            limits = {'document_embedding': 3, 'query_embedding': 4, 'tier_1': 6, 'tier_2': 3, 'qa_submission': 4}
            if set(ledger.get('limits', {})) != set(limits) or ledger.get('stopped') \
                    or any(ledger['limits'][key] > value for key, value in limits.items()) \
                    or any(not 0 <= ledger.get('counts', {}).get(key, -1) <= value for key, value in limits.items()):
                raise RuntimeError('Previous ledger is incompatible or its approved budget is exhausted.')
            ledger['limits'] = limits
            json_write(media / 'provider-budget.json', ledger)
            (media / 'provider-budget.json').chmod(0o666)
            shutil.copy2(prior, self.results / 'inherited-provider-budget.json')
        with socket.socket() as reservation:
            reservation.bind(('127.0.0.1', 0))
            port = reservation.getsockname()[1]
        self.runtime.update({
            'VERIFY39_OPENAI_API_KEY': provider['OPENAI_API_KEY'],
            'VERIFY39_GENERATION_MODEL': provider['OPENAI_CHAT_MODEL'],
            'VERIFY39_SYSTEM_PASSWORD': secrets.token_urlsafe(24),
            'VERIFY39_SYSTEM_MEDIA': media.as_posix(), 'VERIFY39_SYSTEM_PORT': str(port),
            'VERIFY39_FRONT_CONTEXT': front_context.as_posix(),
        })
        self.compose[-2:-2] = ['-f', str(SPEC / 'compose.system.yaml')]
        self.step('live-compose-check', self.compose + ['config', '--quiet'], env=self.runtime)
        self.step('create-disposable-system-db', self.compose + ['exec', '-T', 'db', 'psql',
            '-U', 'verify39', '-d', 'verify39_seed', '-v', 'ON_ERROR_STOP=1',
            '-c', 'CREATE DATABASE verify39_system TEMPLATE template1;'], env=self.runtime)
        self.step('live-frontend-build', self.compose + ['build', 'frontend'], env=self.runtime)
        self.step('live-system-migrations', self.compose + ['run', '--rm', '--no-deps', 'api',
            'python', 'manage.py', 'migrate', '--noinput', '--settings=test.helpers.settings'], env=self.runtime)
        self.step('live-system-synthetic-fixtures', self.compose + ['run', '--rm', '--no-deps', 'api',
            'python', 'manage.py', 'shell', '--settings=test.helpers.settings', '-c',
            'from pathlib import Path; exec(Path("/workspace/test/helpers/system_bootstrap.py").read_text())'], env=self.runtime)
        self.step('live-budget-preflight-zero-requests', self.compose + ['run', '--rm', '--no-deps', 'api',
            'python', 'manage.py', 'shell', '--settings=test.helpers.settings', '-c',
            'from pathlib import Path; exec(Path("/workspace/test/helpers/budget_selfcheck.py").read_text())'], env=self.runtime)
        self.step('start-live-isolated-services', self.compose + ['up', '-d', '--no-deps',
            'api', 'worker', 'frontend'], env=self.runtime)
        self.live_services_started = True
        url = f'http://127.0.0.1:{port}'
        deadline = time.monotonic() + 60
        readiness_error = 'No successful HTTP response'
        while True:
            try:
                with urlopen(url + '/api/auth/csrf/', timeout=2) as response:
                    if response.status == 200:
                        break
            except (URLError, HTTPException, ConnectionError, TimeoutError) as error:
                readiness_error = f'{type(error).__name__}; HTTP status={getattr(error, "code", None)}'
            if time.monotonic() > deadline:
                raise RuntimeError('The disposable system frontend/API did not become ready: ' + readiness_error)
            time.sleep(0.2)
        self.live_executed = True
        env = {'VERIFY39_LIVE': 'approved', 'VERIFY39_SYSTEM_URL': url,
               'VERIFY39_RESULTS': str(self.results), 'VERIFY39_SCREENSHOTS': str(self.screenshots),
               'VERIFY39_SYSTEM_PASSWORD': self.runtime['VERIFY39_SYSTEM_PASSWORD'],
               'VERIFY39_SYSTEM_FIXTURES': str(self.results / 'system-fixtures')}
        try:
            self.step('live-system-browser', [shutil.which('node'), ROOT / 'frontend/node_modules/playwright/cli.js',
                'test', '--config', SPEC / 'playwright.config.mjs', '--grep',
                '(' + '|'.join(case['id'] for case in selected) + ') '], env=env)
        finally:
            path = self.results / 'system.json'
            if path.exists():
                report = json.loads(path.read_text())
                def visit(suites):
                    for suite in suites:
                        for spec in suite.get('specs', []):
                            identifier = spec['title'].split(' ')[0]
                            if identifier not in self.records:
                                continue
                            trials = [r for test in spec['tests'] for r in test['results']]
                            if trials and all(r['status'] == 'skipped' for r in trials):
                                self.records[identifier] = {'status': 'NOT_EXECUTED',
                                    'actual': 'Not executed after the first live failure (fail-fast; no repeat).',
                                    'evidence': path.relative_to(ROOT).as_posix()}
                            elif trials:
                                self.records[identifier] = {
                                    'status': 'PASS' if all(r['status'] == 'passed' for r in trials) else 'FAIL',
                                    'actual': spec['title'] + ' (real isolated services and live provider)',
                                    'evidence': path.relative_to(ROOT).as_posix()}
                        visit(suite.get('suites', []))
                visit(report.get('suites', []))
            for case in selected:
                if self.records[case['id']]['status'] == 'BLOCKED':
                    self.records[case['id']] = {'status': 'NOT_EXECUTED',
                        'actual': 'Live execution stopped before this case (fail-fast); inspect system.json.'}
            self.step('live-safe-container-logs', self.compose + ['logs', '--no-color', 'api', 'worker'], env=self.runtime)
            ledger = media / 'provider-budget.json'
            if ledger.exists():
                shutil.copy2(ledger, self.results / 'provider-usage.json')

    def checks(self):
        node = shutil.which('node')
        self.step('node-version', [node, '--version'])
        self.step('frontend-eslint', [node, 'node_modules/eslint/bin/eslint.js', '.'], cwd=ROOT / 'frontend')
        self.step('relocated-tests-eslint', [node, 'frontend/node_modules/eslint/bin/eslint.js',
            '--config', 'test/frontend/eslint.config.mjs', 'test/frontend', 'test/thesis_verification'])
        self.step('frontend-build', [node, 'node_modules/vite/bin/vite.js', 'build'], cwd=ROOT / 'frontend')
        self.prepare_backend()
        combined = self.compose.copy()
        combined[-2:-2] = ['-f', str(SPEC / 'compose.system.yaml')]
        self.step('opt-in-system-compose-validation', combined + ['config', '--quiet'], env={**self.runtime,
            'VERIFY39_SYSTEM_PASSWORD': 'synthetic-configuration-check-only',
            'VERIFY39_OPENAI_API_KEY': 'not-a-live-key', 'VERIFY39_GENERATION_MODEL': 'gpt-6-luna',
            'VERIFY39_SYSTEM_PORT': '18640', 'VERIFY39_FRONT_CONTEXT': str(ROOT / 'frontend'),
            'VERIFY39_SYSTEM_MEDIA': str(self.directory)})
        for name, arguments in [('django-check', ['check']),
                                ('migration-drift', ['makemigrations', '--check', '--dry-run'])]:
            self.step(name, self.compose + ['run', '--rm', '--no-deps', 'tests',
                'python', 'manage.py', *arguments, '--settings=test.helpers.settings'], env=self.runtime)

    def finish(self):
        if self.live_services_started:
            try:
                self.step('system-runtime-diagnostics', self.compose + ['logs', '--no-color',
                    'api', 'worker', 'frontend'], env=self.runtime)
                self.step('system-runtime-status', self.compose + ['ps', '--all'], env=self.runtime)
            except RuntimeError:
                print('Could not collect isolated service diagnostics; review cleanup logs.')
        if self.project_started:
            try:
                # Only this run's unique project. Database uses tmpfs; no persistent volumes.
                self.step('cleanup-disposable-project', self.compose + ['down', '--remove-orphans'], env=self.runtime)
            except RuntimeError:
                print(f'Cleanup needs review for isolated project {self.id}. No application project was targeted.')
        if self.system_media:
            self.system_media.cleanup()
        after = source_identity()
        changed = [name for name in set(self.before) | set(after) if self.before.get(name) != after.get(name)]
        git_after = subprocess.check_output(['git', '-C', str(ROOT), 'status', '--porcelain=v1'], text=True)
        counts = Counter(r['status'] for r in self.records.values())
        summary = {'run_id': self.id, 'started_utc': self.started,
            'finished_utc': datetime.now(timezone.utc).isoformat(), 'git_revision': self.revision,
            'working_tree_before': self.git_before, 'working_tree_after': git_after,
            'source_sha256_before': self.before, 'source_sha256_after': after,
            'source_files_changed_during_execution': changed,
            'category': self.options.category,
            'scope': self.options.scope,
            'counts': {status: counts[status] for status in ('PASS','FAIL','SKIP','BLOCKED','NOT_EXECUTED')},
            'cases': [{**case, **{k: v for k, v in self.records[case['id']].items() if k != 'checks'},
                       'check_results': self.records[case['id']].get('checks', [])} for case in self.cases], 'steps': self.steps,
            'environment': {'database': 'disposable PostgreSQL 17 + pgvector, tmpfs',
                            'backend': 'Django test database + temporary media; AI mocked; mail locmem',
                            'browser': 'real React/Vite + intercepted synthetic API responses',
                            'live_provider_enabled': self.live_executed,
                            'live_provider_calls': 'See live service diagnostics; not inferred' if self.live_executed else 0}}
        json_write(self.results / 'summary.json', summary)
        root = ET.Element('testsuite', name='CurriculumAI selected scenarios', tests='39',
                          failures=str(counts['FAIL']), skipped=str(39-counts['PASS']-counts['FAIL']))
        for case in summary['cases']:
            element = ET.SubElement(root, 'testcase', name=case['id'] + ' ' + case['title'], classname=case['category'], time=str(case.get('seconds', 0)))
            if case['status'] == 'FAIL':
                ET.SubElement(element, 'failure', message=case['actual'])
            elif case['status'] != 'PASS':
                ET.SubElement(element, 'skipped', message=case['status'] + ': ' + case['actual'])
        ET.ElementTree(root).write(self.results / 'selected-cases.xml', encoding='utf-8', xml_declaration=True)
        lines = ['# Verification execution ' + self.id, '',
                 f"UTC: {self.started}; revision: `{self.revision}` (working-tree hashes in summary.json).", '',
                 'Counts refer to selected scenarios; nested regression checks are recorded separately.', '',
                 '| ID | Category | Requirement | Test file/function | Expected result | Actual result | Status | Evidence |',
                 '|---|---|---|---|---|---|---|---|']
        for case in summary['cases']:
            check = '; '.join(case['checks']) if case['checks'] else f"test/thesis_verification/{case['category']}/ — {case['id']}"
            values = [case['id'], case['category'], ', '.join(case['requirements']), check, case['title'],
                      case['actual'], case['status'], case.get('evidence', 'Not executed')]
            lines.append('| ' + ' | '.join(str(v).replace('|', '\\|').replace('\n', ' ') for v in values) + ' |')
        lines += ['', '## Limitations', '',
            '- Model judgements and embeddings are controlled fixtures in isolated scenarios, not answer-quality evidence.',
            '- Mocked browser checks are not live Django/provider workflows.',
            '- I06 restarts actual isolated Django HTTP processes; it does not restart the normal Docker application.',
            '- BLOCKED and NOT_EXECUTED remain distinct in JSON/Markdown; JUnit represents both with explanatory skipped entries.',
            '- Thesis scope and acceptance criteria follow thesis_verification/cases.json and the supplied Software Test Cases document.',
            '', '## Historical evidence mapping', '', '| Historical ID | Selected scenarios |', '|---|---|']
        for number in range(1, 21):
            old = f'F{number:02d}'
            lines.append(f"| {old} | {', '.join(c['id'] for c in self.cases if old in c['legacy']) or 'No direct equivalent selected'} |")
        markdown = '\n'.join(lines) + '\n'
        (self.directory / 'SUMMARY.md').write_text(markdown, encoding='utf-8')
        (SPEC / 'TEST_CASE_MATRIX.md').write_text(markdown, encoding='utf-8')
        json_write(SPEC / 'reports' / 'latest.json', {'run_id': self.id, 'summary': str((self.results / 'summary.json').relative_to(ROOT))})
        print(f'Final selected counts: {summary["counts"]}\nEvidence: {self.directory}', flush=True)
        return any(r['status'] == 'FAIL' for r in self.records.values()) or bool(changed)


def main():
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--category', choices=['all', 'backend', *CATEGORIES, 'browser', 'system', 'regression', 'checks'], default='all')
    parser.add_argument('--scope', choices=['all', 'thesis'], default='all',
                        help='thesis runs selected cases/checks without the broader regression suites')
    parser.add_argument('--case', default='')
    parser.add_argument('--approve-live', action='store_true')
    parser.add_argument('--live-env-file', default='')
    parser.add_argument('--resume-budget', default='')
    options = parser.parse_args()
    run = Run(options)
    if options.case and options.case not in run.records:
        parser.error('Unknown selected case ID.')
    selected = [c for c in run.cases if not options.case or c['id'] == options.case]
    errors = []
    try:
        for case in run.cases:
            if case['category'] == 'system_test' and (options.category in {'all', 'system'} or options.case == case['id']):
                run.records[case['id']] = {'status': 'BLOCKED', 'actual': 'Live provider approval and an explicitly isolated system runtime are required. No live request made.'}
        backend = [c for c in selected if c['checks'] and (options.category in {'all', 'backend'}
            or CATEGORIES.get(options.category) == c['category'] or options.case)]
        browser = [c for c in selected if c['category'] == 'browser_test' and (options.category in {'all', 'browser'} or options.case)]
        system = [c for c in selected if c['category'] == 'system_test' and (options.category in {'all', 'system'} or options.case)]
        for action in ([lambda: run.backend(backend)] if backend else []) + ([lambda: run.browser(browser)] if browser else []) \
                + ([run.regress] if options.category == 'regression' or options.category == 'all' and options.scope == 'all' else []) \
                + ([run.checks] if options.category in {'all', 'checks'} else []) \
                + ([lambda: run.system(system)] if system and options.approve_live else []):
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
