import { useState } from "react";
import { ProcessingBoard } from "./ProcessingBoard";
import { PublicBoard } from "./PublicBoard";
import { Sidebar } from "./Sidebar";
import { readUser, useSession } from "./session";
import { useDocuments } from "./useDocuments";
import { usePublicSheet } from "./usePublicSheet";

export function App() {
  const { user, signIn, signOut } = useSession();
  const [view, setView] = useState(() => (readUser() ? "home" : "public"));
  const sheet = usePublicSheet();
  const board = useDocuments(user);

  function enter() {
    signIn();
    setView("home");
  }

  function leave() {
    signOut();
    setView("public");
  }

  const showPublic = view === "public" || !user;

  return (
    <div className="shell">
      <Sidebar
        user={user}
        view={view}
        documentCount={board.documents.length}
        onView={setView}
        onSignIn={enter}
        onSignOut={leave}
      />
      <div className="workspace">
        {showPublic ? (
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
            documents={board.documents}
            selected={board.selected}
            onSelect={board.setSelectedId}
            onUpload={board.uploadFile}
            uploadError={board.uploadError}
          />
        )}
      </div>
    </div>
  );
}
