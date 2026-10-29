"""Run existing substantive assertions as one traceable selected scenario.

A selected case can contain several independently set-up regression checks. Counts
of these checks are reported separately, never added to the 39 selected scenarios.
"""
import io
import json
import os
import time
import unittest
from pathlib import Path


def record_case(record):
    destination = Path(os.environ['VERIFY39_RESULTS']) / 'backend-cases.jsonl'
    with destination.open('a', encoding='utf-8') as output:
        output.write(json.dumps(record) + '\n')


class CheckResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.checks = []

    def addSuccess(self, test):
        super().addSuccess(test)
        self.checks.append({'test': test.id(), 'status': 'PASS'})

    def addFailure(self, test, error):
        super().addFailure(test, error)
        self.checks.append({'test': test.id(), 'status': 'FAIL'})

    def addError(self, test, error):
        super().addError(test, error)
        self.checks.append({'test': test.id(), 'status': 'ERROR'})

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self.checks.append({'test': test.id(), 'status': 'SKIP', 'reason': reason})


def scenario(case):
    def execute(self):
        started = time.monotonic()
        suite = unittest.defaultTestLoader.loadTestsFromNames(case['checks'])
        # A missing selector becomes an actual import error, not an empty passing suite.
        if suite.countTestCases() < len(case['checks']):
            self.fail('One or more selected regression checks were not discovered.')
        capture = io.StringIO()
        result = unittest.TextTestRunner(stream=capture, verbosity=2, resultclass=CheckResult).run(suite)
        successful = result.wasSuccessful() and not result.skipped and not result.expectedFailures
        record_case({'id': case['id'], 'status': 'PASS' if successful else 'FAIL',
                     'seconds': round(time.monotonic() - started, 3),
                     'checks_executed': result.testsRun, 'checks': result.checks,
                     'output': capture.getvalue()})
        self.assertTrue(successful, capture.getvalue())
    execute.__name__ = 'test_' + case['id']
    execute.__doc__ = case['title']
    return execute


def selected_class(category):
    manifest = json.loads((Path(__file__).parents[1] / 'thesis_verification' / 'cases.json').read_text(encoding='utf-8'))
    methods = {'databases': {'default'}, '__module__': __name__}
    for case in manifest:
        if case['category'] == category:
            methods['test_' + case['id']] = scenario(case)
    name = {'unit_test': 'UnitCases', 'integration_test': 'IntegrationCases',
            'functional_test': 'FunctionalCases', 'edge_case_test': 'EdgeCases'}[category]
    return type(name, (unittest.TestCase,), methods)


# Group reporting is infrastructure only. Every substantive assertion is physically
# defined under thesis_verification/<category>/<case ID>/, not loaded from regression files.
UnitCases = selected_class('unit_test')
IntegrationCases = selected_class('integration_test')
FunctionalCases = selected_class('functional_test')
EdgeCases = selected_class('edge_case_test')
