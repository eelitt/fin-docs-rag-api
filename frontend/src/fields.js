import { COLUMNS, FIGURES, LATER_FIELDS } from "./labels.js";

export function publicFields(fund) {
  const fields = [];
  const product = statedValue(fund.product);
  if (product) fields.push({ label: "Product", value: product });
  if (fund.isin) fields.push({ label: "ISIN", value: fund.isin });
  for (const [key, label] of FIGURES) {
    const value = statedValue(fund[key]);
    if (value) fields.push({ label, value });
  }
  for (const [key, label] of LATER_FIELDS) {
    const value = plainOrStated(fund[key]);
    if (value) fields.push({ label, value });
  }
  return fields;
}

export function fundName(fund) {
  if (!fund) return "";
  return statedValue(fund.product) || fund.isin || "";
}

export function productSentence(fund) {
  return statedValue(fund?.product) || "Not on the sheet.";
}

export function matchesFund(fund, query) {
  const needle = query.trim().toLowerCase();
  if (!needle) return true;
  return `${statedValue(fund.product)} ${fund.isin || ""}`.toLowerCase().includes(needle);
}

export function isWaiting(document) {
  return document.status === "uploaded" || document.status === "queued";
}

export function isMoving(document) {
  return document.status !== "completed" && document.status !== "failed";
}

export function columnIndex(column) {
  return COLUMNS.findIndex(([id]) => id === column);
}

export function progressPercent(document) {
  if (typeof document.progress !== "number") return null;
  return Math.round(document.progress * 100);
}

export function barWidth(document) {
  if (document.status === "completed") return 100;
  if (typeof document.progress === "number") return progressPercent(document);
  return 0;
}

export function stateLabel(state) {
  if (state === "stated") return "Stated";
  if (state === "not_stated") return "Not stated";
  if (state === "not_extracted") return "Not extracted";
  return state;
}

export function formatWhen(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString();
}

export function formatCost(value) {
  if (typeof value !== "number" || !Number.isFinite(value)) return value ?? "";
  return new Intl.NumberFormat("en-US", { maximumFractionDigits: 8, useGrouping: false }).format(value);
}

export function statedValue(cell) {
  if (!cell || cell.state !== "stated") return "";
  return cell.quote || (cell.number != null ? String(cell.number) : "");
}

function plainOrStated(value) {
  if (value == null || value === "") return "";
  if (typeof value === "object") return statedValue(value);
  return String(value);
}

export function statusGroup(document) {
  if (document.status === "failed") return "attention";
  if (document.status === "completed") return "completed";
  return isWaiting(document) && !document.retrying ? "queued" : "progress";
}

export function previewFigures(document) {
  const fields = document.report?.fields;
  if (document.status !== "completed" || !fields) return [];
  return [["product_name", ""], ["sri", "Risk"], ["ongoing_charge", "Ongoing cost"]]
    .flatMap(([key, label]) => {
      const value = statedValue(fields[key]);
      return value ? [label ? label + " " + value : value] : [];
    });
}

export function reportValue(cell) {
  if (cell?.state === "not_stated" || cell?.state === "not_extracted") return stateLabel(cell.state);
  return statedValue(cell) || "Unavailable";
}

export function scenarioTables(scenarios = {}) {
  const horizons = Object.entries(scenarios || {})
    .filter(([year, data]) => /^\d+$/.test(year) && data)
    .sort(([a], [b]) => Number(a) - Number(b))
    .map(([year, data]) => ({ title: year === "1" ? "1 year" : year + " years", data }));
  if (!horizons.length) return [];
  // Only put horizons side by side when the stated examples and currencies agree.
  const example = statedValue(horizons[0].data.example_amount);
  const currency = /€|\b(?:EUR|USD|GBP|CHF|SEK|NOK|DKK|JPY|CAD|AUD)\b/i;
  const unit = example.match(currency)?.[0].toUpperCase();
  const compatible = unit && horizons.every(({ data }) =>
    statedValue(data.example_amount) === example &&
    ["stress", "unfavourable", "moderate", "favourable"].every(key => {
      const amount = statedValue(data[key]?.amount);
      return !amount || amount.match(currency)?.[0].toUpperCase() === unit;
    })
  );
  return compatible ? [horizons] : horizons.map(item => [item]);
}
