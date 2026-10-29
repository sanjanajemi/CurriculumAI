/** Run existing ESLint rules from the repository root for relocated frontend tests. */
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('../..', import.meta.url));
const cli = fileURLToPath(new URL('../../frontend/node_modules/eslint/bin/eslint.js', import.meta.url));
const result = spawnSync(process.execPath,
  [cli, '--config', 'test/frontend/eslint.config.mjs', 'test/frontend', 'test/thesis_verification'],
  { cwd: root, stdio: 'inherit' });
if (result.error) throw result.error;
process.exit(result.status ?? 1);
