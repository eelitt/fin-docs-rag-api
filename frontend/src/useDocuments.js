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
  const [uploadingName, setUploadingName] = useState("");
  const [retryingId, setRetryingId] = useState("");
  const [actionNotice, setActionNotice] = useState("");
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

  function selectDocument(id) {
    setActionNotice("");
    setSelectedId(id);
  }

  async function uploadFile(file) {
    setUploadError("");
    setActionNotice("");
    setUploadingName(file.name);
    let stored = null;
    try {
      const body = new FormData();
      body.append("file", file);
      const response = await fetch("/upload", { method: "POST", headers: authHeaders(user), body });
      const payload = await response.json();
      if (!response.ok) {
        setUploadError(UPLOAD_ERRORS[payload.error] || payload.error || "unavailable");
        return;
      }
      stored = payload;
      const board = await fetch("/board", { headers: authHeaders(user) });
      const listed = await board.json();
      setDocuments(listed.documents || []);
    } catch {
      if (!stored) setUploadError(UPLOAD_ERRORS.unavailable);
    } finally {
      setUploadingName("");
    }
    if (stored) setSelectedId(stored.status === "failed" ? stored.id : "");
  }

  async function deleteDocument(id) {
    setActionNotice("");
    if (isPreviewId(id)) {
      setDocuments((current) => current.filter((item) => item.id !== id));
      setSelectedId("");
      return;
    }
    try {
      const result = await changeDocument(`/documents/${id}`, "DELETE");
      if (!result.ok) setActionNotice("This document could not be deleted.");
    } catch {
      setActionNotice("This document could not be deleted.");
    }
  }

  async function retryDocument(id) {
    setActionNotice("");
    setRetryingId(id);
    try {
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
      const result = await changeDocument(`/documents/${id}/retry`, "POST");
      if (!result.ok || result.payload?.status === "failed") {
        setActionNotice("Retry did not start processing.");
      }
    } catch {
      setActionNotice("Retry did not start processing.");
    } finally {
      setRetryingId("");
    }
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
    const payload = await response.json().catch(() => null);
    if (!response.ok || !payload) return { ok: false, payload };
    if (payload.status === "deleted") {
      setDocuments((current) => current.filter((item) => item.id !== payload.id));
      setSelectedId("");
      return { ok: true, payload };
    }
    setDocuments((current) => current.map((item) => (item.id === payload.id ? payload : item)));
    setSelectedId(payload.id);
    return { ok: true, payload };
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
    setSelectedId: selectDocument,
    uploadFile,
    uploadError,
    uploadingName,
    actionNotice,
    retryingId,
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
