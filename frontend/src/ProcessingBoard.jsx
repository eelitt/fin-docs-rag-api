import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ConfirmDialog } from "./ConfirmDialog";
import { ReportPage } from "./ReportPage";
import { DocumentPanel } from "./DocumentPanel";
import { formatBoardWhen } from "./dates";
import { previewFigures, progressPercent, statusGroup } from "./fields";
import { COLUMNS, failureGuide } from "./labels";
import { useBoardMotion } from "./useBoardMotion";
import "./ProcessingBoard.css";


const STATUS_OPTIONS = [
  ["all", "All"],
  ["queued", "Queued"],
  ["progress", "Processing"],
  ["completed", "Ready"],
  ["attention", "Failed"],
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
  reportId,
  refresh,
  onRefresh,
  selected,
  onSelect,
  onUpload,
  onSampleUpload,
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

  function openPicker() {
    if (onSampleUpload) {
      clearFilters();
      setDropError("");
      onSampleUpload();
      return;
    }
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

  const [panelNote, setPanelNote] = useState("");

  function openReport(id) {
    setPanelNote("");
    onSelect("");
    location.hash = "report/" + encodeURIComponent(id);
  }
  const [dragging, setDragging] = useState(false);
  const [dropError, setDropError] = useState("");
  const [preference, setPreference] = useState(() => {
    try {
      const saved = localStorage.getItem("processing-view");
      return ["board", "list"].includes(saved) ? saved : null;
    } catch {
      return null;
    }
  });
  const [compact, setCompact] = useState(() => window.innerWidth < 900);
  const view = preference || (compact ? "list" : "board");
  useEffect(() => {
    const change = () => setCompact(window.innerWidth < 900);
    window.addEventListener("resize", change);
    return () => window.removeEventListener("resize", change);
  }, []);

  function upload(files) {
    if (!files.length || uploadingName) return;
    if (files.length > 1) return setDropError("Upload one PDF at a time.");
    setDropError("");
    clearFilters();
    onUpload(files[0]);
  }

  const visible = sortCards(documents.filter((item) => matchesFilters(item, statusFilter, typeFilter, nameNeedle)), sortKey);

  function renderCard(item) {
    const list = view === "list";
    return (
      <DocumentCard
        key={item.id}
        document={item}
        shownColumn={list ? item.column : motion.columnOf(item)}
        phase={list ? "" : motion.phaseOf(item)}
        nodeRef={list ? undefined : motion.bindCard(item.id)}
        menu={cardMenu?.id === item.id ? cardMenu : null}
        onOpen={(report = false) => {
          setPanelNote("");
          if (report) openReport(item.id);
          else onSelect(item.id);
        }}
        onRetry={() => onRetry(item.id)}
        busy={Boolean(retryingId)}
        retrying={retryingId === item.id}
        onReplace={openPicker}
        onToggleMenu={(button) => toggleCardMenu(item, button)}
        onAskDelete={() => askDelete(item)}
      />
    );
  }

  if (reportId) {
    const current = documents.find(item => encodeURIComponent(item.id) === reportId);
    return (
      <ReportPage
        key={reportId}
        document={current}
        refresh={refresh}
        onRefresh={onRefresh}
        onReportUpdate={onReportUpdate}
        user={user}
        onBack={(note = "") => {
          setPanelNote(note);
          onSelect(note && current ? current.id : "");
          location.hash = "";
        }}
      />
    );
  }

  return (
    <main className={`board-page${dragging ? " dragging" : ""}`}
      onDragOver={(event) => {
        if (!event.dataTransfer.types.includes("Files")) return;
        event.preventDefault();
        if (onSampleUpload) return;
        setDragging(true);
      }}
      onDragLeave={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setDragging(false);
      }}
      onDrop={(event) => {
        event.preventDefault();
        setDragging(false);
        if (onSampleUpload) return setDropError("Choose Upload sample PDF to try the demo. Personal files are not accepted.");
        upload(event.dataTransfer.files);
      }}
    >
      <div className="page-content">
        <div className="page-heading">
          <h1>Processing board</h1>
          <div className="upload-slot">
            {!onSampleUpload && <input ref={fileRef} hidden type="file" accept="application/pdf,.pdf" onChange={(event) => {
              upload(event.target.files);
              event.target.value = "";
            }} />}
            <button type="button" className="upload-button" onClick={openPicker} disabled={Boolean(uploadingName)}>
              {onSampleUpload ? "+ Upload sample PDF" : uploadingName ? "Uploading…" : "+ Upload PDF"}
            </button>
            <p className="upload-note">{onSampleUpload ? "Simulated processing · No files sent" : "Public or synthetic PDFs only · Up to 15 MB"}</p>
          </div>
        </div>
        {uploadingName && <p role="status" className="board-message">Checking and storing {uploadingName}…</p>}
        {(dropError || uploadError) && <p role="alert" className="error">{dropError || uploadError}</p>}
        {refresh.failed && <p role="alert" className="board-message warning">
          {refresh.last ? "Updates interrupted. Documents may be out of date." : "Could not load documents."} Reconnecting…
          <button onClick={onRefresh}>Refresh now</button>
        </p>}
        <div className="status-tabs" role="group" aria-label="Filter by status">
          {STATUS_OPTIONS.map(([value, label]) => (
            <button key={value} aria-pressed={statusFilter === value} onClick={() => setStatusFilter(value)}>
              {label} <strong>{documents.filter((item) => value === "all" || statusGroup(item) === value).length}</strong>
            </button>
          ))}
        </div>
        <div className="board-toolbar">
          <input type="search" aria-label="Search documents" placeholder="Search documents…" value={nameQuery}
            onChange={(event) => setNameQuery(event.target.value)} />
          <div className="board-controls">
            <div className="popover-anchor" data-popover>
              <button type="button" className="filter-button" aria-expanded={popover === "filter"} onClick={() => openPopover("filter")}>
                {typeFilter === "all" ? "Type" : typeFilter} ▾
              </button>
              {popover === "filter" ? (
                <div className="popover" role="dialog" aria-label="Filters">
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
                {SORT_OPTIONS.find(([key]) => key === sortKey)[1]} ▾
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
            {["board", "list"].map((mode) => (
              <button key={mode} className="filter-button" aria-pressed={view === mode}
                onClick={() => {
                  setPreference(mode);
                  try {
                    localStorage.setItem("processing-view", mode);
                  } catch {
                    // The view remains usable when browser storage is disabled.
                  }
                }}>{mode === "board" ? "Board" : "List"}</button>
            ))}
          </div>
        </div>
        {!refresh.last ? (
          !refresh.failed && <p role="status">Loading documents…</p>
        ) : !documents.length && onSampleUpload ? (
          <div className="board-empty">Upload a sample PDF or reset the demo.</div>
        ) : !documents.length ? (
          <div className="board-empty"><h2>Drop your first PDF here</h2>
            <p>Or choose Upload PDF. Use a public or synthetic document up to 15 MB.</p></div>
        ) : !visible.length ? (
          <div className="board-empty">No documents match. <button onClick={clearFilters}>Clear filters</button></div>
        ) : view === "list" ? (
          <div className="document-list">{visible.map(renderCard)}</div>
        ) : (
          <div className={`kanban-board${activeFilters ? " filtered" : ""}`}>
            {COLUMNS.map(([id, title, , color]) => {
              const cards = visible.filter((item) => motion.columnOf(item) === id);
              if (activeFilters && !cards.length) return null;
              return (
                <section key={id} className="kanban-column">
                  <div className="column-heading">
                    <div className="column-title-row">
                      <span className="column-dot" style={{ background: color }} />
                      <h2>{title}</h2>
                      <span className="column-count">{cards.length}</span>
                    </div>
                  </div>
                  <div className="column-cards">
                    {cards.map(renderCard)}
                  </div>
                </section>
              );
            })}
          </div>
        )}
        <div className="board-footer">
          <span role="status">{onSampleUpload ? "Interactive demo" : refresh.failed ? "Reconnecting…" : refresh.last ? "Connected" : "Connecting…"}</span>
          <span>{!onSampleUpload && refresh.last && `Last refreshed ${new Date(refresh.last).toLocaleTimeString()}`} <button onClick={onRefresh}>{onSampleUpload ? "Reset demo" : "Refresh"}</button></span>
        </div>
      </div>
      {selected ? (
        <DocumentPanel
          key={selected.id}
          note={panelNote}
          onReport={() => openReport(selected.id)}
          onReplace={() => { onSelect(""); openPicker(); }}
          document={selected}
          onClose={() => { setPanelNote(""); onSelect(""); }}
          onRetry={onRetry}
          onDelete={onDelete}
          retrying={retryingId === selected.id}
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

function Elapsed({ since }) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  const seconds = Math.max(0, Math.floor((now - Date.parse(since)) / 1000));
  if (!Number.isFinite(seconds)) return null;
  return <span>Updated {seconds < 60 ? seconds + "s" : Math.floor(seconds / 60) + "m"} ago</span>;
}

function DocumentCard({
  document, shownColumn, onOpen, onToggleMenu, onAskDelete, menu, phase, nodeRef,
  onRetry, busy, retrying, onReplace,
}) {
  const percent = progressPercent(document);
  const guide = failureGuide(document);
  const group = statusGroup(document);
  const stage = COLUMNS.find(([id]) => id === document.column);
  const moving = group === "progress";
  const automatic = document.retrying;
  const title = guide?.short || (automatic ? "Retrying automatically" : group === "queued" ? "Queued"
    : group === "completed" ? (document.report ? "Report ready" : "Completed") : stage?.[2]);
  return (
    <div ref={nodeRef} className={`card-motion${phase === "travel" ? " traveling" : ""}`}>
      <article className={`document-card ${automatic ? "automatic" : group}${phase === "pulse" ? " pulse" : ""}`}>
        <button type="button" className="document-card-body" title={document.name} onClick={() => onOpen()}>
          <span className="file-name">{document.name}</span>
          <span className="file-meta">{(document.type || "PDF").toUpperCase()} · {formatSize(document.size)}</span>
        </button>
        <div className="card-state">
          <span className="list-stage">{stage?.[1]}</span>
          <strong aria-live="polite">{title}</strong>
          {guide && <p>{guide.detail}</p>}
          {guide && document.report && <p>Previous report available in Details.</p>}
          {automatic && <p>Waiting for another attempt. No action needed.</p>}
          {moving && !automatic && (
            <div className="progress-heading">
              <div className="progress-track">
                {percent == null ? <span className="progress-shimmer" /> : <StageFill column={shownColumn} width={percent} />}
              </div>
              {percent != null && <span>{percent}%</span>}
            </div>
          )}
          {previewFigures(document).map((text, index) => <p key={index}>{text}</p>)}
        </div>
        <div className="card-date">{moving ? <Elapsed since={document.updated} /> : formatBoardWhen(document.updated)}</div>
        <div className="card-actions">
          {guide?.retry && <button disabled={busy} onClick={onRetry}>{retrying ? "Retrying…" : guide.caption}</button>}
          {guide?.replace && <button onClick={onReplace}>Upload another PDF</button>}
          {group === "completed" && document.report && <button onClick={() => onOpen(true)}>Open report →</button>}
          <button className="details" onClick={() => onOpen()}>Details</button>
          {document.failed_job_id && document.status === "failed" && (
            <a className="failure-link" href={`#eval/jobs/${encodeURIComponent(document.failed_job_id)}`}>View failure</a>
          )}
        </div>
        <button
          type="button"
          className="more-button"
          data-popover
          aria-label={`Actions for ${document.name}`}
          aria-haspopup="menu"
          aria-expanded={Boolean(menu)}
          onClick={(event) => onToggleMenu(event.currentTarget)}
        >
          ⋯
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
      </article>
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

function formatSize(bytes) {
  if (typeof bytes !== "number" || !Number.isFinite(bytes)) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}
