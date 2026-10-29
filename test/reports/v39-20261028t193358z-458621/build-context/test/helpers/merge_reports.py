"""Combine named executions, preserving case provenance and checking application hashes."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
SPEC = ROOT / 'test'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('runs', nargs='+')
    options = parser.parse_args()
    reports = []
    for identifier in options.runs:
        directory = (SPEC / 'reports' / identifier).resolve()
        if not directory.is_relative_to((SPEC / 'reports').resolve()):
            raise ValueError('Run escapes reports directory.')
        reports.append(json.loads((directory / 'results/summary.json').read_text()))
    def identity(report):
        return {p: h for p, h in report['source_sha256_before'].items() if p.startswith(('backend/', 'frontend/'))}
    expected = identity(reports[0])
    if any(identity(report) != expected or report['git_revision'] != reports[0]['git_revision']
           or report['source_files_changed_during_execution'] for report in reports):
        raise ValueError('Contributing application versions differ or changed during execution.')
    for name, digest in expected.items():
        if hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != digest:
            raise ValueError('Application changed since execution: ' + name)
    chosen = {}
    for report in sorted(reports, key=lambda r: r['finished_utc']):
        for case in report['cases']:
            # A later real failure supersedes a pass; an outside-category record does not.
            if case['status'] in {'PASS','FAIL','SKIP'} or case['id'] not in chosen:
                chosen[case['id']] = {**case, 'run_id': report['run_id']}
    manifest = json.loads((SPEC / 'cases.json').read_text())
    if set(chosen) != {case['id'] for case in manifest}:
        raise ValueError('Combined evidence does not account for exactly 39 IDs.')
    rows = [chosen[case['id']] for case in manifest]
    counts = Counter(row['status'] for row in rows)
    report = {'created_utc': datetime.now(timezone.utc).isoformat(),
        'note': 'Consolidated named executions, not one 39-case run.',
        'git_revision': reports[0]['git_revision'], 'application_hashes_match': True,
        'runs': options.runs, 'counts': {s: counts[s] for s in ('PASS','FAIL','SKIP','BLOCKED','NOT_EXECUTED')}, 'cases': rows}
    destination = SPEC / 'reports'
    (destination / 'FINAL_RESULTS.json').write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')
    xml = ET.Element('testsuite', name='Consolidated selected verification', tests='39',
                     failures=str(counts['FAIL']), skipped=str(39-counts['PASS']-counts['FAIL']))
    lines = ['# Final selected verification evidence', '',
        f"Revision: `{report['git_revision']}` plus recorded working-tree hashes.", '',
        '**Consolidated evidence across named runs; not a claim of one 39-case execution.**',
        'All contributing application hashes match the current files. Test-only corrections and earlier failures remain recorded.', '',
        f"Outcomes: {report['counts']}", '',
        '| ID | Category | Requirements | Test file/function | Expected | Actual | Status | Run / evidence |',
        '|---|---|---|---|---|---|---|---|']
    modules = {'unit_test':'test_U_cases', 'integration_test':'test_I_cases',
               'functional_test':'test_FT_cases', 'edge_case_test':'test_E_cases'}
    for row in rows:
        category = row['category']
        entry = (f"test/{category}/{modules[category]}.py::SelectedCases.test_{row['id']}" if row['checks']
                 else f"test/{category}/{'B_cases' if category == 'browser_test' else 'S_workflows'}.spec.js::{row['id']}")
        values = [row['id'],category,', '.join(row['requirements']),entry,row['title'],row['actual'],row['status'],
                  row['run_id']+'; '+row.get('evidence','')]
        lines.append('| '+' | '.join(str(v).replace('|','\\|').replace('\n',' ') for v in values)+' |')
        element = ET.SubElement(xml,'testcase',name=row['id']+' '+row['title'],classname=category,time=str(row.get('seconds',0)))
        if row['status']=='FAIL':
            ET.SubElement(element,'failure',message=row['actual'])
        elif row['status']!='PASS':
            ET.SubElement(element,'skipped',message=row['status']+': '+row['actual'])
    lines += ['', '## Historical mapping', '', '| Historical ID | Selected scenarios |', '|---|---|']
    for number in range(1,21):
        old=f'F{number:02d}'
        lines.append(f"| {old} | {', '.join(c['id'] for c in manifest if old in c['legacy']) or 'No direct equivalent'} |")
    lines += ['', '## Interpretation', '',
        '- U/I/FT/E use controlled external providers; B uses intercepted APIs; S uses real isolated services and live OpenAI.',
        '- Initial failed attempts remain intact. Later equivalent passes do not rewrite them.',
        '- Source and test fingerprints remain available per run; only application hashes must match across consolidation.',
        '- Requirement IDs follow the repository verification matrix; NFR05 maintainability is not quantitatively proven.',
        '- These synthetic software checks are separate from Chapter 6 educational evaluation.', '']
    markdown='\n'.join(lines)
    (destination/'FINAL_SUMMARY.md').write_text(markdown,encoding='utf-8')
    (SPEC/'TEST_CASE_MATRIX.md').write_text(markdown,encoding='utf-8')
    ET.ElementTree(xml).write(destination/'FINAL_RESULTS.xml',encoding='utf-8',xml_declaration=True)
    print(json.dumps(report['counts']))


if __name__=='__main__':
    main()
