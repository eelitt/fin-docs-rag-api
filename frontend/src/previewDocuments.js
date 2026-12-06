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
      fields: pharosFields(),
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
      fields: shortRateFields(),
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
      fields: shortRateFields(),
      report: {
        summary: [
          "The document states an ongoing cost of 0,30 %, a risk indicator of määritetty 2, and a recommended holding period of 1 vuosi.",
        ],
        fields: shortRateFields(),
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

function stated(quote, number) {
  return number == null ? { state: "stated", quote } : { state: "stated", quote, number };
}

function absent() {
  return { state: "not_stated" };
}

function outcome(amountQuote, amountNumber, returnQuote, returnNumber) {
  return {
    amount: stated(amountQuote, amountNumber),
    annual_return: stated(returnQuote, returnNumber),
  };
}

function shortRateFields() {
  return {
    product_name: stated("Sijoitusrahasto LähiTapiola Lyhytkorko (A)"),
    manufacturer: stated("Seligson & Co Rahastoyhtiö Oyj"),
    isin: stated("FI0008804729"),
    kid_date: stated("15.6.2026"),
    share_class: absent(),
    benchmark: absent(),
    intended_investor: absent(),
    depositary: stated("OP Säilytys Oy"),
    investor_compensation: stated("ei ole Sijoittajien korvausrahaston suojaa"),
    sri: stated("määritetty 2", 2),
    holding_period: stated("Suositeltu sijoitusaika: 1 vuosi", 1),
    ongoing_charge: stated("0,30 %", 0.3),
    entry_cost: stated("0 EUR", 0),
    exit_cost: stated("0 EUR", 0),
    transaction_cost: stated("0,07 %", 0.07),
    performance_fee: stated("0 EUR", 0),
    minimum_return: stated(
      "Vähimmäistuottoa ei ole taattu. Sijoittaja voi menettää sijoituksensa kokonaan tai osittain.",
    ),
    performance_scenarios: {
      1: {
        example_amount: stated("EUR 10 000", 10000),
        stress: outcome("9 620 EUR", 9620, "-3,76 %", -3.76),
        unfavourable: outcome("9 630 EUR", 9630, "-3,71 %", -3.71),
        moderate: outcome("10 060 EUR", 10060, "0,57 %", 0.57),
        favourable: outcome("10 580 EUR", 10580, "5,79 %", 5.79),
        total_cost: stated("37 EUR", 37),
        cost_impact: stated("0,4 %", 0.4),
      },
    },
  };
}

function pharosFields() {
  return {
    product_name: stated("Sijoitusrahasto Seligson & Co Pharos (A)"),
    manufacturer: absent(),
    isin: stated("FI0008801907"),
    kid_date: absent(),
    share_class: absent(),
    benchmark: absent(),
    intended_investor: absent(),
    depositary: absent(),
    investor_compensation: absent(),
    sri: absent(),
    holding_period: absent(),
    ongoing_charge: stated("0,53 %", 0.53),
    entry_cost: absent(),
    exit_cost: stated("normaalisti 0 %, mutta 0,50 % jos sijoitusaika alle 180 päivää."),
    transaction_cost: stated("0,04 %", 0.04),
    performance_fee: absent(),
    minimum_return: absent(),
    performance_scenarios: {
      1: {
        example_amount: absent(),
        stress: outcome("5 770 EUR", 5770, "-42,33 %", -42.33),
        unfavourable: outcome("8 890 EUR", 8890, "-11,13 %", -11.13),
        moderate: outcome("10 540 EUR", 10540, "5,40 %", 5.4),
        favourable: outcome("12 610 EUR", 12610, "26,06 %", 26.06),
        total_cost: stated("57 EUR", 57),
        cost_impact: stated("0,6 %", 0.6),
      },
      5: {
        example_amount: absent(),
        stress: outcome("5 890 EUR", 5890, "-10,05 %", -10.05),
        unfavourable: outcome("10 850 EUR", 10850, "1,65 %", 1.65),
        moderate: outcome("13 490 EUR", 13490, "6,18 %", 6.18),
        favourable: outcome("15 150 EUR", 15150, "8,66 %", 8.66),
        total_cost: stated("391 EUR", 391),
        cost_impact: stated("0,6 %", 0.6),
      },
    },
  };
}
