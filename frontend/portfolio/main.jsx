import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { AnswerView } from "../src/AnswerView";
import { FieldList } from "../src/FieldList";
import { ReportFields } from "../src/ReportFields";
import { COLUMNS, FIGURES } from "../src/labels";
import { funds } from "../src/snapshot/sheet.json";
import pairs from "../src/snapshot/comparisons.json";
import questions from "../src/snapshot/questions.json";
import report from "../src/snapshot/report.json";
import chat from "../src/snapshot/conversation.json";
import metrics from "../src/snapshot/evaluation.json";
import { sources, date } from "../src/snapshot/manifest.json";
import "../src/styles.css";
import "./portfolio.css";

const repo = "https://github.com/eelitt/fin-docs-rag-api";
const pages = { funds: "Explore funds", answers: "AI answers", report: "Document analysis", engineering: "How it works" };
const tour = [
  ["funds", "Open a fund to inspect its original Finnish figures."],
  ["funds/compare", "Compare two ongoing costs. Try reversing the pair."],
  ["answers/0", "Check the risk rating against the Finnish source on page 2."],
  ["report", "Replay the sample upload and explore a follow-up question."],
  ["answers/2", "See why a request for investment advice stops at routing."],
];

function source(fund) {
  return sources[fund.ongoing_charge.citation.source_id];
}

function name(fund) {
  return source(fund).title.replace(/^(Erikoissijoitusrahasto|Sijoitusrahasto) /, "")
    .replace(/ (\(A\)|2 K)$/, "");
}

function Evidence({ citation }) {
  const doc = sources[citation.source_id];
  return <div className="proof">
    <q lang="fi">{citation.quote}</q>
    <a href={doc.url + "#page=" + citation.page} target="_blank" rel="noreferrer">
      {doc.publisher} · p. {citation.page} ↗
    </a>
    <small>Retrieved {doc.retrieved} · SHA-256 {doc.sha256.slice(0, 12)}…</small>
  </div>;
}

function Funds() {
  const [query, search] = useState("");
  const [a, first] = useState(funds[0].isin);
  const [b, second] = useState(funds[1].isin);
  const visible = funds.filter(f => (name(f) + " " + f.isin).toLowerCase().includes(query.trim().toLowerCase()));
  function picker(label, value, change) {
    const fund = funds.find(f => f.isin === value);
    return <label>{label}<select value={value} onChange={e => change(e.target.value)}>
      {funds.map(f => <option key={f.isin} value={f.isin}>{name(f)} · {f.isin}</option>)}
    </select>
      <strong className="charge">{fund.ongoing_charge.quote}</strong>
      <small lang="fi">{fund.holding_period.quote || "—"}</small>
    </label>;
  }
  return <>
    <h1>Finnish fund explorer</h1>
    <p>Inspect original figures from Finnish key information documents. Historical data only. This is not investment advice.</p>
    <section className="paper" id="compare">
      <h2>Compare ongoing costs</h2>
      <div className="pickers">{picker("First fund", a, first)}{picker("Second fund", b, second)}</div>
      <p aria-live="polite">{a === b ? "Choose two different funds." : pairs[a + "-" + b]}</p>
      <small>Computed in Python from the saved figures. Holding periods may differ.</small>
    </section>
    <div className="filter"><input aria-label="Find a fund" type="search" placeholder="Search by fund or ISIN" value={query} onChange={e => search(e.target.value)} />
      <strong>{visible.length} / {funds.length} share classes</strong></div>
    <div className="cards">{visible.map(f => <details className="paper" key={f.isin}>
      <summary><small>{f.isin}</small><strong>{name(f)}</strong>
        <span>Ongoing cost · {f.ongoing_charge.quote}</span></summary>
      {[...FIGURES, ["entry_cost","Entry cost"], ["exit_cost","Exit cost"], ["product","Product"]].map(([key,label]) =>
        <div key={key}><h3>{label}</h3>{f[key].citation ? <Evidence citation={f[key].citation} /> :
          <p>{f[key].state === "not_stated" ? "Not stated" : "Not extracted"}</p>}</div>)}
      <a href="#funds/compare" onClick={() => first(f.isin)}>Use as first fund ↑</a>
    </details>)}</div>
  </>;
}

const reasons = {
  advice_refused: "The service declined to make a personal investment recommendation.",
  not_in_corpus: "The question falls outside the available document evidence.",
  ungrounded: "Verification failed. The system withheld the proposed answer. The source may still contain the information.",
};

function Answers({ index }) {
  const item = questions[index] || questions[0];
  return <>
    <h1>Inside an AI answer</h1>
    <p>Ten selected recordings from {date}. Choose a question to inspect the actual response and model calls.</p>
    <div className="split">
      <div className="choices">{questions.map((q,i) =>
        <a key={i} href={"#answers/" + i} aria-current={q === item ? "true" : undefined}>
          <small>{q.reason?.replaceAll("_", " ") || "Cited answer"}</small>{q.question}</a>)}</div>
      <section className="paper" id="response">
        <h2>{item.question}</h2>
        <p>{item.answer || reasons[item.reason]}</p>
        {item === questions[0] && <p>The document assigns a risk rating of 2 on a scale of 1–7.</p>}
        {item === questions[1] && <p>The source contradicts the request. It says there is no guaranteed minimum return.</p>}
        {item.citations.map((c,i) => <Evidence citation={c} key={i} />)}
        {item === questions[9] && <p>The model repeated the same sentence. This recording preserves the duplication.</p>}
        <h3>Recorded calls</h3>
        <p className="sequence">{item.trace.children.map(c => c.name).join(" → ")}</p>
        <details><summary>Inspect timing, tokens and estimated cost</summary>
          <AnswerView answer={{trace:item.trace}} /></details>
      </section>
    </div>
  </>;
}

function Report() {
  const [stage, setStage] = useState(0);
  const [turn, setTurn] = useState(0);
  const done = stage === COLUMNS.length - 1;
  return <>
    <h1>From PDF to report</h1>
    <p>Synthetic example · Step through a simulated upload. No file leaves your device.</p>
    <section className="paper">
      <h2>{report.title}</h2>
      <ol className="steps">{COLUMNS.map(([id,label],i) =>
        <li key={id} aria-current={i === stage ? "step" : undefined}>{label}</li>)}</ol>
      <p aria-live="polite">{COLUMNS[stage][2]}</p>
      {!done && <button onClick={() => setStage(stage + 1)}>Next stage →</button>}
      <button onClick={() => {setStage(0);setTurn(0);}}>Restart</button>
    </section>
    {done && <div className="split">
      <section className="paper report-page"><h2>Extracted figures</h2>
        <ReportFields fields={report.fields} summary={report.summary} />
      </section>
      <section className="paper"><h2>Sample conversation</h2>
        <FieldList fields={chat.slice(0,turn + 1).map(([label,value]) => ({label,value}))} />
        {turn < chat.length - 1 && <button onClick={() => setTurn(turn + 1)}>{chat[turn + 1][0]}</button>}
        <button onClick={() => setTurn(0)}>Reset chat</button>
      </section>
    </div>}
  </>;
}

const architecture = [
  ["Route", "steps/route.py", "A router identifies intent and refuses investment advice before retrieval."],
  ["Retrieve", "adapters/search.py", "Azure AI Search combined keywords with embedding similarity. Private searches also checked owner and document scope."],
  ["Calculate", "domain/calculate.py", "Python compared extracted values in percentage points. The demo stores the output for every ordered pair."],
  ["Verify", "domain/verify.py", "Quotes and numerical claims must match evidence. A failed check can withhold an answer even when retrieval succeeded."],
  ["Process PDFs", "worker.py", "Service Bus decoupled uploads from extraction. The worker stored reports and retried jobs. PostgreSQL certificate failures once interrupted processing."],
  ["Evaluate", "eval/", "Golden cases tested routing, retrieval, grading and answers separately, including missing evidence and refusals."],
];

function Engineering() {
  const [active, select] = useState(0);
  const [name,path,text] = architecture[active];
  return <>
    <h1>How it works</h1>
    <p>Explore the original Azure application. Select a component to read its source.</p>
    <section className="paper">
      {architecture.map(([label],i) => <button key={label} aria-pressed={i === active} onClick={() => select(i)}>{label}</button>)}
      <h2>{name}</h2><p>{text}</p>
      <a href={repo + "/tree/azure-source-2026-12-22/src/fin_docs_rag/" + path}>View implementation ↗</a>
    </section>
    <section className="paper">
      <h2>Historical MLflow evaluation</h2>
      <p>{metrics.date} · Evaluation set v{metrics.version} · {metrics.items} cases</p>
      <FieldList fields={[
        {label:"Routing checks passed",value:metrics.routingPassed},
        {label:"Answer checks passed",value:metrics.answeringPassed},
        {label:"Failures recorded",value:metrics.failures},
        {label:"Retrieval hit rate at " + metrics.k,value:metrics.hitRate * 100 + "%"},
      ]} />
      <p>Retrieval measures whether a relevant passage appeared among the top eight results on retrieval cases. A hit does not establish a correct answer. This run predates the December recordings.</p>
    </section>
    <section className="paper"><h2>Retiring the cloud deployment</h2>
      <p>Before the Azure trial expired, we saved the public evidence and precomputed comparisons to remove the need for hosted search and database services. GitHub Pages serves the snapshot. The original backend remains available for review.</p>
      <a href={repo + "/blob/main/docs/03-architecture.md"}>Architecture and operations ↗</a>
    </section>
  </>;
}

function App() {
  const [hash,setHash] = useState(location.hash);
  const [step,setStep] = useState(-1);
  const [page,detail] = hash.slice(1).split("/");
  useEffect(() => {
    function update() { setHash(location.hash); }
    window.addEventListener("hashchange",update);
    return () => window.removeEventListener("hashchange",update);
  },[]);
  useEffect(() => {
    window.scrollTo(0,0);
    if (page === "answers" && detail && innerWidth < 760 && step < 0) document.getElementById("response").scrollIntoView();
    if (detail === "compare" && step < 0) document.getElementById("compare")?.scrollIntoView();
  },[hash,step]);
  function go(i) {
    setStep(i);
    if (tour[i]) location.hash = tour[i][0];
  }
  return <div className="portfolio">
    <header><nav><strong>FinDocs</strong>
      {Object.entries(pages).map(([id,label]) => <a key={id} href={"#" + id} onClick={() => setStep(-1)}
        aria-current={(page || "funds") === id ? "page" : undefined}>{label}</a>)}
      <button onClick={() => go(0)}>{step < 0 ? "Take the 90s tour" : "Restart tour"}</button>
    </nav></header>
    <main>
      <div className="stamp">Interactive demo · Snapshot {date} · No live AI</div>
      {tour[step] && <aside className="paper">{step + 1} / 5 · {tour[step][1]}
        <button onClick={() => go(step === 4 ? -1 : step + 1)}>{step === 4 ? "Finish" : "Next →"}</button>
        <button onClick={() => go(-1)}>Skip</button></aside>}
      {page === "answers" ? <Answers index={Number(detail)} /> : page === "report" ? <Report /> :
        page === "engineering" ? <Engineering /> : <Funds />}
      <footer><a href={repo}>Source on GitHub ↗</a> · Independent portfolio project · No bank affiliation</footer>
    </main>
  </div>;
}

createRoot(document.getElementById("root")).render(<App />);
