/** Validate the shared DRF envelope before malformed data reaches list components. */
import { ApiError } from './client.js';

/**
 * Check count/results/link types in a DRF list envelope, without validating domain fields.
 * @returns {object} The original page object; throws a safe ApiError if the envelope is malformed.
 */
export function paginated(data) {
  if (!data || !Number.isSafeInteger(data.count) || data.count < 0 || !Array.isArray(data.results)
      || !data.results.every((row) => row && typeof row === 'object' && !Array.isArray(row))
      || ![data.next, data.previous].every((link) => link === null || typeof link === 'string')) {
    throw new ApiError('This list couldn’t be loaded. Please try again.');
  }
  return data;
}
