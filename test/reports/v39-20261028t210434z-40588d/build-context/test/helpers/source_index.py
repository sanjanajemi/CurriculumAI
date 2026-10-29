"""Build a viva navigation index pointing selected IDs at actual assertion methods.

This reads Python syntax only: it does not import Django, run tests or contact APIs.
"""
import ast
import json
from pathlib import Path

SPEC = Path(__file__).resolve().parents[1]
ROOT = SPEC.parent
THESIS = SPEC / 'thesis_verification'


def method_line(path, class_name, method_name):
    """Find the method's source line without importing its test fixtures."""
    tree = ast.parse(path.read_text(encoding='utf-8-sig'))
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            for member in node.body:
                if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)) and member.name == method_name:
                    return member.lineno
    raise ValueError(f'Missing actual method: {path.name}::{class_name}.{method_name}')


def main():
    cases = json.loads((THESIS / 'cases.json').read_text(encoding='utf-8'))
    lines = ['# Test source index for viva navigation', '',
        'The 39 thesis scenarios and their actual assertion methods live in this folder.',
        'Shared fixtures are internal; four shared checks have one implementation each.',
        'Open the links below to show actual setup, actions and assertions.', '',
        '| ID | Behaviour | Actual assertion source |', '|---|---|---|']
    for case in cases:
        links = []
        for check in case['checks']:
            module, class_name, method = check.rsplit('.', 2)
            path = ROOT.joinpath(*module.split('.')).with_suffix('.py')
            line = method_line(path, class_name, method)
            relative = path.relative_to(THESIS).as_posix()
            links.append(f'[{class_name}.{method}]({relative}#L{line})')
        if not links:
            filename = 'B_cases.spec.js' if case['category'] == 'browser_test' else 'S_workflows.spec.js'
            path = THESIS / case['category'] / filename
            line = next(i for i, text in enumerate(path.read_text(encoding='utf-8').splitlines(), 1)
                        if "test('" + case['id'] + ' ' in text)
            links.append(f'[{filename}]({path.relative_to(THESIS).as_posix()}#L{line})')
        lines.append(f"| {case['id']} | {case['title']} | {'<br>'.join(links)} |")
    lines += ['', '## Full regression suites', '',
        '| Location | Contents |', '|---|---|',
        '| `../backend/accounts/` | Identity, registration, recovery and account security |',
        '| `../backend/chat/` | Encrypted history, ownership, archiving and relationships |',
        '| `../backend/knowledge/` | Uploads, extraction, chunks, embeddings, queue, deletion and usage |',
        '| `../backend/qa/` | Retrieval, support assessment, citations, repair, fallback and model selection |',
        '| `../backend/config/` | Environment, OpenAPI and security boundaries |',
        '| `../frontend/unit/` | Node.js utility/API-client assertions |',
        '| `../frontend/browser/` | Existing Playwright tests and synthetic API fixtures |',
        '| `browser_test/` | Eight selected synthetic-browser workflows |',
        '| `system_test/` | Three paid-provider workflows requiring separate approval |', '',
        'Remaining regression tests are outside this folder in ../backend and ../frontend.',
        'MOVE_MAP.json records the permanent method moves and unchanged assertion AST hashes.',
        'Historical execution records retain their original paths and results.', '',
        'Regenerate this navigation index: `python test/helpers/source_index.py` (no tests or APIs run).', '']
    (THESIS / 'TEST_SOURCE_INDEX.md').write_text('\n'.join(lines), encoding='utf-8')
    print(f'Indexed {len(cases)} scenarios and their actual source methods.')


if __name__ == '__main__':
    main()
