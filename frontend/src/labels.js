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
  ["Analysis", "AI Analysis", "Analysing financial information", "#9676D5"],
  ["Review", "Review", "Preparing the report", "#4D9B91"],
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

const STOPPED = {
  Uploaded: "Processing did not start.",
  Extraction: "Text extraction failed.",
  "Preparation and indexing": "Search indexing failed.",
  Analysis: "AI analysis failed.",
  Review: "Report generation failed.",
};

export function failureGuide(document) {
  if (!document || document.retrying || document.status !== "failed") return null;
  const reason = document.failure?.reason || document.error;
  const action = document.failure?.action || (document.predefined ? "details" : "retry");
  const short = STOPPED[document.column] || "Processing stopped unexpectedly.";
  if (reason === "no_text") {
    return { short: "No readable text found.", detail: "Upload a PDF with selectable text.", replace: true };
  }
  let detail = "This step could not be completed.";
  if (reason === "enqueue" || document.column === "Uploaded") detail = "The file was saved but could not be queued.";
  else if (reason === "unavailable") detail = "A required service is temporarily unavailable.";
  else if (reason === "stale") detail = "Processing stopped sending updates.";
  else if (reason === "validation" && ["Analysis", "Review"].includes(document.column)) {
    detail = "The result did not pass the required checks.";
  }
  const retry = action === "retry";
  return {
    short, detail, retry,
    caption: document.column === "Analysis" ? "Retry analysis" : "Retry",
  };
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
