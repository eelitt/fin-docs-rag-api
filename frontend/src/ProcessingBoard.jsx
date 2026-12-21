import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ConfirmDialog } from "./ConfirmDialog";
import { DocumentPanel } from "./DocumentPanel";
import { formatBoardWhen } from "./dates";
import { barWidth, isMoving, isWaiting, progressPercent } from "./fields";
import { COLUMNS, failureGuide } from "./labels";
import { useBoardMotion } from "./useBoardMotion";
import "./ProcessingBoard.css";

const ACCENTS = ["#DCE9F9", "#E8E2F8", "#F8EBD9", "#DDF0E9", "#E4E9FB", "#EFE5FA", "#DDF0EA", "#E0F0E5"];

const STATUS_OPTIONS = [
  ["all", "All"],
  ["queued", "Queued"],
  ["progress", "In progress"],
  ["completed", "Completed"],
  ["attention", "Needs attention"],
];

const SORT_OPTIONS = [
  ["newest", "Newest"],
  ["oldest", "Oldest"],
  ["name-asc", "Name A–Z"],
  ["name-desc", "Name Z–A"],
  ["largest", "Largest file"],
];

export function ProcessingBoard({
  documents,
  selected,
  onSelect,
  onUpload,
  uploadError,
  uploadingName,
  onRetry,
  onDelete,
  onReportUpdate,
  notices,
  onDismissNotice,
  retryingId,
  user,
}) {
  const fileRef = useRef(null);
  const motion = useBoardMotion(documents);
  const [statusFilter, setStatusFilter] = useState("all");
  const [typeFilter, setTypeFilter] = useState("all");
  const [nameQuery, setNameQuery] = useState("");
  const [sortKey, setSortKey] = useState("newest");
  const [popover, setPopover] = useState("");
  const [cardMenu, setCardMenu] = useState(null);
  const [pendingDelete, setPendingDelete] = useState(null);
  const menuOpen = popover !== "" || cardMenu !== null;
  const inProgress = documents.filter((item) => isMoving(item) && !isWaiting(item)).length;
  const completed = documents.filter((item) => item.status === "completed").length;
  const attention = documents.filter((item) => item.status === "failed").length;
  const nameNeedle = nameQuery.trim().toLowerCase();
  const activeFilters = [statusFilter !== "all", typeFilter !== "all", nameNeedle !== ""].filter(Boolean).length;
  const types = [...new Set(documents.map((item) => item.type || "PDF"))].sort((left, right) =>
    left.localeCompare(right),
  );
  const typeOptions = typeFilter !== "all" && !types.includes(typeFilter) ? [typeFilter, ...types] : types;

  useEffect(() => {
    if (!menuOpen) return undefined;
    function onKey(event) {
      if (event.key !== "Escape") return;
      setPopover("");
      setCardMenu(null);
    }
    function onPointer(event) {
      if (event.target instanceof Element && event.target.closest("[data-popover]")) return;
      setPopover("");
      setCardMenu(null);
    }
    document.addEventListener("keydown", onKey);
    document.addEventListener("pointerdown", onPointer);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("pointerdown", onPointer);
    };
  }, [menuOpen]);

  useEffect(() => {
    if (!cardMenu) return undefined;
    function close() {
      setCardMenu(null);
    }
    window.addEventListener("scroll", close, true);
    return () => window.removeEventListener("scroll", close, true);
  }, [cardMenu]);

  function chooseFile(event) {
    const file = event.target.files?.[0];
    if (file) onUpload(file);
    event.target.value = "";
  }

  function openPicker() {
    if (uploadingName) return;
    fileRef.current?.click();
  }

  function openPopover(name) {
    setCardMenu(null);
    setPopover((current) => (current === name ? "" : name));
  }

  function toggleCardMenu(document, button) {
    setPopover("");
    const rect = button.getBoundingClientRect();
    setCardMenu((current) =>
      current?.id === document.id ? null : { id: document.id, top: rect.bottom + 4, left: rect.right },
    );
  }

  function askDelete(document) {
    setPopover("");
    setCardMenu(null);
    setPendingDelete(document);
  }

  function clearFilters() {
    setStatusFilter("all");
    setTypeFilter("all");
    setNameQuery("");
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
            <div className="popover-anchor" data-popover>
              <button
                type="button"
                className={`filter-button${activeFilters ? " is-active" : ""}`}
                aria-expanded={popover === "filter"}
                onClick={() => openPopover("filter")}
              >
                ☷ Filters{activeFilters ? ` (${activeFilters})` : ""}
              </button>
              {popover === "filter" ? (
                <div className="popover" role="dialog" aria-label="Filters">
                  <label>
                    Name
                    <input
                      value={nameQuery}
                      onChange={(event) => setNameQuery(event.target.value)}
                      placeholder="Document name"
                    />
                  </label>
                  <div className="popover-group">
                    <span>Status</span>
                    {STATUS_OPTIONS.map(([value, label]) => (
                      <button
                        key={value}
                        type="button"
                        className={`sort-option${statusFilter === value ? " is-selected" : ""}`}
                        aria-pressed={statusFilter === value}
                        onClick={() => setStatusFilter(value)}
                      >
                        {label}
                      </button>
                    ))}
                  </div>
                  <div className="popover-group">
                    <span>Type</span>
                    <button
                      type="button"
                      className={`sort-option${typeFilter === "all" ? " is-selected" : ""}`}
                      aria-pressed={typeFilter === "all"}
                      onClick={() => setTypeFilter("all")}
                    >
                      All
                    </button>
                    {typeOptions.map((type) => (
                      <button
                        key={type}
                        type="button"
                        className={`sort-option${typeFilter === type ? " is-selected" : ""}`}
                        aria-pressed={typeFilter === type}
                        onClick={() => setTypeFilter(type)}
                      >
                        {type}
                      </button>
                    ))}
                  </div>
                  {activeFilters ? (
                    <button type="button" className="filter-clear" onClick={clearFilters}>
                      Clear filters
                    </button>
                  ) : null}
                </div>
              ) : null}
            </div>
            <div className="popover-anchor" data-popover>
              <button
                type="button"
                className="filter-button"
                aria-expanded={popover === "sort"}
                onClick={() => openPopover("sort")}
              >
                ↕ Sort by
              </button>
              {popover === "sort" ? (
                <div className="popover sort-popover" role="menu" aria-label="Sort by">
                  {SORT_OPTIONS.map(([value, label]) => (
                    <button
                      key={value}
                      type="button"
                      role="menuitemradio"
                      aria-checked={sortKey === value}
                      className={`sort-option${sortKey === value ? " is-selected" : ""}`}
                      onClick={() => {
                        setSortKey(value);
                        setPopover("");
                      }}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              ) : null}
            </div>
            <button type="button" className="view-button" aria-label="Board view">▦</button>
          </div>
        </div>
        <div className="kanban-board">
          {COLUMNS.map(([id, title, subtitle, color]) => {
            const cards = sortCards(
              documents.filter((item) => motion.columnOf(item) === id && matchesFilters(item, statusFilter, typeFilter, nameNeedle)),
              sortKey,
            );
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
                      menu={cardMenu?.id === item.id ? cardMenu : null}
                      onOpen={() => onSelect(item.id)}
                      onToggleMenu={(button) => toggleCardMenu(item, button)}
                      onAskDelete={() => askDelete(item)}
                    />
                  ))}
                  {cards.length === 0 && activeFilters ? <p className="column-empty">No documents match</p> : null}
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
          onReportUpdate={onReportUpdate}
          retrying={retryingId === selected.id}
          user={user}
        />
      ) : null}
      {pendingDelete ? (
        <ConfirmDialog
          name={pendingDelete.name}
          onCancel={() => setPendingDelete(null)}
          onConfirm={() => {
            const id = pendingDelete.id;
            setPendingDelete(null);
            onDelete(id);
          }}
        />
      ) : null}
      <ToastStack notices={notices || []} onDismiss={onDismissNotice} />
    </main>
  );
}

function matchesFilters(document, statusFilter, typeFilter, nameNeedle) {
  if (nameNeedle && !String(document.name || "").toLowerCase().includes(nameNeedle)) return false;
  if (typeFilter !== "all" && (document.type || "PDF") !== typeFilter) return false;
  if (statusFilter !== "all" && statusGroup(document) !== statusFilter) return false;
  return true;
}

function statusGroup(document) {
  if (document.status === "failed") return "attention";
  if (document.status === "completed") return "completed";
  if (isWaiting(document)) return "queued";
  if (isMoving(document)) return "progress";
  return "other";
}

function sortCards(cards, sortKey) {
  return [...cards].sort((left, right) => {
    if (sortKey === "oldest") return stamp(left) - stamp(right) || left.name.localeCompare(right.name);
    if (sortKey === "name-asc") return left.name.localeCompare(right.name);
    if (sortKey === "name-desc") return right.name.localeCompare(left.name);
    if (sortKey === "largest") return (right.size || 0) - (left.size || 0) || left.name.localeCompare(right.name);
    return stamp(right) - stamp(left) || left.name.localeCompare(right.name);
  });
}

function stamp(document) {
  const time = Date.parse(document.updated);
  return Number.isNaN(time) ? 0 : time;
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

function DocumentCard({ document, shownColumn, accent, onOpen, onToggleMenu, onAskDelete, menu, phase, nodeRef }) {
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
      <div className={`document-card${phase === "pulse" ? " attention" : ""}`}>
        <button type="button" className="document-card-body" onClick={onOpen}>
          <div className="document-card-top">
            <div className="document-file-icon" style={{ background: accent }}>
              <span>PDF</span>
            </div>
          </div>
          <h3>{document.name}</h3>
          <p className="document-type">{document.type || "PDF"}</p>
          <div className="document-meta">
            <span>◷ {formatBoardWhen(document.updated)}</span>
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
        </button>
        {document.failed_job_id && document.status === "failed" && (
          <a className="failure-link" href={`#eval/jobs/${encodeURIComponent(document.failed_job_id)}`}>View failure</a>
        )}
        <button
          type="button"
          className="more-button"
          data-popover
          aria-label="Document actions"
          aria-haspopup="menu"
          aria-expanded={Boolean(menu)}
          onClick={(event) => onToggleMenu(event.currentTarget)}
        >
          ···
        </button>
        {menu
          ? createPortal(
              <div className="card-menu" data-popover role="menu" style={{ top: menu.top, left: menu.left }}>
                <button type="button" role="menuitem" onClick={onAskDelete}>
                  Delete
                </button>
              </div>,
              window.document.body,
            )
          : null}
        {phase === "success" ? (
          <span className="stage-check" aria-hidden="true">
            <span>✓</span>
          </span>
        ) : null}
      </div>
    </div>
  );
}

function ToastStack({ notices, onDismiss }) {
  const visible = notices.slice(-4);
  return (
    <div className="toast-stack" aria-live="polite">
      {visible.map((notice) => (
        <Toast key={notice.id} notice={notice} onDismiss={() => onDismiss?.(notice.id)} />
      ))}
    </div>
  );
}

function Toast({ notice, onDismiss }) {
  const dismissRef = useRef(onDismiss);
  dismissRef.current = onDismiss;
  const [paused, setPaused] = useState(false);

  useEffect(() => {
    if (paused) return undefined;
    const timer = setTimeout(() => dismissRef.current(), 5000);
    return () => clearTimeout(timer);
  }, [paused, notice.id]);

  return (
    <div
      className={`toast ${notice.tone || ""}`}
      onMouseEnter={() => setPaused(true)}
      onMouseLeave={() => setPaused(false)}
    >
      <p>{notice.message}</p>
      <button type="button" onClick={onDismiss} aria-label="Dismiss notification">
        ×
      </button>
    </div>
  );
}

function cardStatus(document, shownColumn) {
  if (document.retrying) return "Retrying";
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

function latestUpdate(documents) {
  const times = documents.map((item) => Date.parse(item.updated)).filter((time) => !Number.isNaN(time));
  if (!times.length) return "not yet";
  return formatBoardWhen(new Date(Math.max(...times)).toISOString());
}
