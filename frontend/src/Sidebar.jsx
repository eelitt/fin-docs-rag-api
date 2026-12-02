export function Sidebar({ user, view, documentCount, onView, onSignIn, onSignOut }) {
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
      </nav>
      <div className="sidebar-bottom">
        {user ? (
          <button type="button" className="nav-item" onClick={onSignOut}>
            Sign out
          </button>
        ) : (
          <button type="button" className="nav-item" onClick={onSignIn}>
            Sign in
          </button>
        )}
      </div>
    </aside>
  );
}
