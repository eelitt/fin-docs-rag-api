import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { advance, initialSamples, sampleDocument } from "./portfolio/samples.js";
import { COLUMNS, failureGuide } from "./src/labels.js";

test("the restored board starts with three reports and one retryable analysis", () => {
  const samples = initialSamples();
  assert.equal(samples.filter(d => d.status === "completed").length, 3);
  const failed = samples.find(d => d.status === "failed");
  assert.ok(failureGuide(failed).retry);
  assert.deepEqual(advance(samples), samples);
  const retry = sampleDocument(failed.id, 3, Date.now());
  assert.equal(advance(advance([retry]))[0].status, "completed");
});

test("a sample upload visits every column before it becomes ready", () => {
  let doc = sampleDocument("sample", 0, Date.now());
  for (const [column] of COLUMNS) {
    assert.equal(doc.column, column);
    assert.equal(doc.status === "completed", column === "Completed");
    [doc] = advance([doc]);
  }
  assert.equal(doc.progress, 1);
});

function read(name) {
  return JSON.parse(readFileSync(new URL("./src/snapshot/" + name + ".json", import.meta.url)));
}

const { sources } = read("manifest");
const { funds } = read("sheet");

test("all public evidence has a publisher link and a page", () => {
  for (const fund of funds) {
    for (const cell of Object.values(fund)) {
      if (cell.state !== "stated") continue;
      assert.match(sources[cell.citation.source_id].url, /^https:\/\//);
      assert.equal(cell.citation.quote, cell.quote);
      assert.ok(cell.citation.page > 0);
    }
  }
});

test("recordings cover grounded answers, missing evidence, advice and failed verification", () => {
  const cases = read("questions");
  assert.deepEqual(new Set(cases.map(q => q.reason)), new Set([null, "ungrounded", "not_in_corpus", "advice_refused"]));
  for (const item of cases) {
    assert.ok(item.reason ? !item.answer : item.answer && item.citations.length);
    for (const citation of item.citations) assert.ok(sources[citation.source_id]);
    for (const chunk of item.trace.chunk_ids) assert.ok(sources[chunk.split(":")[0]]);
    assert.ok(item.trace.children.length);
  }
});

test("the demonstration report and conversation include an evidence gap", () => {
  assert.equal(read("report").fields.benchmark.state, "not_stated");
  assert.ok(read("conversation").some(([question]) => question.includes("benchmark")));
});
