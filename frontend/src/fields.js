import { COLUMNS, FIELD_LABELS, FIGURES, LATER_FIELDS, SCENARIO_COLUMNS } from "./labels";

const EXTRACTION_STAGES = ["intake", "parse", "extraction_assist"];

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

export function fieldEntries(fields) {
  if (!fields) return [];
  return Object.entries(fields)
    .filter(([key, cell]) => key !== "performance_scenarios" && key !== "minimum_return" && cell?.state)
    .map(([key, cell]) => ({
      label: FIELD_LABELS[key] || key,
      state: cell.state,
      value: cell.state === "stated" ? cell.quote || "" : "",
    }));
}

export function scenarioGroups(fields) {
  const scenarios = fields?.performance_scenarios;
  if (!scenarios || typeof scenarios !== "object") return [];
  return Object.keys(scenarios)
    .sort((left, right) => Number(left) - Number(right))
    .map((year) => {
      const horizon = scenarios[year] || {};
      return {
        year,
        title: Number(year) === 1 ? "1 year" : `${year} years`,
        example: leafText(horizon.example_amount),
        columns: SCENARIO_COLUMNS.map(([key, label]) => ({
          label,
          amount: leafText(horizon[key]?.amount),
          annualReturn: leafText(horizon[key]?.annual_return),
        })),
        totalCost: leafText(horizon.total_cost),
        costImpact: leafText(horizon.cost_impact),
      };
    });
}

export function minimumReturn(fields) {
  return leafText(fields?.minimum_return);
}

function leafText(cell) {
  if (!cell?.state) return "";
  if (cell.state === "stated") return cell.quote || stateLabel(cell.state);
  return stateLabel(cell.state);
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
  const index = columnIndex(document.column);
  if (index < 0) return 0;
  let steps = index;
  if (document.column === "Extraction") {
    const done = new Set();
    for (const item of document.history || []) {
      if (EXTRACTION_STAGES.includes(item.name) && stageDone(item.status)) done.add(item.name);
    }
    steps += done.size / EXTRACTION_STAGES.length;
  }
  return Math.round((steps / COLUMNS.length) * 100);
}

export function shimmerBand(document) {
  const index = Math.max(0, columnIndex(document.column));
  const size = 100 / COLUMNS.length;
  return { left: `${index * size}%`, width: `${size}%` };
}

function stageDone(status) {
  return status === "finished" || status === "completed";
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

function statedValue(cell) {
  if (!cell || cell.state !== "stated") return "";
  return cell.quote || (cell.number != null ? String(cell.number) : "");
}

function plainOrStated(value) {
  if (value == null || value === "") return "";
  if (typeof value === "object") return statedValue(value);
  return String(value);
}
