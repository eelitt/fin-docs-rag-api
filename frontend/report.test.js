import test from "node:test";
import assert from "node:assert/strict";
import { reportValue, scenarioTables } from "./src/fields.js";

function stated(quote) {
  return { state: "stated", quote };
}

test("missing and zero report values stay distinct", () => {
  assert.equal(reportValue(undefined), "Unavailable");
  assert.equal(reportValue({ state: "not_stated", number: 0 }), "Not stated");
  assert.equal(reportValue({ state: "not_extracted" }), "Not extracted");
  assert.equal(reportValue(stated("0.00 %")), "0.00 %");
  assert.equal(reportValue({ state: "stated", number: 0 }), "0");
});

test("matching examples and currencies allow side-by-side periods", () => {
  const example = { example_amount: stated("€10,000"), stress: { amount: stated("€6,000") } };
  const tables = scenarioTables({ 5: example, 1: example });
  assert.equal(tables.length, 1);
  assert.deepEqual(tables[0].map(item => item.title), ["1 year", "5 years"]);
  assert.equal(tables[0][0].data.stress.amount.quote, "€6,000");
});

test("scenarios stay separate when examples differ or currencies are uncertain", () => {
  const example = { example_amount: stated("10,000 EUR") };
  for (const other of [
    {},
    { example_amount: stated("10,000 USD") },
    { example_amount: stated("1,000 EUR") },
    { ...example, moderate: { amount: stated("10,500 GBP") } },
  ]) {
    assert.equal(scenarioTables({ 1: example, 5: other }).length, 2);
  }
  const bare = { example_amount: stated("10000") };
  assert.equal(scenarioTables({ 1: bare, 5: bare }).length, 2);
  assert.deepEqual(scenarioTables(null), []);
});
