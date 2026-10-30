"""Check physical thesis-test ownership without importing Django or running tests."""
import ast
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
THESIS = ROOT / 'test/thesis_verification'


def method(check):
    module, name, function = check.rsplit('.', 2)
    path = ROOT.joinpath(*module.split('.')).with_suffix('.py')
    tree = ast.parse(path.read_text(encoding='utf-8-sig'))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == name)
    return next(n for n in cls.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                and n.name == function)


def main():
    cases = json.loads((THESIS / 'cases.json').read_text(encoding='utf-8'))
    moves = json.loads((THESIS / 'MOVE_MAP.json').read_text(encoding='utf-8'))
    assert len(cases) == 39 and len({c['id'] for c in cases}) == 39
    checks = {check for case in cases for check in case['checks']}
    assert len(checks) == 83 and checks == {m['new_check'] for m in moves['methods']}
    for record in moves['methods']:
        current = method(record['new_check'])
        # Python 3.13 omits empty fields by default; retain the original 3.12
        # representation so the same unchanged code has the same strict checksum.
        dump_options = {'show_empty': True} if sys.version_info >= (3, 13) else {}
        assert hashlib.sha256(ast.dump(current, **dump_options).encode()).hexdigest() == record['ast_sha256'], record['new_check']
        old_module, old_class, old_name = record['old_check'].rsplit('.', 2)
        old_path = ROOT.joinpath(*old_module.split('.')).with_suffix('.py')
        if old_path.exists():
            tree = ast.parse(old_path.read_text(encoding='utf-8-sig'))
            assert not any(isinstance(n, ast.ClassDef) and n.name == old_class and
                           any(isinstance(m, ast.FunctionDef) and m.name == old_name for m in n.body)
                           for n in tree.body), record['old_check']
    count = 0
    for path in THESIS.rglob('*.py'):
        tree = ast.parse(path.read_text(encoding='utf-8-sig'))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith('test.'):
                assert node.module.startswith('test.thesis_verification.'), (path, node.module)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith('test_'):
                assert not path.is_relative_to(THESIS / 'shared'), path
                count += 1
    assert count == 83, count
    for old in ['unit_test', 'integration_test', 'functional_test', 'edge_case_test', 'browser_test', 'system_test']:
        assert not (ROOT / 'test' / old).exists(), old
    assert not (ROOT / 'test/cases.json').exists()
    print('PASS: 39 thesis scenarios; 83 distinct backend methods physically moved; unchanged assertion ASTs; no external regression-test imports or duplicate old definitions.')


if __name__ == '__main__':
    main()
