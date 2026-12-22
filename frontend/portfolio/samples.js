import { COLUMNS } from "../src/labels.js";

const stages = ["uploaded", "parse", "index", "analysis", "report", "complete"];
const sizes = { FI0008801758: 66497, FI0008810866: 38201, FI0008804687: 38206 };
export const STAGE_MS = 1800;

export function sampleDocument(id, index, started, failed = false) {
  const complete = index === stages.length - 1;
  const time = i => new Date(started + i * STAGE_MS).toISOString();
  return {
    id,
    name: id + ".pdf",
    type: "PDF",
    size: sizes[id] ?? 82560,
    started: time(0),
    updated: time(index),
    column: COLUMNS[index][0],
    status: failed ? "failed" : complete ? "completed" : index ? "processing" : "queued",
    failure: failed ? { reason: "validation", action: "retry" } : null,
    stage: stages[index],
    progress: index / (stages.length - 1),
    history: stages.slice(0, index).map((name, i) => ({ name, status: "completed", updated: time(i + 1) })),
  };
}

export function advance(samples) {
  return samples.map(doc => {
    if (doc.status === "completed" || doc.status === "failed") return doc;
    return sampleDocument(doc.id, stages.indexOf(doc.stage) + 1, Date.parse(doc.started));
  });
}

export function initialSamples() {
  const now = Date.now();
  return [
    sampleDocument("FI0008801758", 3, now - 60000, true),
    sampleDocument("sample-north-lake", 5, now - 240000),
    sampleDocument("FI0008810866", 5, now - 3600000),
    sampleDocument("FI0008804687", 5, now - 7200000),
  ];
}
