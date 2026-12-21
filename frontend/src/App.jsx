import { useEffect, useState } from "react";
import { AccountMenu } from "./AccountMenu";
import { EvalPage } from "./EvalPage";
import { ProcessingBoard } from "./ProcessingBoard";
import { PublicBoard } from "./PublicBoard";
import { Sidebar } from "./Sidebar";
import { useSession } from "./session";
import { useDocuments } from "./useDocuments";
import { usePublicSheet } from "./usePublicSheet";

export function App() {
  const session = useSession();
  const [view, setView] = useState(null);
  const [hash, setHash] = useState(location.hash);
  useEffect(() => {
    const changed = () => setHash(location.hash);
    window.addEventListener("hashchange", changed);
    return () => window.removeEventListener("hashchange", changed);
  }, []);

  function navigate(next) {
    setView(next);
    if (/^#(eval|report)/.test(location.hash)) location.hash = "";
  }
  const sheet = usePublicSheet();
  const board = useDocuments(session.ready ? session.user : null);

  if (!session.ready) {
    return <div className="shell" />;
  }

  const showEval = session.role === "admin";
  const reportId = hash.match(/^#report\/([^/]+)$/)?.[1];
  const shown = reportId && session.user ? "home" : showEval && /^#eval(\/|$)/.test(hash) ? "eval" : view ?? (session.user ? "home" : "public");
  const showPublic = shown === "public" || !session.user;

  function leave() {
    navigate("public");
    session.signOut();
  }

  const account = (
    <AccountMenu email={session.user?.email} problem={session.problem} onSignIn={session.signIn} onSignOut={leave} />
  );
  const crumb =
    shown === "eval" && showEval ? "Evaluation" : showPublic ? "Public documents" : reportId ? "Document report" : "Processing board";

  return (
    <div className={reportId && session.user ? "shell reading-report" : "shell"}>
      <Sidebar
        user={session.user}
        view={shown}
        documentCount={board.documents.length}
        onView={navigate}
      />
      <div className="workspace">
        <header className="topbar">
          <div className="breadcrumb">
            <span>Workspace</span>
            <span className="breadcrumb-separator">/</span>
            <strong>{crumb}</strong>
          </div>
          <div className="topbar-actions">
            {showEval && shown !== "eval" ? (
              <button type="button" className="eval-link" onClick={() => { location.hash = "eval"; }}>
                Evaluation
              </button>
            ) : null}
            {account}
          </div>
        </header>
        {shown === "eval" && showEval ? (
          <EvalPage user={session.user} hash={hash} />
        ) : showPublic ? (
          <PublicBoard
            funds={sheet.funds}
            total={sheet.total}
            query={sheet.query}
            onQuery={sheet.setQuery}
            sheetError={sheet.sheetError}
            selected={sheet.selected}
            onSelect={sheet.setSelectedIsin}
            onClose={() => sheet.setSelectedIsin("")}
            isinA={sheet.isinA}
            isinB={sheet.isinB}
            allFunds={sheet.allFunds}
            onIsinA={sheet.setIsinA}
            onIsinB={sheet.setIsinB}
            comparison={sheet.comparison}
            compareError={sheet.compareError}
            question={sheet.question}
            onQuestion={sheet.setQuestion}
            onAsk={sheet.submitQuestion}
            asking={sheet.asking}
            answer={sheet.answer}
            askError={sheet.askError}
          />
        ) : (
          <ProcessingBoard
            reportId={reportId}
            refresh={board.refresh}
            onRefresh={board.refreshBoard}
            documents={board.documents}
            selected={board.selected}
            onSelect={board.setSelectedId}
            onUpload={board.uploadFile}
            uploadError={board.uploadError}
            uploadingName={board.uploadingName}
            onRetry={board.retryDocument}
            onDelete={board.deleteDocument}
            onReportUpdate={board.updateReport}
            notices={board.notices}
            onDismissNotice={board.dismissNotice}
            retryingId={board.retryingId}
            user={session.user}
          />
        )}
      </div>
    </div>
  );
}
