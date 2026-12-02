function minutesAgo(minutes) {
  return new Date(Date.now() - minutes * 60000).toISOString();
}

export function previewDocuments() {
  return [
    {
      id: "preview-uploaded",
      name: "Global Equity Fund Factsheet.pdf",
      type: "Fund Factsheet",
      size: 2.4 * 1024 * 1024,
      column: "Uploaded",
      operation: "Uploaded",
      status: "uploaded",
      stage: "uploaded",
      started: minutesAgo(120),
      updated: minutesAgo(120),
      history: [],
    },
    {
      id: "preview-extraction",
      name: "ESG Fund Summary.pdf",
      type: "Fund Factsheet",
      size: 1.8 * 1024 * 1024,
      column: "Extraction",
      operation: "Extraction",
      status: "failed",
      stage: "parse",
      error: "The file could not be read.",
      started: minutesAgo(90),
      updated: minutesAgo(70),
      history: [
        { name: "intake", status: "completed", updated: minutesAgo(85) },
        { name: "parse", status: "failed", updated: minutesAgo(70) },
      ],
    },
    {
      id: "preview-index",
      name: "Market Outlook 2025.pdf",
      type: "Fund Prospectus",
      size: 4.2 * 1024 * 1024,
      column: "Preparation and indexing",
      operation: "Preparation and indexing",
      status: "indexing",
      stage: "index",
      progress: 0.45,
      started: minutesAgo(60),
      updated: minutesAgo(20),
      history: [
        { name: "intake", status: "completed", updated: minutesAgo(58) },
        { name: "parse", status: "completed", updated: minutesAgo(40) },
        { name: "extraction_assist", status: "completed", updated: minutesAgo(30) },
        { name: "index", status: "running", updated: minutesAgo(20) },
      ],
    },
    {
      id: "preview-analysis",
      name: "Risk Assessment.pdf",
      type: "Fund Factsheet",
      size: 2.7 * 1024 * 1024,
      column: "Analysis",
      operation: "Analysis",
      status: "analysing",
      stage: "analysis",
      progress: 0.6,
      started: minutesAgo(180),
      updated: minutesAgo(15),
      fields: {
        ongoing_charge: { state: "stated", quote: "1.25%" },
        sri: { state: "not_stated" },
        holding_period: { state: "stated", quote: "5 years" },
      },
      history: [
        { name: "intake", status: "completed", updated: minutesAgo(170) },
        { name: "parse", status: "completed", updated: minutesAgo(150) },
        { name: "index", status: "completed", updated: minutesAgo(40) },
        { name: "analysis", status: "running", updated: minutesAgo(15) },
      ],
    },
    {
      id: "preview-review",
      name: "Portfolio Overview.pdf",
      type: "Key Information Document",
      size: 1.5 * 1024 * 1024,
      column: "Review",
      operation: "Review",
      status: "generating_report",
      stage: "report",
      started: minutesAgo(40),
      updated: minutesAgo(5),
      history: [
        { name: "intake", status: "completed", updated: minutesAgo(38) },
        { name: "parse", status: "completed", updated: minutesAgo(30) },
        { name: "index", status: "completed", updated: minutesAgo(18) },
        { name: "analysis", status: "completed", updated: minutesAgo(8) },
        { name: "report", status: "running", updated: minutesAgo(5) },
      ],
    },
    {
      id: "preview-completed",
      name: "Investment Strategy.pdf",
      type: "Fund Factsheet",
      size: 2.1 * 1024 * 1024,
      column: "Completed",
      operation: "Completed",
      status: "completed",
      stage: "report",
      progress: 1,
      started: minutesAgo(400),
      updated: minutesAgo(30),
      fields: {
        ongoing_charge: { state: "stated", quote: "0.85%" },
        sri: { state: "stated", quote: "4" },
        holding_period: { state: "stated", quote: "5 years" },
      },
      report: {
        summary: ["The sheet states an ongoing cost of 0.85% and a risk indicator of 4."],
        fields: {
          ongoing_charge: { state: "stated", quote: "0.85%" },
          sri: { state: "stated", quote: "4" },
          holding_period: { state: "stated", quote: "5 years" },
        },
      },
      history: [
        { name: "intake", status: "completed", updated: minutesAgo(390) },
        { name: "parse", status: "completed", updated: minutesAgo(360) },
        { name: "extraction_assist", status: "completed", updated: minutesAgo(300) },
        { name: "index", status: "completed", updated: minutesAgo(180) },
        { name: "analysis", status: "completed", updated: minutesAgo(60) },
        { name: "report", status: "completed", updated: minutesAgo(30) },
      ],
    },
  ];
}

export function isPreviewId(id) {
  return String(id).startsWith("preview-");
}
