/** Resolve existing frontend test dependencies without copying or installing packages. */
import { createRequire } from 'node:module';

const require = createRequire(new URL('../../../frontend/package.json', import.meta.url));
export const { test, expect, defineConfig, devices } = require('@playwright/test');
const axe = require('@axe-core/playwright');
export const AxeBuilder = axe.default || axe;
