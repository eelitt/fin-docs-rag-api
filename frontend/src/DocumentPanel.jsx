import { useEffect, useRef, useState } from "react";
import { ConfirmDialog } from "./ConfirmDialog";
import { formatBoardWhen, formatUploadedLine } from "./dates";
import { isWaiting, statedValue } from "./fields";
import { COLUMNS, failureGuide } from "./labels";
import { KeyFigures } from "./ReportFields";
import "./DocumentPanel.css";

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

export function DocumentPanel({ document, note, onReport, onReplace, onClose, onRetry, onDelete, retrying }) {
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const panel = useRef(null);
  useEffect(() => {
    const root = panel.current;
    const previous = window.document.activeElement;
    const oldOverflow = window.document.body.style.overflow;
    window.document.body.style.overflow = "hidden";
    root.querySelector(".panel-close").focus();
    return () => {
      window.document.body.style.overflow = oldOverflow;
      previous?.focus();
    };
  }, []);

  function handleKeys(event) {
    if (confirmingDelete) return;
    if (event.key === "Escape") {
      const menu = panel.current.querySelector("details[open]");
      if (menu) {
        menu.querySelector("summary").focus();
        menu.open = false;
      } else onClose();
    }
    if (event.key !== "Tab") return;
    const items = [...panel.current.querySelectorAll("summary, button:enabled, a[href]")].filter(el => el.offsetWidth);
    const first = items[0], last = items.at(-1);
    if (event.shiftKey && event.target === first || !event.shiftKey && event.target === last) {
      event.preventDefault();
      (event.shiftKey ? last : first).focus();
    }
  }

  const progress = panelProgress(document);
  const badge = document.retrying ? "retrying" : currentStageState(document);
  const guide = failureGuide(document);
  const ready = document.status === "completed";
  const fields = document.report?.fields || document.fields;
  const hasAnalysis = Boolean(document.report || Object.keys(fields || {}).length);
  const product = statedValue(fields?.product_name);
  const isin = statedValue(fields?.isin);
  const summary = document.report?.summary?.[0];

  return (
    <>
      <div className="detail-backdrop" onClick={onClose} />
      <aside ref={panel} className="document-panel" role="dialog" aria-modal="true" aria-label="Document details" onKeyDown={handleKeys}>
        <header className="panel-header">
          <div className="panel-breadcrumb">
            <span>Processing board</span>
            <span>/</span>
            <strong>Document details</strong>
          </div>
          {!document.predefined && (
            <details className="panel-menu" onBlur={event => {
              if (!event.currentTarget.contains(event.relatedTarget)) event.currentTarget.open = false;
            }}>
              <summary aria-label="Document actions">⋯</summary>
              <button disabled={retrying} onClick={() => setConfirmingDelete(true)}>Delete document</button>
            </details>
          )}
          <button type="button" className="panel-close" onClick={onClose} aria-label="Close document details">
            ×
          </button>
        </header>
        <div className="panel-body">
          <div className="detail-document-header">
            <div className="detail-file-icon">PDF</div>
            <div className="detail-document-title">
              <h2>{ready && product ? product : document.name}</h2>
              <p>{ready && product ? document.name + " · " : ""}{formatSize(document.size)}</p>
              {ready && isin && <p>{isin}</p>}
            </div>
          </div>
          <div className="detail-status-line">
            <StatusBadge status={badge} />
            <span>{formatUploadedLine(document.started)}</span>
          </div>
          {guide ? <p className="detail-error"><strong>{guide.short}</strong> {guide.detail}</p> : null}
          {note && <p className="detail-error" role="alert">{note}</p>}
          {guide && document.report && <p>The previous report is still available.</p>}
          {ready && fields && <KeyFigures fields={fields} />}
          {ready && summary && <section className="detail-section">
            <SectionHeading title="Summary" />
            <p className="panel-summary">{summary}</p>
          </section>}
          {ready && !document.report && <p>The full report is unavailable.</p>}
          {!guide && !ready && <section className="detail-section">
            <SectionHeading title={progressTitle(document)} action={progress == null ? "" : `${progress}%`} />
            {progress == null ? (!isWaiting(document) && <progress aria-label="Processing" />) : <div className="detail-progress-track">
              <div className="detail-progress-fill" style={{ width: `${progress ?? 0}%` }} />
            </div>}
            <div className="progress-caption">
              <span>{progressCaption(document)}</span>
            </div>
          </section>}
          <Disclosure defaultOpen={!ready} key={`${ready}:${Boolean(guide)}`} title="Processing history">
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
                      <p>{state === "completed" ? "Completed" : state === "failed" ? guide?.short : state === "unknown" ? "No recorded result" : state === "retrying" ? "Retrying automatically" : state === "active" ? description : state === "queued" ? "Queued" : "Pending"}</p>
                    </div>
                  </div>
                );
              })}
            </div>
          </Disclosure>
          {guide && document.failed_job_id && (
            <a className="failure-link" href={`#eval/jobs/${encodeURIComponent(document.failed_job_id)}`}>View failure</a>
          )}
          <Disclosure key={`${document.id}:info`} title="Document information">
            <div className="metadata-grid">
              <Metadata label="File size" value={formatSize(document.size)} />
              <Metadata label="File format" value="PDF document" />
              <Metadata label="File name" value={document.name} />
              <Metadata label="Document ID" value={document.id} />
            </div>
          </Disclosure>
        </div>
        {(guide?.retry || guide?.replace || hasAnalysis) && <footer className="panel-footer">
          {guide?.replace && <button className="panel-primary-button" onClick={onReplace}>Upload another PDF</button>}
          {guide?.retry ? (
            <button
              type="button"
              className="panel-primary-button"
              onClick={() => onRetry(document.id)}
              disabled={retrying}
            >
              {retrying ? "Retrying…" : guide.caption}
            </button>
          ) : null}
          {hasAnalysis ? (
            <button
              type="button"
              className={guide ? "panel-quiet-button" : "panel-primary-button"}
              onClick={onReport}
            >
              {!document.report ? "View extracted fields" : !ready ? "Open previous report" : "Open full report →"}
            </button>
          ) : null}
        </footer>}
      </aside>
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

function StatusBadge({ status }) {
  const labels = {
    completed: "Completed",
    active: "In progress",
    queued: "Queued",
    pending: "Pending",
    failed: "Failed",
    retrying: "Retrying automatically",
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

function Disclosure({ title, children, defaultOpen = false }) {
  const [open, setOpen] = useState(defaultOpen);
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

function Metadata({ label, value }) {
  if (!value) return null;
  return <div className="metadata-item"><span>{label}</span><strong>{value}</strong></div>;
}

function progressTitle(document) {
  const column = COLUMNS.find(([id]) => id === document.column);
  return column ? column[1] : "Progress";
}

function panelProgress(document) {
  if (isWaiting(document) || document.retrying) return null;
  if (document.status === "completed") return 100;
  if (typeof document.progress === "number") return Math.round(document.progress * 100);
  return null;
}

function progressCaption(document) {
  const guide = failureGuide(document);
  if (guide) return guide.caption;
  if (document.retrying) return "No action needed.";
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
  if (index === current) {
    if (document.retrying) return "retrying";
    if (document.status === "completed") return "completed";
    if (document.status === "failed") return "failed";
    if (isWaiting(document)) return "queued";
    return "active";
  }
  if (index > current) return "pending";
  if (columnId === "Uploaded" && document.started) return "completed";
  const last = document.history?.filter((item) => STAGE_COLUMN[item.name] === columnId).at(-1);
  return ["finished", "completed"].includes(last?.status) ? "completed" : "unknown";
}

function marker(state) {
  if (state === "completed") return "✓";
  if (state === "active" || state === "retrying") return "◌";
  if (state === "failed") return "!";
  return "";
}

function stageWhen(document, columnId, state) {
  if (["pending", "unknown", "queued"].includes(state)) return "";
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

function formatSize(bytes) {
  if (typeof bytes !== "number" || !Number.isFinite(bytes)) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}
