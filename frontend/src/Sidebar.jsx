export function Sidebar({ user, view, documentCount, onView, children }) {
  const onBoard = Boolean(user) && view === "home";
  return (
    <aside className="sidebar">
      <div className="brand">
        <div className="brand-mark">F</div>
        <span>fin-docs-rag</span>
      </div>
      <div className="workspace-label">Workspace</div>
      <nav className="navigation">
        {user ? (
          <button type="button" className={onBoard ? "nav-item active" : "nav-item"} onClick={() => onView("home")}>
            <span className="nav-icon">▦</span>
            Processing board
            <span className="nav-count">{documentCount}</span>
          </button>
        ) : null}
        <button type="button" className={view === "public" || !user ? "nav-item active" : "nav-item"} onClick={() => onView("public")}>
          <span className="nav-icon">▧</span>
          Public documents
        </button>
        {children}
      </nav>
    </aside>
  );
}
