import { useEffect, useState } from "react";
import { isMoving } from "./fields";
import { UPLOAD_ERRORS } from "./labels";
import { isPreviewId, previewDocuments } from "./previewDocuments";
import { authHeaders } from "./session";

function listedOrPreview(documents) {
  return documents.length ? documents : previewDocuments();
}

export function useDocuments(user) {
  const [documents, setDocuments] = useState([]);
  const [selectedId, setSelectedId] = useState("");
  const [uploadError, setUploadError] = useState("");
  const [docQuestion, setDocQuestion] = useState("");
  const [docScope, setDocScope] = useState("document");
  const [docAnswer, setDocAnswer] = useState(null);
  const [docError, setDocError] = useState("");
  const [docAsking, setDocAsking] = useState(false);

  useEffect(() => {
    if (!user) {
      setDocuments([]);
      setSelectedId("");
      return undefined;
    }
    let stop = false;
    const pull = () => {
      fetch("/board", { headers: authHeaders(user) })
        .then(async (response) => {
          const body = await response.json();
          if (!response.ok) throw new Error(body.error || "unavailable");
          return body;
        })
        .then((body) => {
          if (!stop) setDocuments(listedOrPreview(body.documents || []));
        })
        .catch(() => {
          if (!stop) setDocuments(previewDocuments());
        });
    };
    pull();
    const timer = setInterval(() => {
      setDocuments((current) => {
        if (current.some((item) => !isPreviewId(item.id) && isMoving(item))) pull();
        return current;
      });
    }, 2000);
    return () => {
      stop = true;
      clearInterval(timer);
    };
  }, [user]);

  async function uploadFile(file) {
    setUploadError("");
    const body = new FormData();
    body.append("file", file);
    const response = await fetch("/upload", { method: "POST", headers: authHeaders(user), body });
    const payload = await response.json();
    if (!response.ok) {
      setUploadError(UPLOAD_ERRORS[payload.error] || payload.error || "unavailable");
      return;
    }
    setSelectedId(payload.id);
    const board = await fetch("/board", { headers: authHeaders(user) });
    const listed = await board.json();
    setDocuments(listed.documents || []);
  }

  function deleteDocument(id) {
    if (isPreviewId(id)) {
      setDocuments((current) => current.filter((item) => item.id !== id));
      setSelectedId("");
      return;
    }
    return changeDocument(`/documents/${id}`, "DELETE");
  }

  function retryDocument(id) {
    if (isPreviewId(id)) {
      const updated = new Date().toISOString();
      setDocuments((current) =>
        current.map((item) =>
          item.id === id ? { ...item, status: "extracting", error: "", updated } : item,
        ),
      );
      setSelectedId(id);
      return;
    }
    return changeDocument(`/documents/${id}/retry`, "POST");
  }

  function analyseDocument(id) {
    if (isPreviewId(id)) {
      const updated = new Date().toISOString();
      setDocuments((current) =>
        current.map((item) =>
          item.id === id
            ? { ...item, status: "analysing", column: "Analysis", operation: "Analysis", updated }
            : item,
        ),
      );
      setSelectedId(id);
      return;
    }
    return changeDocument(`/documents/${id}/analysis`, "POST");
  }

  async function changeDocument(path, method) {
    const response = await fetch(path, { method, headers: authHeaders(user) });
    const payload = await response.json();
    if (!response.ok) return;
    if (payload.status === "deleted") {
      setDocuments((current) => current.filter((item) => item.id !== payload.id));
      setSelectedId("");
      return;
    }
    setDocuments((current) => current.map((item) => (item.id === payload.id ? payload : item)));
    setSelectedId(payload.id);
  }

  async function submitDocumentQuestion(event) {
    event.preventDefault();
    const selected = documents.find((item) => item.id === selectedId);
    if (!selected) return;
    setDocAsking(true);
    setDocError("");
    setDocAnswer(null);
    const payload = { question: docQuestion, scope: docScope };
    if (docScope === "document") payload.document_id = selected.id;
    try {
      const response = await fetch("/ask", {
        method: "POST",
        headers: { "content-type": "application/json", ...authHeaders(user) },
        body: JSON.stringify(payload),
      });
      const body = await response.json();
      if (!response.ok) {
        setDocError(body.error || "unavailable");
        return;
      }
      setDocAnswer(body);
    } catch {
      setDocError("unavailable");
    } finally {
      setDocAsking(false);
    }
  }

  return {
    documents,
    selected: documents.find((item) => item.id === selectedId),
    setSelectedId,
    uploadFile,
    uploadError,
    deleteDocument,
    retryDocument,
    analyseDocument,
    docQuestion,
    setDocQuestion,
    docScope,
    setDocScope,
    submitDocumentQuestion,
    docAsking,
    docAnswer,
    docError,
  };
}
