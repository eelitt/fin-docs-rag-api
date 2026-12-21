import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ConfirmDialog } from "./ConfirmDialog";
import { formatBoardWhen, formatUploadedLine } from "./dates";
import { fieldEntries, isWaiting, minimumReturn, scenarioGroups, stateLabel } from "./fields";
import { COLUMNS, STAGE_LABELS, failureGuide } from "./labels";
import { authHeaders } from "./session";
import "./DocumentPanel.css";

const CHAT_EXAMPLES = [
  { label: "A report field", question: "What is the ongoing cost?" },
  { label: "A follow-up", question: "And the holding period?" },
  { label: "Another fund", question: "What is the ongoing cost of FI0008804687?" },
  { label: "Advice", question: "Should I buy this fund?" },
];

const CHAT_REASONS = {
  out_of_context: "That question is about another fund or another document.",
  not_in_corpus: "This report and this document do not state that.",
  advice_refused: "This question asks for investment advice.",
  ungrounded: "The answer could not be tied to a quote in this document.",
};

const CHAT_ERRORS = {
  rate_limited: "The question limit for this chat is used up. Try again later.",
  unavailable: "The question could not be answered just now.",
  unauthorized: "Sign in again to ask about this report.",
  not_found: "This report is no longer available.",
};

const STAGE_COLUMN = {
  uploaded: "Uploaded",
  queued: "Uploaded",
  intake: "Extraction",
  parse: "Extraction",
  extraction_assist: "Extraction",
  index: "Preparation and indexing",
  analysis: "Analysis",
  report: "Review",
};

export function DocumentPanel({ document, onClose, onRetry, onDelete, onReportUpdate, retrying, user }) {
  const [reportOpen, setReportOpen] = useState(false);
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const [seenId, setSeenId] = useState(document?.id);
  const [question, setQuestion] = useState("");
  const [thread, setThread] = useState([]);
  const [asking, setAsking] = useState(false);
  const [chatNote, setChatNote] = useState("");
  const [signInNote, setSignInNote] = useState("");
  const backRef = useRef(null);
  const askSeq = useRef(0);
  const version = document?.report_version;
  const [seenVersion, setSeenVersion] = useState(version);
  if (document?.id !== seenId) {
    setSeenId(document?.id);
    setSeenVersion(version);
    setReportOpen(false);
    setConfirmingDelete(false);
    setQuestion("");
    setThread([]);
    setAsking(false);
    setChatNote("");
    setSignInNote("");
    askSeq.current += 1;
  } else if (version !== seenVersion) {
    setSeenVersion(version);
    if (reportOpen) {
      setQuestion("");
      setThread([]);
      setAsking(false);
      setChatNote(version && seenVersion ? "The report was updated." : "");
      askSeq.current += 1;
    }
  }
  useEffect(() => {
    if (!reportOpen || confirmingDelete) return undefined;
    const root = window.document.querySelector(".report-modal");
    backRef.current?.focus();
    function onKey(event) {
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        closeReport();
        return;
      }
      if (event.key !== "Tab" || !root) return;
      const items = [...root.querySelectorAll("button, a, input, select, textarea, [tabindex]:not([tabindex='-1'])")];
      if (!items.length) return;
      const first = items[0];
      const last = items[items.length - 1];
      if (event.shiftKey && window.document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && window.document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }
    window.document.addEventListener("keydown", onKey);
    return () => window.document.removeEventListener("keydown", onKey);
  }, [reportOpen, confirmingDelete]);
  if (!document) return null;
  const progress = panelProgress(document);
  const badge = document.retrying ? "retrying" : currentStageState(document);
  const activity = activityItems(document);
  const reportFields = document.report?.fields || document.fields;
  const fields = fieldEntries(reportFields);
  const groups = scenarioGroups(reportFields);
  const minimum = minimumReturn(reportFields);
  const summary = document.report?.summary || [];
  const hasAnalysis = fields.length > 0 || summary.length > 0 || groups.length > 0 || Boolean(minimum);
  const guide = failureGuide(document);
  const canChat = Boolean(document.report && version);
  const analysis = (
    <Analysis
      summary={summary}
      fields={fields}
      groups={groups}
      minimum={minimum}
      hasAnalysis={hasAnalysis}
      onAsk={canChat ? fillQuestion : undefined}
    />
  );

  function closeReport() {
    askSeq.current += 1;
    setReportOpen(false);
    setQuestion("");
    setThread([]);
    setAsking(false);
    setChatNote("");
  }

  function fillQuestion(text) {
    setQuestion(text);
  }

  async function sendQuestion(event) {
    event.preventDefault();
    const asked = question.trim();
    if (!asked || asking || !canChat) return;
    const seq = askSeq.current + 1;
    askSeq.current = seq;
    setAsking(true);
    setChatNote("");
    const history = thread.slice(-6).map((item) => ({
      question: item.question,
      answer: Array.from(item.answer).slice(0, 2000).join(""),
    }));
    try {
      const response = await fetch(`/documents/${document.id}/chat`, {
        method: "POST",
        headers: { "content-type": "application/json", ...authHeaders(user) },
        body: JSON.stringify({ question: asked, history, report_version: version }),
      });
      const body = await response.json().catch(() => ({}));
      if (seq !== askSeq.current) return;
      if (response.status === 401) {
        closeReport();
        setSignInNote(CHAT_ERRORS.unauthorized);
        return;
      }
      if (response.status === 404) {
        closeReport();
        return;
      }
      if (response.status === 409 && body.error === "report_updated") {
        onReportUpdate(document.id, body.report, body.report_version);
        return;
      }
      if (!response.ok) {
        setChatNote(CHAT_ERRORS[body.error] || CHAT_ERRORS.unavailable);
        setQuestion("");
        return;
      }
      const answer = body.answer || CHAT_REASONS[body.reason] || "This report and this document do not state that.";
      setThread((current) => [
        ...current,
        {
          question: asked,
          answer,
          quote: body.citations?.[0]?.quote || "",
          source: body.answer ? body.source || "" : "",
        },
      ]);
      setQuestion("");
    } catch {
      if (seq !== askSeq.current) return;
      setChatNote(CHAT_ERRORS.unavailable);
      setQuestion("");
    } finally {
      if (seq === askSeq.current) setAsking(false);
    }
  }

  return (
    <>
      <div className="detail-backdrop" onClick={onClose} />
      <aside className="document-panel">
        <header className="panel-header">
          <div className="panel-breadcrumb">
            <span>Processing board</span>
            <span>/</span>
            <strong>Document details</strong>
          </div>
          <button type="button" className="panel-close" onClick={onClose} aria-label="Close document details">
            ×
          </button>
        </header>
        <div className="panel-body">
          <div className="detail-document-header">
            <div className="detail-file-icon">PDF</div>
            <div className="detail-document-title">
              <div className="detail-eyebrow">DOCUMENT DETAILS</div>
              <h2>{document.name}</h2>
              {document.type ? <p>{document.type}</p> : null}
            </div>
          </div>
          <div className="detail-status-line">
            <StatusBadge status={badge} />
            <span>{formatUploadedLine(document.started)}</span>
          </div>
          {guide ? <p className="detail-error">{guide.detail}</p> : null}
          {signInNote ? <p className="detail-error">{signInNote}</p> : null}
          <section className="detail-section">
            <SectionHeading title={progressTitle(document)} action={progress == null ? "" : `${progress}%`} />
            <div className="detail-progress-track">
              <div className="detail-progress-fill" style={{ width: `${progress ?? 0}%` }} />
            </div>
            <div className="progress-caption">
              <span>{progressCaption(document)}</span>
            </div>
          </section>
          <Disclosure key={`${document.id}:timeline`} title="Processing timeline">
            <div className="processing-timeline">
              {COLUMNS.map(([id, title, description]) => {
                const state = stageState(document, id);
                return (
                  <div className={`timeline-stage ${state}`} key={id}>
                    <div className="timeline-marker">{marker(state)}</div>
                    <div className="timeline-content">
                      <div className="timeline-title-row">
                        <strong>{title}</strong>
                        <span>{stageWhen(document, id, state)}</span>
                      </div>
                      <p>{description}</p>
                    </div>
                  </div>
                );
              })}
            </div>
          </Disclosure>
          <Disclosure key={`${document.id}:info`} title="Document information">
            <div className="metadata-grid">
              <Metadata label="File size" value={formatSize(document.size)} />
              <Metadata label="File format" value="PDF document" />
              {document.type ? <Metadata label="Document type" value={document.type} /> : null}
              <Metadata label="Document ID" value={document.id} />
            </div>
          </Disclosure>
          {activity.length ? (
            <Disclosure key={`${document.id}:activity`} title="Recent activity">
              {activity.map((item) => (
                <div className="activity-item" key={`${item.title}-${item.time}`}>
                  <div className={`activity-dot ${item.status}`} />
                  <div>
                    <strong>{item.title}</strong>
                    {item.detail ? <p>{item.detail}</p> : null}
                    <span>{formatBoardWhen(item.time)}</span>
                  </div>
                </div>
              ))}
            </Disclosure>
          ) : null}
        </div>
        <footer className="panel-footer">
          {guide?.retry ? (
            <button
              type="button"
              className="panel-primary-button"
              onClick={() => onRetry(document.id)}
              disabled={retrying}
            >
              {retrying ? "Retrying…" : "Retry"}
            </button>
          ) : null}
          {hasAnalysis ? (
            <button
              type="button"
              className={guide?.retry ? "panel-quiet-button" : "panel-primary-button"}
              onClick={() => setReportOpen(true)}
            >
              View full details →
            </button>
          ) : null}
          <button
            type="button"
            className="panel-danger-button"
            disabled={retrying}
            onClick={() => setConfirmingDelete(true)}
          >
            Delete
          </button>
        </footer>
      </aside>
      {reportOpen
        ? createPortal(
            <div className="report-backdrop">
              <div
                className="document-panel report-modal"
                role="dialog"
                aria-modal="true"
                aria-labelledby="report-title"
              >
                <header className="report-header">
                  <h2 id="report-title">{document.name}</h2>
                  <button
                    type="button"
                    className="panel-quiet-button"
                    ref={backRef}
                    onClick={closeReport}
                  >
                    Back to overview
                  </button>
                </header>
                <div className="panel-body">
                  <h3 className="report-kicker">Analysis</h3>
                  {analysis}
                  {canChat ? (
                    <ReportChat
                      question={question}
                      thread={thread}
                      asking={asking}
                      note={chatNote}
                      onQuestion={setQuestion}
                      onSend={sendQuestion}
                    />
                  ) : hasAnalysis ? (
                    <p className="chat-wait">Questions open when the report is ready.</p>
                  ) : null}
                </div>
              </div>
            </div>,
            window.document.body,
          )
        : null}
      {confirmingDelete ? (
        <ConfirmDialog
          name={document.name}
          onCancel={() => setConfirmingDelete(false)}
          onConfirm={() => {
            setConfirmingDelete(false);
            onDelete(document.id);
          }}
        />
      ) : null}
    </>
  );
}

function Analysis({ summary, fields, groups, minimum, hasAnalysis, onAsk }) {
  if (!hasAnalysis) return <p className="detail-empty">No analysis yet.</p>;
  return (
    <>
      {summary.map((sentence) => (
        <p className="analysis-sentence" key={sentence}>
          {sentence}
        </p>
      ))}
      {fields.length ? (
        <div className="metadata-grid">
          {fields.map((field) => (
            <Metadata
              key={field.label}
              label={field.label}
              value={field.value || stateLabel(field.state)}
              onAsk={onAsk ? () => onAsk(`What is the ${field.label.toLowerCase()}?`) : undefined}
            />
          ))}
        </div>
      ) : null}
      {groups.length || minimum ? (
        <div className="scenario-block">
          <h4>Performance scenarios</h4>
          {groups.map((group) => (
            <div className="scenario-group" key={group.year}>
              <h5>{group.title}</h5>
              {group.example ? (
                <Metadata
                  label="Example amount"
                  value={group.example}
                  onAsk={onAsk ? () => onAsk(`What is the ${group.title} example amount?`) : undefined}
                />
              ) : null}
              <div className="scenario-table">
                {group.columns.map((column) => (
                  <button
                    type="button"
                    className="scenario-column"
                    key={column.label}
                    onClick={onAsk ? () => onAsk(`What is the ${group.title} ${column.label.toLowerCase()} return?`) : undefined}
                  >
                    <span>{column.label}</span>
                    <strong>{column.amount}</strong>
                    <em>{column.annualReturn}</em>
                  </button>
                ))}
              </div>
              <div className="metadata-grid">
                <Metadata
                  label="Total cost"
                  value={group.totalCost}
                  onAsk={onAsk ? () => onAsk(`What is the ${group.title} total cost?`) : undefined}
                />
                <Metadata
                  label="Cost impact"
                  value={group.costImpact}
                  onAsk={onAsk ? () => onAsk(`What is the ${group.title} cost impact?`) : undefined}
                />
              </div>
            </div>
          ))}
          {minimum ? <p className="analysis-sentence">{minimum}</p> : null}
        </div>
      ) : null}
    </>
  );
}

function ReportChat({ question, thread, asking, note, onQuestion, onSend }) {
  return (
    <section className="report-chat">
      <h3 className="report-kicker">Questions</h3>
      <p className="chat-hint">Ask about this report. Do not type personal data.</p>
      {note ? <p className="chat-note" role="status">{note}</p> : null}
      <div className="chat-examples">
        {CHAT_EXAMPLES.map((example) => (
          <button key={example.label} type="button" className="panel-quiet-button" onClick={() => onQuestion(example.question)}>
            {example.label}
          </button>
        ))}
      </div>
      <div className="chat-thread">
        {thread.map((item, index) => (
          <div className="chat-turn" key={`${item.question}-${index}`}>
            <p className="chat-user">{item.question}</p>
            <p className="chat-assistant">{item.answer}</p>
            {item.quote ? <p className="chat-quote">{item.quote}</p> : null}
            {item.source ? <p className="chat-source">{item.source === "report" ? "From the report" : "From the document"}</p> : null}
          </div>
        ))}
      </div>
      <form onSubmit={onSend}>
        <label htmlFor="report-question">Question</label>
        <textarea
          id="report-question"
          value={question}
          maxLength={1000}
          onChange={(event) => onQuestion(event.target.value)}
        />
        <button type="submit" className="panel-primary-button" disabled={asking || !question.trim()}>
          {asking ? "Asking…" : "Send"}
        </button>
      </form>
    </section>
  );
}

function StatusBadge({ status }) {
  const labels = {
    completed: "Completed",
    active: "In progress",
    queued: "Queued",
    pending: "Pending",
    failed: "Failed",
    retrying: "Retrying",
  };
  return (
    <span className={`detail-status ${status}`}>
      <span className="status-indicator" />
      {labels[status]}
    </span>
  );
}

function SectionHeading({ title, action }) {
  return (
    <div className="detail-section-heading">
      <h3>{title}</h3>
      {action ? <span>{action}</span> : null}
    </div>
  );
}

function Disclosure({ title, children }) {
  const [open, setOpen] = useState(false);
  return (
    <section className={`detail-section${open ? " is-open" : ""}`}>
      <button
        type="button"
        className="detail-section-heading disclosure"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
      >
        <h3>{title}</h3>
        <span className={`chevron${open ? " open" : ""}`} aria-hidden="true" />
      </button>
      {open ? children : null}
    </section>
  );
}

function Metadata({ label, value, onAsk }) {
  if (!value) return null;
  const body = (
    <>
      <span>{label}</span>
      <strong>{value}</strong>
    </>
  );
  if (!onAsk) {
    return <div className="metadata-item">{body}</div>;
  }
  return (
    <button type="button" className="metadata-item metadata-ask" onClick={onAsk}>
      {body}
    </button>
  );
}

function progressTitle(document) {
  const column = COLUMNS.find(([id]) => id === document.column);
  return column ? column[1] : "Progress";
}

function panelProgress(document) {
  if (document.status === "completed") return 100;
  if (typeof document.progress === "number") return Math.round(document.progress * 100);
  return null;
}

function progressCaption(document) {
  const guide = failureGuide(document);
  if (guide) return guide.caption;
  if (document.status === "completed") return "Processing complete";
  if (isWaiting(document)) return "Waiting to be processed";
  const column = COLUMNS.find(([id]) => id === document.column);
  return column?.[2] || "Processing document";
}

function currentStageState(document) {
  return stageState(document, document.column);
}

function stageState(document, columnId) {
  const ids = COLUMNS.map(([id]) => id);
  const current = ids.indexOf(document.column);
  const index = ids.indexOf(columnId);
  if (document.status === "completed") return "completed";
  if (index < current) return "completed";
  if (index === current) {
    if (document.status === "failed") return "failed";
    if (isWaiting(document)) return "queued";
    return "active";
  }
  return "pending";
}

function marker(state) {
  if (state === "completed") return "✓";
  if (state === "active") return "◌";
  if (state === "failed") return "!";
  return "";
}

function stageWhen(document, columnId, state) {
  if (state === "pending" || state === "queued") return "Waiting";
  const stamp = stampFor(document, columnId);
  if (stamp) return formatBoardWhen(stamp);
  if (state === "active") return "In progress";
  return "";
}

function stampFor(document, columnId) {
  if (columnId === "Uploaded") return document.started;
  if (columnId === "Completed" && document.status === "completed") return document.updated;
  const matches = (document.history || []).filter((item) => STAGE_COLUMN[item.name] === columnId);
  if (matches.length) return matches[matches.length - 1].updated;
  if (document.column === columnId) return document.updated;
  return "";
}

function activityItems(document) {
  const rows = [...(document.history || [])].reverse();
  if (!rows.length) {
    if (!document.started) return [];
    return [
      {
        status: "completed",
        title: "Document uploaded",
        detail: "",
        time: document.started,
      },
    ];
  }
  return rows.map((item) => ({
    status: item.status === "failed" ? "failed" : item.status === "running" || item.status === "retrying" ? "active" : "completed",
    title: activityTitle(item),
    detail: item.status === "failed" ? failureGuide(document)?.short || "" : "",
    time: item.updated,
  }));
}

function activityTitle(item) {
  const name = STAGE_LABELS[item.name] || item.name;
  if (item.status === "completed") return `${name} completed`;
  if (item.status === "failed") return `${name} failed`;
  if (item.status === "running") return `${name} in progress`;
  if (item.status === "retrying") return `${name} retrying`;
  return name;
}

function formatSize(bytes) {
  if (typeof bytes !== "number" || !Number.isFinite(bytes)) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}
