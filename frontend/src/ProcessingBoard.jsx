import { useLayoutEffect, useRef, useState } from "react";
import { DocumentPanel } from "./DocumentPanel";
import { barWidth, isMoving, isWaiting, progressPercent } from "./fields";
import { COLUMNS, failureGuide } from "./labels";
import { useBoardMotion } from "./useBoardMotion";
import "./ProcessingBoard.css";

const ACCENTS = ["#DCE9F9", "#E8E2F8", "#F8EBD9", "#DDF0E9", "#E4E9FB", "#EFE5FA", "#DDF0EA", "#E0F0E5"];

export function ProcessingBoard({
  documents,
  selected,
  onSelect,
  onUpload,
  uploadError,
  uploadingName,
  onRetry,
  onDelete,
  actionNotice,
  retryingId,
}) {
  const fileRef = useRef(null);
  const motion = useBoardMotion(documents);
  const inProgress = documents.filter((item) => isMoving(item) && !isWaiting(item)).length;
  const completed = documents.filter((item) => item.status === "completed").length;
  const attention = documents.filter((item) => item.status === "failed").length;

  function chooseFile(event) {
    const file = event.target.files?.[0];
    if (file) onUpload(file);
    event.target.value = "";
  }

  function openPicker() {
    if (uploadingName) return;
    fileRef.current?.click();
  }

  return (
    <main className="board-page">
      <div className="page-content">
        <div className="page-heading">
          <div>
            <div className="eyebrow">Document management</div>
            <h1>Processing board</h1>
            <p>Monitor your documents as they move through the AI processing pipeline.</p>
          </div>
          <div className="upload-slot">
            <input ref={fileRef} type="file" accept="application/pdf,.pdf" onChange={chooseFile} />
            <button
              type="button"
              className="upload-button"
              onClick={openPicker}
              disabled={Boolean(uploadingName)}
              aria-busy={Boolean(uploadingName)}
            >
              {uploadingName ? "Uploading…" : <><span>＋</span> Upload document</>}
            </button>
            <p className="upload-note">PDF only, up to 15 MB. Upload a public or synthetic document.</p>
            <p className="upload-note" aria-live="polite">{uploadingName ? `${uploadingName} — upload started. Checking and storing the PDF. The card appears when that finishes. A large PDF can take about a minute.` : ""}</p>
            {uploadError ? <p className="error">{uploadError}</p> : null}
          </div>
        </div>
        <div className="stats-grid">
          <StatCard label="Total documents" value={documents.length} description="Across your workspace" icon="▤" tone="blue" />
          <StatCard label="In progress" value={inProgress} description="Currently being processed" icon="◷" tone="purple" />
          <StatCard label="Completed" value={completed} description="Successfully processed" icon="✓" tone="green" />
          <StatCard label="Needs attention" value={attention} description="Retry or delete" icon="!" tone="orange" />
        </div>
        <div className="board-toolbar">
          <div>
            <h2>Document workflow</h2>
            <span>Track every document from upload to final report.</span>
          </div>
          <div className="board-controls">
            <button type="button" className="filter-button">☷ Filters</button>
            <button type="button" className="filter-button">↕ Sort by</button>
            <button type="button" className="view-button" aria-label="Board view">▦</button>
          </div>
        </div>
        <div className="kanban-board">
          {COLUMNS.map(([id, title, subtitle, color]) => {
            const cards = documents.filter((item) => motion.columnOf(item) === id);
            return (
              <section key={id} className="kanban-column">
                <div className="column-heading">
                  <div className="column-title-row">
                    <span className="column-dot" style={{ background: color }} />
                    <h2>{title}</h2>
                    <span className="column-count">{cards.length}</span>
                  </div>
                  <p>{subtitle}</p>
                </div>
                <div className="column-cards">
                  {cards.map((item, index) => (
                    <DocumentCard
                      key={item.id}
                      document={item}
                      shownColumn={motion.columnOf(item)}
                      accent={ACCENTS[index % ACCENTS.length]}
                      phase={motion.phaseOf(item)}
                      nodeRef={motion.bindCard(item.id)}
                      onOpen={() => onSelect(item.id)}
                    />
                  ))}
                  <button type="button" className="add-card-placeholder" onClick={openPicker}>
                    <span>+</span>
                    Add document
                  </button>
                </div>
              </section>
            );
          })}
        </div>
        <div className="board-footer">
          <span>
            <span className="live-dot" /> Pipeline operational
          </span>
          <span>Last updated {latestUpdate(documents)}</span>
        </div>
      </div>
      {selected ? (
        <DocumentPanel
          document={selected}
          onClose={() => onSelect("")}
          onRetry={onRetry}
          onDelete={onDelete}
          actionNotice={actionNotice}
          retrying={retryingId === selected.id}
        />
      ) : null}
    </main>
  );
}

function StageFill({ column, width }) {
  const [drawn, setDrawn] = useState(0);
  const columnRef = useRef(null);

  useLayoutEffect(() => {
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduce) {
      setDrawn(width);
      columnRef.current = column;
      return undefined;
    }
    if (columnRef.current !== column) {
      columnRef.current = column;
      setDrawn(0);
    }
    const frame = requestAnimationFrame(() => setDrawn(width));
    return () => cancelAnimationFrame(frame);
  }, [column, width]);

  return <div className="progress-fill" style={{ width: `${drawn}%` }} />;
}

function StatCard({ label, value, description, icon, tone }) {
  return (
    <div className="stat-card">
      <div className="stat-top">
        <span>{label}</span>
        <div className={`stat-icon ${tone}`}>{icon}</div>
      </div>
      <div className="stat-value">{value}</div>
      <div className="stat-description">{description}</div>
    </div>
  );
}

function DocumentCard({ document, shownColumn, accent, onOpen, phase, nodeRef }) {
  const percent = progressPercent(document);
  const width = barWidth(document);
  const guide = failureGuide(document);
  const shimmer =
    isMoving(document) &&
    !isWaiting(document) &&
    typeof document.progress !== "number" &&
    phase !== "success" &&
    phase !== "travel";
  return (
    <div ref={nodeRef} className={`card-motion${phase === "travel" ? " traveling" : ""}`}>
    <button type="button" className={`document-card${phase === "pulse" ? " attention" : ""}`} onClick={onOpen}>
      <div className="document-card-top">
        <div className="document-file-icon" style={{ background: accent }}>
          <span>PDF</span>
        </div>
        <span className="more-mark">···</span>
      </div>
      <h3>{document.name}</h3>
      <p className="document-type">{document.type || "PDF"}</p>
      <div className="document-meta">
        <span>◷ {formatCardWhen(document.updated)}</span>
        <span>{formatSize(document.size)}</span>
      </div>
      <div className="card-divider" />
      <div className="progress-heading">
        <span aria-live="polite">{cardStatus(document, shownColumn)}</span>
        {percent == null ? null : <strong>{percent}%</strong>}
      </div>
      <div className="progress-track">
        <StageFill column={shownColumn} width={width} />
        {shimmer ? (
          <span className="progress-shimmer-slot">
            <span className="progress-shimmer" />
          </span>
        ) : null}
      </div>
      {guide ? <p className="error">{guide.short}</p> : null}
      <div className="document-footer">
        <div className="agent-indicator">
          <span className="agent-dot" />
          <span>{cardFooter(document, shownColumn)}</span>
        </div>
        <div className="document-initials" style={{ background: accent }}>
          {initials(document.name)}
        </div>
      </div>
      {phase === "success" ? (
        <span className="stage-check" aria-hidden="true">
          <span>✓</span>
        </span>
      ) : null}
    </button>
    </div>
  );
}

function cardStatus(document, shownColumn) {
  if (document.status === "failed") return "Failed";
  if (isWaiting(document)) return "Queued";
  if (shownColumn === "Completed") return "Report ready";
  const column = COLUMNS.find(([id]) => id === shownColumn);
  return column?.[1] || document.operation || "In progress";
}

function cardFooter(document, shownColumn) {
  const guide = failureGuide(document);
  if (guide) return guide.footer;
  if (shownColumn === "Completed") return "Processing complete";
  if (isWaiting(document)) return "Waiting in queue";
  return "AI pipeline active";
}

function initials(name) {
  const words = String(name)
    .replace(/\.pdf$/i, "")
    .split(/[^A-Za-z0-9]+/)
    .filter(Boolean);
  const letters = words.slice(0, 2).map((word) => word[0]).join("");
  return (letters || String(name).slice(0, 2)).toUpperCase();
}

function formatSize(bytes) {
  if (typeof bytes !== "number" || !Number.isFinite(bytes)) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatCardWhen(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  const time = date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  if (date.toDateString() === new Date().toDateString()) return `Today, ${time}`;
  return date.toLocaleDateString();
}

function latestUpdate(documents) {
  const times = documents.map((item) => Date.parse(item.updated)).filter((time) => !Number.isNaN(time));
  if (!times.length) return "not yet";
  return formatCardWhen(new Date(Math.max(...times)).toISOString());
}
