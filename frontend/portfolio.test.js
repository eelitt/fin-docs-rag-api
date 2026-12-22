import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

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
