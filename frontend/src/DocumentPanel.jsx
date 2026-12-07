import { useEffect, useRef, useState } from "react";
import { fieldEntries, isWaiting, minimumReturn, scenarioGroups, stateLabel } from "./fields";
import { COLUMNS, STAGE_LABELS, failureGuide } from "./labels";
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

export function DocumentPanel({ document, onClose, onRetry, onDelete, actionNotice, retrying }) {
  const [detailsOpen, setDetailsOpen] = useState(false);
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const [seenId, setSeenId] = useState(document?.id);
  const analysisRef = useRef(null);
  if (document?.id !== seenId) {
    setSeenId(document?.id);
    setDetailsOpen(false);
    setConfirmingDelete(false);
  }
  useEffect(() => {
    if (detailsOpen) analysisRef.current?.scrollIntoView({ block: "nearest" });
  }, [detailsOpen]);
  if (!document) return null;
  const progress = panelProgress(document);
  const badge = currentStageState(document);
  const activity = activityItems(document);
  const reportFields = document.report?.fields || document.fields;
  const fields = fieldEntries(reportFields);
  const groups = scenarioGroups(reportFields);
  const minimum = minimumReturn(reportFields);
  const summary = document.report?.summary || [];
  const hasAnalysis = fields.length > 0 || summary.length > 0 || groups.length > 0 || Boolean(minimum);
  const guide = failureGuide(document);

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
            <span>{uploadedLine(document.started)}</span>
          </div>
          {guide ? <p className="detail-error">{guide.detail}</p> : null}
          <section className="detail-section">
            <SectionHeading title={progressTitle(document)} action={progress == null ? "" : `${progress}%`} />
            <div className="detail-progress-track">
              <div className="detail-progress-fill" style={{ width: `${progress ?? 0}%` }} />
            </div>
            <div className="progress-caption">
              <span>{progressCaption(document)}</span>
            </div>
          </section>
          <section className="detail-section">
            <SectionHeading title="Processing timeline" />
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
          </section>
          <section className="detail-section">
            <SectionHeading title="Document information" />
            <div className="metadata-grid">
              <Metadata label="File size" value={formatSize(document.size)} />
              <Metadata label="File format" value="PDF document" />
              {document.type ? <Metadata label="Document type" value={document.type} /> : null}
              <Metadata label="Document ID" value={document.id} />
            </div>
          </section>
          {activity.length ? (
            <section className="detail-section">
              <SectionHeading title="Recent activity" />
              {activity.map((item) => (
                <div className="activity-item" key={`${item.title}-${item.time}`}>
                  <div className={`activity-dot ${item.status}`} />
                  <div>
                    <strong>{item.title}</strong>
                    {item.detail ? <p>{item.detail}</p> : null}
                    <span>{formatClock(item.time)}</span>
                  </div>
                </div>
              ))}
            </section>
          ) : null}
          {detailsOpen ? (
            <section className="detail-section" ref={analysisRef}>
              <SectionHeading title="Analysis" />
              {hasAnalysis ? (
                <>
                  {summary.map((sentence) => (
                    <p className="analysis-sentence" key={sentence}>
                      {sentence}
                    </p>
                  ))}
                  {fields.length ? (
                    <div className="metadata-grid">
                      {fields.map((field) => (
                        <Metadata key={field.label} label={field.label} value={field.value || stateLabel(field.state)} />
                      ))}
                    </div>
                  ) : null}
                  {groups.length || minimum ? (
                    <div className="scenario-block">
                      <h4>Performance scenarios</h4>
                      {groups.map((group) => (
                        <div className="scenario-group" key={group.year}>
                          <h5>{group.title}</h5>
                          {group.example ? <Metadata label="Example amount" value={group.example} /> : null}
                          <div className="scenario-table">
                            {group.columns.map((column) => (
                              <div className="scenario-column" key={column.label}>
                                <span>{column.label}</span>
                                <strong>{column.amount}</strong>
                                <em>{column.annualReturn}</em>
                              </div>
                            ))}
                          </div>
                          <div className="metadata-grid">
                            <Metadata label="Total cost" value={group.totalCost} />
                            <Metadata label="Cost impact" value={group.costImpact} />
                          </div>
                        </div>
                      ))}
                      {minimum ? <p className="analysis-sentence">{minimum}</p> : null}
                    </div>
                  ) : null}
                </>
              ) : (
                <p className="detail-empty">No analysis yet.</p>
              )}
            </section>
          ) : null}
        </div>
        <footer className="panel-footer">
          {confirmingDelete ? (
            <p className="panel-confirm">
              {`Delete ${document.name}? This removes the PDF and any report.`}
            </p>
          ) : null}
          {actionNotice ? <p className="panel-confirm">{actionNotice}</p> : null}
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
              onClick={() => setDetailsOpen(true)}
            >
              View full details →
            </button>
          ) : null}
          <button
            type="button"
            className="panel-quiet-button"
            disabled={retrying}
            onClick={() => {
              if (!confirmingDelete) {
                setConfirmingDelete(true);
                return;
              }
              onDelete(document.id);
            }}
          >
            Delete
          </button>
        </footer>
      </aside>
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

function Metadata({ label, value }) {
  if (!value) return null;
  return (
    <div className="metadata-item">
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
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
  if (stamp) return formatClock(stamp);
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
    status: item.status === "failed" ? "failed" : item.status === "running" ? "active" : "completed",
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
  return name;
}

function uploadedLine(value) {
  const date = parsed(value);
  if (!date) return "Uploaded";
  const time = date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  if (date.toDateString() === new Date().toDateString()) return `Uploaded today at ${time}`;
  return `Uploaded ${date.toLocaleDateString()}`;
}

function formatClock(value) {
  const date = parsed(value);
  if (!date) return value || "";
  return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function parsed(value) {
  if (!value) return null;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return null;
  return date;
}

function formatSize(bytes) {
  if (typeof bytes !== "number" || !Number.isFinite(bytes)) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}
