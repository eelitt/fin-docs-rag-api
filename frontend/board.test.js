import test from "node:test";
import assert from "node:assert/strict";
import { failureGuide } from "./src/labels.js";
import { previewFigures, progressPercent, statusGroup } from "./src/fields.js";

const failed = { status: "failed", column: "Analysis" };

test("old APIs and unrecognized failures never blame the PDF", () => {
  for (const error of ["rejected", "dead_letter", "unknown", undefined]) {
    const guide = failureGuide({ ...failed, error });
    assert.equal(guide.short, "AI analysis failed.");
    assert.equal(guide.caption, "Retry analysis");
    assert.equal(guide.retry, true);
  }
  assert.equal(failureGuide({ ...failed, retrying: true }), null);
  assert.equal(failureGuide({ ...failed, failure: { action: "details" } }).retry, false);
  assert.equal(failureGuide({ ...failed, failure: { reason: "no_text", action: "replace" } }).replace, true);
});

test("queued, running and terminal statuses are distinct", () => {
  assert.equal(statusGroup({ status: "uploaded" }), "queued");
  assert.equal(statusGroup({ status: "queued" }), "queued");
  assert.equal(statusGroup({ status: "analysing", retrying: true }), "progress");
  assert.equal(statusGroup(failed), "attention");
  assert.equal(statusGroup({ status: "completed" }), "completed");
  assert.equal(progressPercent({}), null);
  assert.equal(progressPercent({ progress: 0 }), 0);
  assert.equal(progressPercent({ progress: 0.435 }), 44);
});

test("only stated figures from a completed report are shown", () => {
  const report = { fields: {
    product_name: { state: "stated", quote: "Test fund" },
    ongoing_charge: { state: "stated", quote: "1.25%" },
    sri: { state: "not_stated", number: 5 },
  } };
  assert.deepEqual(previewFigures({ ...failed, report }), []);
  assert.deepEqual(previewFigures({ status: "completed", report }), ["Test fund", "Ongoing cost 1.25%"]);
});
