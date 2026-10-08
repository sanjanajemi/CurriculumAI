/** Validate the shared DRF envelope before malformed data reaches list components. */
import { ApiError } from './client.js';

export function paginated(data) {
  if (!data || !Number.isSafeInteger(data.count) || data.count < 0 || !Array.isArray(data.results)
      || !data.results.every((row) => row && typeof row === 'object' && !Array.isArray(row))
      || ![data.next, data.previous].every((link) => link === null || typeof link === 'string')) {
    throw new ApiError('This list couldn’t be loaded. Please try again.');
  }
  return data;
}
