import { useRef } from "react";
import { DocumentPanel } from "./DocumentPanel";
import { isMoving } from "./fields";
import { COLUMNS } from "./labels";
import "./ProcessingBoard.css";

const ACCENTS = ["#DCE9F9", "#E8E2F8", "#F8EBD9", "#DDF0E9", "#E4E9FB", "#EFE5FA", "#DDF0EA", "#E0F0E5"];

export function ProcessingBoard({ documents, selected, onSelect, onUpload, uploadError }) {
  const fileRef = useRef(null);
  const inProgress = documents.filter(isMoving).length;
  const completed = documents.filter((item) => item.status === "completed").length;
  const attention = documents.filter((item) => item.status === "failed").length;

  function chooseFile(event) {
    const file = event.target.files?.[0];
    if (file) onUpload(file);
    event.target.value = "";
  }

  function openPicker() {
    fileRef.current?.click();
  }

  return (
    <main className="board-page">
      <header className="topbar">
        <div className="breadcrumb">
          <span>Workspace</span>
          <span className="breadcrumb-separator">/</span>
          <strong>Processing board</strong>
        </div>
        <div className="topbar-actions">
          <div className="search-box">
            <span>⌕</span>
            <input aria-label="Search documents" placeholder="Search documents..." />
            <kbd>Ctrl K</kbd>
          </div>
          <button type="button" className="icon-button" aria-label="Notifications">
            ♧
          </button>
        </div>
      </header>
      <div className="page-content">
        <div className="page-heading">
          <div>
            <div className="eyebrow">Document management</div>
            <h1>Processing board</h1>
            <p>Monitor your documents as they move through the AI processing pipeline.</p>
          </div>
          <div className="upload-slot">
            <input ref={fileRef} type="file" accept="application/pdf,.pdf" onChange={chooseFile} />
            <button type="button" className="upload-button" onClick={openPicker}>
              <span>＋</span> Upload document
            </button>
            {uploadError ? <p className="error">{uploadError}</p> : null}
          </div>
        </div>
        <div className="stats-grid">
          <StatCard label="Total documents" value={documents.length} description="Across your workspace" icon="▤" tone="blue" />
          <StatCard label="In progress" value={inProgress} description="Currently being processed" icon="◷" tone="purple" />
          <StatCard label="Completed" value={completed} description="Successfully processed" icon="✓" tone="green" />
          <StatCard label="Needs attention" value={attention} description="Requires your review" icon="!" tone="orange" />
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
            const cards = documents.filter((item) => item.column === id);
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
                    <DocumentCard key={item.id} document={item} accent={ACCENTS[index % ACCENTS.length]} onOpen={() => onSelect(item.id)} />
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
      {selected ? <DocumentPanel document={selected} onClose={() => onSelect("")} /> : null}
    </main>
  );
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

function DocumentCard({ document, accent, onOpen }) {
  const percent = cardPercent(document);
  return (
    <button type="button" className="document-card" onClick={onOpen}>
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
        <span>{cardStatus(document)}</span>
        {percent == null ? null : <strong>{percent}%</strong>}
      </div>
      {percent == null ? null : (
        <div className="progress-track">
          <div className="progress-fill" style={{ width: `${percent}%` }} />
        </div>
      )}
      {document.error ? <p className="error">{document.error}</p> : null}
      <div className="document-footer">
        <div className="agent-indicator">
          <span className="agent-dot" />
          <span>{cardFooter(document)}</span>
        </div>
        <div className="document-initials" style={{ background: accent }}>
          {initials(document.name)}
        </div>
      </div>
    </button>
  );
}

function cardPercent(document) {
  if (document.status === "completed") return 100;
  if (typeof document.progress === "number") return Math.round(document.progress * 100);
  if (document.status === "uploaded" || document.status === "queued") return 0;
  return null;
}

function cardStatus(document) {
  if (document.status === "failed") return "Failed";
  if (document.status === "completed") return "Report ready";
  if (document.status === "uploaded" || document.status === "queued") return "Queued";
  const column = COLUMNS.find(([id]) => id === document.column);
  return column?.[1] || document.operation || "In progress";
}

function cardFooter(document) {
  if (document.status === "completed") return "Processing complete";
  if (document.status === "failed") return "Needs attention";
  if (document.status === "uploaded" || document.status === "queued") return "Waiting in queue";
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
