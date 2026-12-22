import { useEffect, useRef, useState } from "react";
import { statedValue } from "./fields";
import { authHeaders } from "./session";
import { Citation, ReportFields } from "./ReportFields";

const SUGGESTIONS = [
  "What is the ongoing cost?",
  "What does this fund invest in?",
  "What risks does the document list?",
  "What is the recommended holding period?",
];

const CHAT_REASONS = {
  out_of_context: "That question is about another fund or another document.",
  not_in_corpus: "This report and this document do not state that.",
  advice_refused: "This question asks for investment advice.",
  ungrounded: "The answer could not be tied to a quote in this document.",
};

const CHAT_ERRORS = {
  rate_limited: "The question limit for this chat is used up. Try again later.",
  unavailable: "The question could not be answered just now.",
  unauthorized: "Sign in again to ask about this report.",
  not_found: "This report is no longer available.",
};

export function ReportPage({ document, onBack, onReportUpdate, user, refresh, onRefresh, Chat = ReportChat }) {
  const [compact, setCompact] = useState(() => window.innerWidth < 960);
  const [collapsed, setCollapsed] = useState(false);
  const [mobileChat, setMobileChat] = useState(false);
  const [prompt, setPrompt] = useState(null);
  const initialVersion = useRef(document?.report_version);
  const version = document?.report_version;
  useEffect(() => {
    if (!initialVersion.current && version) initialVersion.current = version;
  }, [version]);
  const report = document?.report;
  const fields = report?.fields || document?.fields;
  const canChat = Boolean(report && version);
  const showChat = canChat && (compact ? mobileChat : !collapsed);
  const back = useRef(null);

  useEffect(() => {
    back.current?.focus();
    const resize = () => setCompact(window.innerWidth < 960);
    window.addEventListener("resize", resize);
    return () => window.removeEventListener("resize", resize);
  }, []);

  function ask(text, cell) {
    setCollapsed(false);
    setMobileChat(true);
    setPrompt({ text, version, cell });
  }

  return (
    <main className="report-page" onKeyDown={event => {
      if (event.key === "Escape" && showChat) {
        setCollapsed(true);
        setMobileChat(false);
        back.current?.focus();
      }
    }}>
      <header className="report-bar">
        <button ref={back} onClick={() => onBack()}>← Processing board</button>
        {canChat && (compact ? <div className="metric-switch">
          <button aria-pressed={!mobileChat} onClick={() => setMobileChat(false)}>Report</button>
          <button aria-pressed={mobileChat} onClick={() => setMobileChat(true)}>Ask</button>
        </div> : <button aria-expanded={showChat} onClick={() => setCollapsed(!collapsed)}>
          {showChat ? "Hide chat" : "Ask this document"}
        </button>)}
      </header>
      {refresh.failed && <div role="alert" className="report-warning">Updates interrupted. <button onClick={onRefresh}>Refresh</button></div>}
      {!fields ? <p className="report-empty" role="status">{refresh.last ? "This report is unavailable." : "Loading report…"}</p> : (
        <div className="reading-area">
          <article className="report-content" hidden={compact && showChat}>
            <div className="report-paper">
              <div className="report-label">{!report ? "Extracted fields" : document.status === "completed" ? "Document report" : "Previous report"}</div>
              <h1>{statedValue(fields.product_name) || document.name}</h1>
              <p className="report-meta">{[document.sourceLabel || "User-supplied PDF", statedValue(fields.isin), statedValue(fields.product_name) && document.name].filter(Boolean).join(" · ")}</p>
              {!report && <p>These are extracted fields. Questions are available when the report is ready.</p>}
              {report && document.status !== "completed" && <p className="report-warning">
                {document.status === "failed" ? "The latest analysis failed." : "Processing is still underway."} You are viewing the previous report.
              </p>}
              <ReportFields key={version} fields={fields} summary={report?.summary || []} onAsk={canChat ? ask : null} />
            </div>
          </article>
          {canChat && <Chat key={version} document={document} version={version} user={user}
            visible={showChat} prompt={prompt?.version === version ? prompt : null}
            updated={Boolean(initialVersion.current && initialVersion.current !== version)}
            onBack={onBack} onReportUpdate={onReportUpdate} />}
        </div>
      )}
    </main>
  );
}

function ReportChat({ document, version, user, onReportUpdate, onBack, visible, prompt, updated }) {
  const [question, setQuestion] = useState("");
  const [thread, setThread] = useState([]);
  const [asking, setAsking] = useState(false);
  const [retry, setRetry] = useState("");
  const [chatNote, setChatNote] = useState(updated ? "The report was updated." : "");
  const askSeq = useRef(0);
  const input = useRef(null);
  const log = useRef(null);
  useEffect(() => () => { askSeq.current += 1; }, []);
  useEffect(() => {
    if (prompt) fillQuestion(prompt.text);
  }, [prompt]);
  useEffect(() => {
    if (visible) log.current.scrollTop = log.current.scrollHeight;
  }, [thread, asking, visible]);

  function fillQuestion(text) {
    setQuestion(text);
    setChatNote("");
    setRetry("");
    input.current?.focus();
  }

  async function sendQuestion(event) {
    event.preventDefault();
    const asked = question.trim();
    if (!asked || asking) return;
    const seq = askSeq.current + 1;
    askSeq.current = seq;
    setAsking(true);
    setQuestion("");
    setRetry("");
    setChatNote("");
    const history = thread.slice(-6).map((item) => ({
      question: item.question,
      answer: Array.from(item.answer).slice(0, 2000).join(""),
    }));
    try {
      const response = await fetch(`/documents/${document.id}/chat`, {
        method: "POST",
        headers: { "content-type": "application/json", ...await authHeaders(user) },
        body: JSON.stringify({ question: asked, history, report_version: version }),
      });
      const body = await response.json().catch(() => ({}));
      if (seq !== askSeq.current) return;
      if (response.status === 401) {
        onBack(CHAT_ERRORS.unauthorized);
        return;
      }
      if (response.status === 404) {
        onBack(CHAT_ERRORS.not_found);
        return;
      }
      if (response.status === 409 && body.error === "report_updated") {
        onReportUpdate(document.id, body.report, body.report_version);
        return;
      }
      if (!response.ok) {
        setChatNote(CHAT_ERRORS[body.error] || CHAT_ERRORS.unavailable);
        setQuestion(current => current || asked);
        setRetry(asked);
        return;
      }
      const answer = body.answer || CHAT_REASONS[body.reason] || "This report and this document do not state that.";
      setThread((current) => [
        ...current,
        {
          question: asked,
          answer,
          citations: body.citations || [],
          source: body.answer ? body.source || "" : "",
        },
      ]);
    } catch {
      if (seq !== askSeq.current) return;
      setChatNote(CHAT_ERRORS.unavailable);
      setQuestion(current => current || asked);
      setRetry(asked);
    } finally {
      if (seq === askSeq.current) setAsking(false);
    }
  }

  return (
    <aside className="report-chat" hidden={!visible} aria-label="Ask this document">
      <header>
        <h2>Ask this document</h2>
        <p>Chat clears when you leave this report or it updates. Do not enter personal data.</p>
      </header>
      <div className="chat-log" ref={log} role="log" aria-label="Conversation">
        {!thread.length && !asking && <div className="chat-examples">
          <strong>Suggested questions</strong>
          {SUGGESTIONS.map(text => <button key={text} onClick={() => fillQuestion(text)}>{text}</button>)}
        </div>}
        {thread.map((item, index) => <div className="chat-turn" key={index}>
          <p className="chat-user">{item.question}</p>
          <p className="chat-assistant">{item.answer}</p>
          {item.source && <strong className="chat-source">{item.source === "report" ? "From the user-supplied PDF report" : "From the user-supplied PDF"}</strong>}
          {item.citations.map((citation, i) => <Citation citation={citation} key={i} />)}
        </div>)}
        {asking && <p role="status">Finding an answer…</p>}
      </div>
      <form onSubmit={sendQuestion}>
        {chatNote && <p className="chat-note" role="status">{chatNote}</p>}
        <label htmlFor="report-question">Your question</label>
        <textarea id="report-question" ref={input} rows={3} maxLength={1000} value={question}
          placeholder="Ask about this report…"
          onChange={event => { setQuestion(event.target.value); setRetry(""); }}
          onKeyDown={event => {
            if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault();
              event.currentTarget.form.requestSubmit();
            }
          }} />
        <button disabled={asking || !question.trim()}>{asking ? "Asking…" : retry && retry === question ? "Retry" : "Send"}</button>
      </form>
    </aside>
  );
}
