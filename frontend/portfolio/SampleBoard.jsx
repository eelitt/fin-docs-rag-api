import React, { useEffect, useRef, useState } from "react";
import { ProcessingBoard } from "../src/ProcessingBoard";
import { ReportPage } from "../src/ReportPage";
import { Citation } from "../src/ReportFields";
import { FIGURES } from "../src/labels";
import { reportValue } from "../src/fields";
import { funds } from "../src/snapshot/sheet.json";
import { sources } from "../src/snapshot/manifest.json";
import report from "../src/snapshot/report.json";
import chat from "../src/snapshot/conversation.json";
import { advance, initialSamples, sampleDocument, STAGE_MS } from "./samples";

function withReport(doc) {
  if (doc.status !== "completed") return doc;
  const fund = funds.find(f => f.isin === doc.id);
  if (!fund) return { ...doc, report, report_version: 1, sourceLabel: "Synthetic PDF" };
  const { isin, product, ...figures } = fund;
  const fields = {
    ...figures,
    isin: { state: "stated", quote: isin },
    product_name: { state: "stated", quote: sources[isin].title },
  };
  return { ...doc, report: { fields, summary: [] }, report_version: 1, sourceLabel: "Public PDF snapshot" };
}

function fieldAnswer(question, cell) {
  return { question, answer: reportValue(cell), citation: cell?.citation };
}

function SampleChat({ document, prompt, visible }) {
  const [draft, setDraft] = useState(null);
  const [thread, setThread] = useState([]);
  const log = useRef(null);
  const example = document.report === report;
  const choices = example ? chat.map(([question, answer]) => ({ question, answer })) :
    FIGURES.map(([key, label]) => fieldAnswer("What is the " + label.toLowerCase() + "?", document.report.fields[key]));
  useEffect(() => {
    if (prompt) setDraft(fieldAnswer(prompt.text, prompt.cell));
  }, [prompt]);
  useEffect(() => {
    if (visible && thread.length) log.current.scrollTop = log.current.scrollHeight;
  }, [thread, visible]);
  return <aside className="report-chat" hidden={!visible} aria-label="Ask this document">
    <header>
      <h2>Ask this document</h2>
      <p>Choose an example or use Ask about this in the report. This demo uses saved answers.</p>
    </header>
    <div className="chat-log" ref={log} role="log" aria-label="Conversation">
      {thread.map((turn, i) => <div className="chat-turn" key={i}>
        <p className="chat-user">{turn.question}</p>
        <p className="chat-assistant">{turn.answer}</p>
        <Citation citation={turn.citation} />
      </div>)}
      <div className="chat-examples">
        <strong>Suggested questions</strong>
        {choices.filter((_,i) => !example || i !== 1 || thread.some(t => t.question === chat[0][0]))
          .map(turn => <button key={turn.question} onClick={() => setDraft(turn)}>{turn.question}</button>)}
        {thread.length > 0 && <button onClick={() => {setThread([]); setDraft(null);}}>Reset chat</button>}
      </div>
    </div>
    <form onSubmit={event => {
      event.preventDefault();
      if (draft) { setThread([...thread, draft]); setDraft(null); }
    }}>
      <label htmlFor="sample-question">Your question</label>
      <textarea id="sample-question" rows={3} readOnly placeholder="Choose a sample question…" value={draft?.question || ""} />
      <button disabled={!draft}>Send</button>
    </form>
  </aside>;
}

export function SampleBoard({ samples, setSamples, reportId }) {
  const [selected, select] = useState("");
  const [reset, setReset] = useState(0);
  const documents = samples.map(withReport);
  const current = documents.find(d => d.id === reportId);
  const refresh = { last: true };
  const busy = samples.some(d => d.status === "processing" || d.status === "queued");
  useEffect(() => {
    if (!busy) return;
    const timer = setInterval(() => setSamples(advance), STAGE_MS);
    return () => clearInterval(timer);
  }, [busy, setSamples]);
  if (reportId) return <ReportPage key={reportId} document={current} Chat={SampleChat}
    refresh={refresh} onBack={() => { location.hash = "report"; }} />;
  return <ProcessingBoard key={reset} documents={documents} refresh={refresh}
    selected={documents.find(d => d.id === selected)} onSelect={select}
    onSampleUpload={() => setSamples(list => [sampleDocument("sample-" + Date.now(), 0, Date.now()), ...list])}
    onRetry={id => setSamples(list => list.map(d => d.id === id ? sampleDocument(id, 3, Date.now() - 3 * STAGE_MS) : d))}
    onDelete={id => { select(""); setSamples(list => list.filter(d => d.id !== id)); }}
    onRefresh={() => { select(""); setSamples(initialSamples()); setReset(reset + 1); }} />;
}
