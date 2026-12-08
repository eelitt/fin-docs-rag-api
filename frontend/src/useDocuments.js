import { useCallback, useEffect, useRef, useState } from "react";
import { isMoving } from "./fields";
import { UPLOAD_ERRORS } from "./labels";
import { isPreviewId, previewDocuments } from "./previewDocuments";
import { authHeaders } from "./session";

function listedOrPreview(documents) {
  return documents.length ? documents : previewDocuments();
}

export function useDocuments(user) {
  const [documents, setDocuments] = useState([]);
  const documentsRef = useRef([]);
  const toastedRef = useRef(new Set());
  const [selectedId, setSelectedId] = useState("");
  const [uploadError, setUploadError] = useState("");
  const [uploadingName, setUploadingName] = useState("");
  const [retryingId, setRetryingId] = useState("");
  const [notices, setNotices] = useState([]);
  const [docQuestion, setDocQuestion] = useState("");
  const [docScope, setDocScope] = useState("document");
  const [docAnswer, setDocAnswer] = useState(null);
  const [docError, setDocError] = useState("");
  const [docAsking, setDocAsking] = useState(false);

  const pushNotice = useCallback((notice) => {
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    setNotices((current) => [...current, { id, ...notice }].slice(-4));
  }, []);

  const dismissNotice = useCallback((id) => {
    setNotices((current) => current.filter((item) => item.id !== id));
  }, []);

  const commitDocuments = useCallback((next) => {
    documentsRef.current = next;
    setDocuments(next);
  }, []);

  const noteTransitions = useCallback((previous, next) => {
    if (!previous.length) return;
    for (const doc of next) {
      const before = previous.find((item) => item.id === doc.id);
      if (!before || before.status === doc.status) continue;
      if (doc.status !== "completed" && doc.status !== "failed") continue;
      const key = `${doc.id}:${before.status}:${doc.status}`;
      if (toastedRef.current.has(key)) continue;
      toastedRef.current.add(key);
      pushNotice({
        tone: doc.status === "completed" ? "success" : "danger",
        message: doc.status === "completed" ? `${doc.name} is ready` : `${doc.name} needs attention`,
      });
    }
  }, [pushNotice]);

  useEffect(() => {
    if (!user) {
      commitDocuments([]);
      setSelectedId("");
      setNotices([]);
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
          if (stop) return;
          const next = listedOrPreview(body.documents || []);
          const previous = documentsRef.current;
          commitDocuments(next);
          noteTransitions(previous, next);
        })
        .catch(() => {
          if (!stop) commitDocuments(previewDocuments());
        });
    };
    pull();
    const timer = setInterval(() => {
      const current = documentsRef.current;
      if (current.some((item) => !isPreviewId(item.id) && isMoving(item))) pull();
    }, 2000);
    return () => {
      stop = true;
      clearInterval(timer);
    };
  }, [user, commitDocuments, noteTransitions]);

  function selectDocument(id) {
    setSelectedId(id);
  }

  async function uploadFile(file) {
    setUploadError("");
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
      const next = listed.documents || [];
      const previous = documentsRef.current;
      commitDocuments(next);
      noteTransitions(previous, next);
    } catch {
      if (!stored) setUploadError(UPLOAD_ERRORS.unavailable);
    } finally {
      setUploadingName("");
    }
    if (stored) {
      pushNotice({ tone: "success", message: `${file.name} uploaded` });
      if (stored.status === "failed") {
        pushNotice({ tone: "danger", message: `${file.name} needs attention` });
      }
      setSelectedId(stored.status === "failed" ? stored.id : "");
    }
  }

  async function deleteDocument(id) {
    const name = documentsRef.current.find((item) => item.id === id)?.name || "Document";
    if (isPreviewId(id)) {
      commitDocuments(documentsRef.current.filter((item) => item.id !== id));
      setSelectedId("");
      pushNotice({ tone: "success", message: `${name} deleted` });
      return;
    }
    try {
      const result = await changeDocument(`/documents/${id}`, "DELETE");
      if (!result.ok) pushNotice({ tone: "danger", message: "This document could not be deleted." });
      else pushNotice({ tone: "success", message: `${name} deleted` });
    } catch {
      pushNotice({ tone: "danger", message: "This document could not be deleted." });
    }
  }

  async function retryDocument(id) {
    setRetryingId(id);
    try {
      if (isPreviewId(id)) {
        const updated = new Date().toISOString();
        commitDocuments(
          documentsRef.current.map((item) =>
            item.id === id ? { ...item, status: "extracting", error: "", updated } : item,
          ),
        );
        setSelectedId(id);
        return;
      }
      const result = await changeDocument(`/documents/${id}/retry`, "POST");
      if (!result.ok || result.payload?.status === "failed") {
        pushNotice({ tone: "danger", message: "Retry did not start processing." });
      }
    } catch {
      pushNotice({ tone: "danger", message: "Retry did not start processing." });
    } finally {
      setRetryingId("");
    }
  }

  function analyseDocument(id) {
    if (isPreviewId(id)) {
      const updated = new Date().toISOString();
      commitDocuments(
        documentsRef.current.map((item) =>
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
      commitDocuments(documentsRef.current.filter((item) => item.id !== payload.id));
      setSelectedId("");
      return { ok: true, payload };
    }
    commitDocuments(documentsRef.current.map((item) => (item.id === payload.id ? payload : item)));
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
    notices,
    dismissNotice,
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
