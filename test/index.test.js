import test from "node:test";
import assert from "node:assert/strict";
import { greet, sum } from "../src/index.js";

test("greet formats default and custom names", () => {
  assert.equal(greet(), "Hello, world!");
  assert.equal(greet("  Flame  "), "Hello, Flame!");
  assert.equal(greet("   "), "Hello, world!");
});

test("sum adds finite numbers and rejects invalid input", () => {
  assert.equal(sum([]), 0);
  assert.equal(sum([1, 2, 3.5]), 6.5);
  assert.throws(() => sum("123"), TypeError);
  assert.throws(() => sum([1, Number.NaN]), TypeError);
});
