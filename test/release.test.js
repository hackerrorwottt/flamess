import test from "node:test";
import assert from "node:assert/strict";
import { buildReleaseSummary } from "../src/release.js";

test("buildReleaseSummary reports READY when all checks pass", () => {
  const result = buildReleaseSummary({
    name: "flame",
    version: "0.1.0",
    checks: [
      { name: "syntax", passed: true },
      { name: "unit", passed: true }
    ]
  });

  assert.deepEqual(result, {
    ready: true,
    passedCount: 2,
    totalCount: 2,
    summary: "flame@0.1.0: READY (2/2 checks passed)"
  });
});

test("buildReleaseSummary reports BLOCKED when any check fails", () => {
  const result = buildReleaseSummary({
    name: "flame",
    version: "0.1.0",
    checks: [
      { name: "syntax", passed: true },
      { name: "unit", passed: false }
    ]
  });

  assert.equal(result.ready, false);
  assert.equal(result.passedCount, 1);
  assert.equal(result.totalCount, 2);
  assert.equal(result.summary, "flame@0.1.0: BLOCKED (1/2 checks passed)");
});

test("buildReleaseSummary validates inputs", () => {
  assert.throws(
    () => buildReleaseSummary({ name: "", version: "0.1.0", checks: [{ name: "unit", passed: true }] }),
    TypeError
  );
  assert.throws(
    () => buildReleaseSummary({ name: "flame", version: "0.1.0", checks: [] }),
    TypeError
  );
});
