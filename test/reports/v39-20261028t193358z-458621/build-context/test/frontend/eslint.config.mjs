// Preserve existing rules and apply their globals to JavaScript module configs too.
import frontendConfig from '../../frontend/eslint.config.js';

export default frontendConfig.map((config) => config.languageOptions
  ? { ...config, files: ['**/*.{js,jsx,mjs}'] }
  : config);
