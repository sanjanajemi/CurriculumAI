"""Cross-platform, standard-library orchestrator for isolated selected verification.

No root .env is read. Runtime secrets are ephemeral and never written to evidence.
The ordinary Compose project, services, named volumes and database are never used.
"""
import argparse
import base64
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import subprocess
import sys
import uuid
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
SPEC = ROOT / 'test'
CATEGORIES = {'unit': 'unit_test', 'integration': 'integration_test',
              'functional': 'functional_test', 'edge': 'edge_case_test'}


def clean_environment():
    allowed = {'PATH', 'SystemRoot', 'WINDIR', 'TEMP', 'TMP', 'USERPROFILE', 'HOME',
               'LOCALAPPDATA', 'APPDATA', 'PROGRAMDATA', 'ProgramFiles', 'ProgramFiles(x86)',
               'ProgramW6432', 'ComSpec', 'PATHEXT', 'DOCKER_HOST', 'DOCKER_CONTEXT',
               'DOCKER_CONFIG', 'PLAYWRIGHT_BROWSERS_PATH'}
    return {**{key: value for key, value in os.environ.items() if key in allowed},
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
        self.cases = json.loads((SPEC / 'cases.json').read_text())
        assert len(self.cases) == 39 and len({c['id'] for c in self.cases}) == 39
        self.id = 'v39-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ-') + uuid.uuid4().hex[:6]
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

    def backend(self, selected):
        try:
            self.prepare_backend()
            labels = [f"test.{case['category']}.test_{case['id'].split('0')[0]}_cases.SelectedCases.test_{case['id']}" for case in selected]
            # Module names are stable by category, not parsed from the numeric identifier.
            module = {'unit_test': 'test_U_cases', 'integration_test': 'test_I_cases',
                      'functional_test': 'test_FT_cases', 'edge_case_test': 'test_E_cases'}
            labels = [f"test.{c['category']}.{module[c['category']]}.SelectedCases.test_{c['id']}" for c in selected]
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
        command = [node, cli, 'test', '--config', SPEC / 'playwright.config.mjs']
        if selected:
            command += ['--grep', '^(' + '|'.join(case['id'] for case in selected) + ') ']
        try:
            self.step('selected-browser', command, env=env)
        finally:
            path = self.results / 'browser.json'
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
        self.step('existing-backend-regression', self.compose + ['run', '--rm', '--no-deps', 'tests',
            'python', 'manage.py', 'test', 'accounts', 'chat', 'knowledge', 'qa', 'config',
            '--settings=test.helpers.settings', '--noinput', '--verbosity=2'], env=self.runtime)
        node = shutil.which('node')
        units = sorted((ROOT / 'frontend' / 'tests').glob('*.test.js'))
        self.step('existing-frontend-unit', [node, '--test', *units], cwd=ROOT / 'frontend')

    def checks(self):
        node = shutil.which('node')
        self.step('frontend-eslint', [node, 'node_modules/eslint/bin/eslint.js', '.'], cwd=ROOT / 'frontend')
        self.step('frontend-build', [node, 'node_modules/vite/bin/vite.js', 'build'], cwd=ROOT / 'frontend')
        self.prepare_backend()
        for name, arguments in [('django-check', ['check']),
                                ('migration-drift', ['makemigrations', '--check', '--dry-run'])]:
            self.step(name, self.compose + ['run', '--rm', '--no-deps', 'tests',
                'python', 'manage.py', *arguments, '--settings=test.helpers.settings'], env=self.runtime)

    def finish(self):
        if self.project_started:
            try:
                # Only this run's unique project. Database uses tmpfs; no persistent volumes.
                self.step('cleanup-disposable-project', self.compose + ['down', '--remove-orphans'], env=self.runtime)
            except RuntimeError:
                print(f'Cleanup needs review for isolated project {self.id}. No application project was targeted.')
        after = source_identity()
        changed = [name for name in set(self.before) | set(after) if self.before.get(name) != after.get(name)]
        git_after = subprocess.check_output(['git', '-C', str(ROOT), 'status', '--porcelain=v1'], text=True)
        summary = {'run_id': self.id, 'started_utc': self.started,
            'finished_utc': datetime.now(timezone.utc).isoformat(), 'git_revision': self.revision,
            'working_tree_before': self.git_before, 'working_tree_after': git_after,
            'source_sha256_before': self.before, 'source_sha256_after': after,
            'source_files_changed_during_execution': changed,
            'category': self.options.category, 'counts': dict(Counter(r['status'] for r in self.records.values())),
            'cases': [{**case, **self.records[case['id']]} for case in self.cases], 'steps': self.steps,
            'environment': {'database': 'disposable PostgreSQL 17 + pgvector, tmpfs',
                            'backend': 'Django test database + temporary media; AI mocked; mail locmem',
                            'browser': 'real React/Vite + intercepted synthetic API responses',
                            'live_provider_calls': 0}}
        json_write(self.results / 'summary.json', summary)
        root = ET.Element('testsuite', name='CurriculumAI selected scenarios', tests='39')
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
            check = '; '.join(case['checks']) if case['checks'] else f"test/{case['category']}/ — {case['id']}"
            values = [case['id'], case['category'], ', '.join(case['requirements']), check, case['title'],
                      case['actual'], case['status'], case.get('evidence', 'Not executed')]
            lines.append('| ' + ' | '.join(str(v).replace('|', '\\|').replace('\n', ' ') for v in values) + ' |')
        lines += ['', '## Limitations', '',
            '- Model judgements and embeddings are controlled fixtures in isolated scenarios, not answer-quality evidence.',
            '- Mocked browser checks are not live Django/provider workflows.',
            '- I06 restarts actual isolated Django HTTP processes; it does not restart the normal Docker application.',
            '- BLOCKED and NOT_EXECUTED remain distinct in JSON/Markdown; JUnit represents both with explanatory skipped entries.',
            '- Requirements follow docs/verification/chapter5-2026-10-23/REQUIREMENTS_MATRIX.md; reconcile with the Chapter 3 master.',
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--category', choices=['all', 'backend', *CATEGORIES, 'browser', 'system', 'regression', 'checks'], default='all')
    parser.add_argument('--case', default='')
    parser.add_argument('--approve-live', action='store_true')
    parser.add_argument('--live-env-file', default='')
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
        for action in ([lambda: run.backend(backend)] if backend else []) + ([lambda: run.browser(browser)] if browser else []) \
                + ([run.regress] if options.category in {'all', 'regression'} else []) \
                + ([run.checks] if options.category in {'all', 'checks'} else []):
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
