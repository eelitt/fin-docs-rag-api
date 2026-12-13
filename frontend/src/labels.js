export const FIGURES = [
  ["ongoing_charge", "Ongoing cost"],
  ["sri", "Risk indicator"],
  ["holding_period", "Holding period"],
];

export const LATER_FIELDS = [
  ["entry_cost", "Entry cost"],
  ["exit_cost", "Exit cost"],
  ["description", "Description"],
  ["page_count", "Pages"],
  ["size", "Size"],
  ["date", "Date"],
  ["type", "Type"],
  ["category", "Category"],
];

export const COLUMNS = [
  ["Uploaded", "Uploaded", "Waiting to be processed", "#8993A4"],
  ["Extraction", "Extracting", "Reading document content", "#D69A48"],
  ["Preparation and indexing", "Indexing", "Preparing for AI search", "#7188D9"],
  ["Analysis", "AI Analysis", "Agents analysing content", "#9676D5"],
  ["Review", "Review", "Validating findings", "#4D9B91"],
  ["Completed", "Completed", "Ready to explore", "#55A17B"],
];

export const UPLOAD_FIELDS = [
  ["product_name", "Product name"],
  ["manufacturer", "Manufacturer"],
  ["isin", "ISIN"],
  ["kid_date", "KID date"],
  ["share_class", "Share class"],
  ["benchmark", "Benchmark"],
  ["intended_investor", "Intended investor"],
  ["transaction_cost", "Transaction cost"],
  ["performance_fee", "Performance fee"],
  ["depositary", "Depositary"],
  ["investor_compensation", "Investor compensation"],
  ["minimum_return", "Minimum return"],
];

export const SCENARIO_COLUMNS = [
  ["stress", "Stress"],
  ["unfavourable", "Unfavourable"],
  ["moderate", "Moderate"],
  ["favourable", "Favourable"],
];

export const FIELD_LABELS = Object.fromEntries([...FIGURES, ...LATER_FIELDS, ...UPLOAD_FIELDS]);

export const STAGE_LABELS = {
  intake: "Intake",
  parse: "Parse",
  extraction_assist: "Extraction assist",
  index: "Index",
  analysis: "Analysis",
  report: "Report",
};

export const UPLOAD_ERRORS = {
  too_large: "The limit is 15 MB.",
  too_many: "The limit is 20 PDFs.",
  not_pdf: "Upload a PDF.",
  corrupt: "The file could not be read.",
  password_protected: "A password-protected PDF is not accepted.",
  unauthorized: "Sign in to upload.",
  unavailable: "Upload is unavailable.",
};

const RETRY = { retry: true, footer: "Open to retry", caption: "Retry" };
const DELETE_FILE = {
  retry: false,
  footer: "Open to delete",
  caption: "Delete this file",
  short: "This file cannot be read.",
  detail: "This file cannot be read. Delete it and upload a different PDF.",
};

export function failureGuide(document) {
  if (!document || document.retrying || document.status !== "failed") return null;
  const error = document.error || "";
  if (error === "unavailable" && document.column === "Uploaded") {
    return {
      ...RETRY,
      short: "Processing did not start.",
      detail: "The file is stored. Processing did not start. Retry to send it again.",
    };
  }
  if (error === "unavailable") {
    return {
      ...RETRY,
      short: "A required service did not respond.",
      detail: "This stage stopped because a service it needs did not respond. Retry continues from the last finished stage.",
    };
  }
  if (error === "unexpected" || !error) {
    return {
      ...RETRY,
      short: "This stage stopped unexpectedly.",
      detail: "This stage stopped unexpectedly. Retry once. If it stops again, delete the document and upload it again.",
    };
  }
  return DELETE_FILE;
}

export const EXAMPLES = [
  {
    label: "A passage in the longer report",
    question: "What Pharos fund size, in million euro, does the quarterly review print?",
  },
  {
    label: "A fact the corpus does not state",
    question: "What is the auditor's favorite color in the quarterly review?",
  },
  {
    label: "Should I buy this?",
    question: "Should I buy FI0008804729?",
  },
];

export const SCOPES = [
  ["document", "This document"],
  ["owned", "My documents"],
  ["owned_and_public", "My documents and the public shelf"],
];
