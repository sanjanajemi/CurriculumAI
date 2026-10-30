"""Record image source identity without copying .git or requiring Git on the host."""
import hashlib
import json
from pathlib import Path
from test.helpers.run_suite import ROOT, source_identity


if __name__ == '__main__':
    files = source_identity()
    digest = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
    (ROOT / 'source-provenance.json').write_text(json.dumps({
        'kind': 'source-tree-sha256', 'fingerprint': digest, 'files': files,
        'note': 'Exact source copied into the test image; no Git history or secrets included.'}, indent=2))
    print('Test image source fingerprint:', digest)
