/**
 * Builds a release-readiness summary from check results.
 *
 * @param {object} options - Release summary inputs.
 * @param {string} options.name - Package name.
 * @param {string} options.version - Semantic version string.
 * @param {Array<{name: string, passed: boolean}>} options.checks - Check outcomes.
 * @returns {{ready: boolean, passedCount: number, totalCount: number, summary: string}} Summary object.
 */
export function buildReleaseSummary({ name, version, checks }) {
  if (!name || typeof name !== "string") {
    throw new TypeError("name must be a non-empty string");
  }
  if (!version || typeof version !== "string") {
    throw new TypeError("version must be a non-empty string");
  }
  if (!Array.isArray(checks) || checks.length === 0) {
    throw new TypeError("checks must be a non-empty array");
  }

  let passedCount = 0;
  for (const check of checks) {
    if (!check || typeof check.name !== "string" || typeof check.passed !== "boolean") {
      throw new TypeError("each check must include string name and boolean passed");
    }
    if (check.passed) {
      passedCount += 1;
    }
  }

  const totalCount = checks.length;
  const ready = passedCount === totalCount;
  const statusLabel = ready ? "READY" : "BLOCKED";
  const summary = `${name}@${version}: ${statusLabel} (${passedCount}/${totalCount} checks passed)`;

  return { ready, passedCount, totalCount, summary };
}
