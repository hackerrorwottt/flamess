/**
 * Formats a greeting message for a given name.
 *
 * @param {string} [name="world"] - Name to greet.
 * @returns {string} Formatted greeting.
 */
export function greet(name = "world") {
  const trimmed = String(name).trim();
  return `Hello, ${trimmed || "world"}!`;
}

/**
 * Sums an array of finite numbers.
 *
 * @param {number[]} values - Numbers to add.
 * @returns {number} Sum of all values.
 */
export function sum(values) {
  if (!Array.isArray(values)) {
    throw new TypeError("values must be an array");
  }
  return values.reduce((total, value) => {
    if (typeof value !== "number" || !Number.isFinite(value)) {
      throw new TypeError("all items must be finite numbers");
    }
    return total + value;
  }, 0);
}
