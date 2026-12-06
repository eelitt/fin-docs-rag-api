import { columnIndex } from "./fields";

export const STAGGER_MS = 40;
export const SUCCESS_MS = 400;
export const TRAVEL_MS = 380;

export function motionIntents({ previous, documents, view, busy, reduced }) {
  const nextView = { ...view };
  const seen = new Set(documents.map((document) => document.id));
  for (const id of Object.keys(nextView)) {
    if (!seen.has(id)) delete nextView[id];
  }

  const movers = [];
  const pulse = [];
  const follow = [];
  for (const document of documents) {
    if (!(document.id in view)) {
      nextView[document.id] = document.column;
      continue;
    }
    if (busy.has(document.id)) {
      follow.push({ id: document.id, to: document.column });
      continue;
    }
    const from = view[document.id];
    const prior = previous.find((item) => item.id === document.id);
    const becameFailed = document.status === "failed" && (!prior || prior.status !== "failed");
    if (becameFailed || (document.status === "failed" && from !== document.column)) {
      nextView[document.id] = document.column;
      pulse.push(document.id);
      continue;
    }
    if (from === document.column) continue;
    if (reduced) {
      nextView[document.id] = document.column;
      continue;
    }
    movers.push({
      id: document.id,
      from,
      to: document.column,
      forward: columnIndex(document.column) > columnIndex(from),
    });
  }

  return {
    view: nextView,
    pulse,
    follow,
    start: movers.map((move, index) => ({ ...move, delay: index * STAGGER_MS })),
  };
}
