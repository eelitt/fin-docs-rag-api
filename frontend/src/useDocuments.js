import { useCallback, useEffect, useRef, useState } from "react";
import { isMoving } from "./fields";
import { UPLOAD_ERRORS } from "./labels";
import { authHeaders } from "./session";

export function useDocuments(user) {
  const [documents, setDocuments] = useState([]);
  const documentsRef = useRef([]);
  const boardRead = useRef(0);
  const refreshBoard = useRef(null);
  const [refresh, setRefresh] = useState({});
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
    const previous = new Map(documentsRef.current.map((item) => [item.id, item]));
    const current = next.map((item) => {
      const before = previous.get(item.id);
      if (item.report_version < before?.report_version) {
        return { ...item, report: before.report, report_version: before.report_version };
      }
      return item;
    });
    documentsRef.current = current;
    setDocuments(current);
  }, []);

  function updateReport(id, report, version) {
    commitDocuments(documentsRef.current.map((item) => (
      item.id === id ? { ...item, report, report_version: version } : item
    )));
    refreshBoard.current?.();
  }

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
    commitDocuments([]);
    setRefresh({});
    setSelectedId("");
    setNotices([]);
    if (!user) return;
    let active = true;
    let pending;
    let timer;
    async function pull() {
      if (!active) return;
      clearTimeout(timer);
      pending?.abort();
      pending = new AbortController();
      const seq = ++boardRead.current;
      const controller = pending;
      const timeout = setTimeout(() => controller.abort(), 15000);
      let failed = false;
      try {
        const response = await fetch("/board", { headers: await authHeaders(user), signal: pending.signal });
        if (!response.ok) throw new Error("Board unavailable");
        const body = await response.json();
        if (!Array.isArray(body.documents)) throw new Error("Invalid board");
        if (!active || seq !== boardRead.current) return;
        const previous = documentsRef.current;
        commitDocuments(body.documents);
        noteTransitions(previous, body.documents);
        setRefresh({ last: Date.now() });
      } catch {
        if (!active || seq !== boardRead.current) return;
        failed = true;
        setRefresh((current) => ({ ...current, failed: true }));
      } finally {
        clearTimeout(timeout);
        if (active && seq === boardRead.current) {
          const delay = failed ? 5000 : documentsRef.current.some(isMoving) ? 2000 : 60000;
          timer = setTimeout(pull, delay);
        }
      }
    }
    refreshBoard.current = pull;
    pull();
    return () => {
      active = false;
      refreshBoard.current = null;
      pending?.abort();
      clearTimeout(timer);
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
      const response = await fetch("/upload", { method: "POST", headers: await authHeaders(user), body });
      const payload = await response.json();
      if (!response.ok) {
        setUploadError(UPLOAD_ERRORS[payload.error] || payload.error || "unavailable");
        return;
      }
      stored = payload;
      await refreshBoard.current?.();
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
      const result = await changeDocument(`/documents/${id}/retry`, "POST");
      if (!result.ok || result.payload?.status === "failed") {
        pushNotice({ tone: "danger", message: "Retry did not start processing." });
      } else {
        pushNotice({ tone: "success", message: "Retry requested." });
      }
    } catch {
      pushNotice({ tone: "danger", message: "Retry did not start processing." });
    } finally {
      setRetryingId("");
    }
  }

  function analyseDocument(id) {
    return changeDocument(`/documents/${id}/analysis`, "POST");
  }

  async function changeDocument(path, method) {
    const response = await fetch(path, { method, headers: await authHeaders(user) });
    const payload = await response.json().catch(() => null);
    if (!response.ok || !payload) {
      if (response.status === 409) refreshBoard.current?.();
      return { ok: false, payload };
    }
    refreshBoard.current?.();
    if (payload.status === "deleted") {
      commitDocuments(documentsRef.current.filter((item) => item.id !== payload.id));
      setSelectedId("");
      return { ok: true, payload };
    }
    commitDocuments(documentsRef.current.map((item) => (item.id === payload.id ? payload : item)));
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
        headers: { "content-type": "application/json", ...await authHeaders(user) },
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
    refresh,
    refreshBoard: () => refreshBoard.current?.(),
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
    updateReport,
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
