import { useEffect, useRef, useState } from "react";
import { authHeaders } from "./session";
import "./Evaluation.css";

const stages = {
  queued: "Queue",
  intake: "Intake",
  parse: "PDF extraction",
  extraction_assist: "Text check",
  index: "Indexing",
  analysis: "AI analysis",
  report: "Report generation",
};
const tabs = {
  jobs: "Jobs",
  failures: "Failures",
  runs: "Eval runs",
  roles: "AI roles",
  asks: "Ask log",
  usage: "Usage",
};
const label = (key) => stages[key] || key || "Unknown";
const num = (n) => (n == null ? "—" : Number(n).toLocaleString(undefined, { maximumFractionDigits: 2 }));
const stamp = (date) => new Date(date).toLocaleString();
const usd = (value) => (value == null ? "—" : "$" + money(value));
function seconds(n) {
  if (n == null) return "—";
  return n < 60 ? num(n) + "s" : Math.floor(n / 60) + "m " + Math.floor(n % 60) + "s";
}
function elapsed(job) {
  const end = ["running", "queued"].includes(job.status) ? Date.now() : Date.parse(job.updated);
  return seconds(Math.max(0, end - Date.parse(job.created)) / 1000);
}

function useData(path, user, revision) {
  const [state, set] = useState({});
  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    pull(path, user, controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) set({ path, data, at: new Date() });
      })
      .catch((error) => {
        if (!controller.signal.aborted)
          set((old) => ({ ...(old.path === path ? old : {}), path, error: error.message }));
      });
    return () => controller.abort();
  }, [path, user, revision]);
  return state.path === path ? state : {};
}

export function EvalPage({ user, hash }) {
  const [, type, id, event] = hash.split("/");
  const path =
    id && /^[a-zA-Z0-9_-]+$/.test(id) && ["jobs", "runs"].includes(type) ? "/eval/" + type + "/" + id : "";
  const [revision, refresh] = useState(0);
  const [tab, select] = useState("jobs");
  const [filter, change] = useState({ q: "", status: "", stage: "", page: 1 });
  const scroll = useRef(null);
  const overview = useData(path ? "" : "/eval/overview", user, revision);
  const detail = useData(path, user, revision);
  const listing = ["jobs", "runs", "failures"].includes(tab);
  const o = overview.data;
  const legacy = o && !o.metrics;
  const list = useData(
    o?.metrics && listing ? "/eval/" + tab + "?" + new URLSearchParams(filter) : "",
    user,
    revision,
  );
  const active = o?.jobs.running || o?.jobs.queued || ["running", "queued"].includes(detail.data?.job?.status);
  useEffect(() => {
    if (!active) return;
    const timer = setInterval(() => refresh((n) => n + 1), 15000);
    return () => clearInterval(timer);
  }, [active]);
  useEffect(() => {
    window.scrollTo(0, path ? 0 : (scroll.current ?? 0));
  }, [path]);
  function remember() {
    scroll.current = window.scrollY;
  }
  function back() {
    if (scroll.current != null) history.back();
    else location.hash = "eval";
  }
  function switchTab(key) {
    select(key);
    change({ q: "", status: "", stage: "", page: 1 });
  }
  const current = path ? detail : overview;
  return (
    <main className="eval-page">
      <header className="ev-head">
        <div>
          <h1>Evaluation</h1>
          <span>Document processing and model quality</span>
        </div>
        <div>
          {current.at && <small>Updated {current.at.toLocaleTimeString()}</small>}
          <button onClick={() => refresh((n) => n + 1)}>Refresh</button>
        </div>
      </header>
      {current.error && (
        <p role="alert" className="error">
          {current.error}
        </p>
      )}
      {path && (
        <button className="back" onClick={back}>
          ← Back to evaluation
        </button>
      )}
      {!current.data && !current.error && <PageSkeleton detail={path ? type : null} />}
      {path &&
        detail.data &&
        (type === "jobs" ? <JobDetail job={detail.data} eventId={event} /> : <RunDetail run={detail.data} />)}
      {o && (
        <div hidden={!!path}>
          {legacy && (
            <p className="ev-alert" role="status">
              This server provides recent records only. Detailed metrics and retry history require the updated API.
            </p>
          )}
          <Summary o={o} />
          <section className="panel">
            <div className="ev-head">
              <h2>Recent failures</h2>
              <button
                onClick={() => {
                  switchTab("failures");
                  document.getElementById("activity").scrollIntoView();
                }}
              >
                View all →
              </button>
            </div>
            <Rows rows={o.failures} tab="failures" remember={remember} />
          </section>
          <section className="panel" id="activity">
            <nav aria-label="Evaluation sections">
              {Object.entries(tabs).map(([key, title]) => (
                <button key={key} aria-pressed={tab === key} onClick={() => switchTab(key)}>
                  {title}
                </button>
              ))}
            </nav>
            {listing && legacy && (
              <Rows rows={(tab === "jobs" ? o.recent_jobs : o[tab]) ?? []} tab={tab} remember={remember} />
            )}
            {listing && !legacy && (
              <>
                {tab !== "runs" && <Filters filter={filter} change={change} />}
                {list.error && (
                  <p role="alert" className="error">
                    {list.error}
                  </p>
                )}
                {list.data ? (
                  <>
                    <Rows rows={list.data.rows} tab={tab} remember={remember} />
                    <div className="ev-pages">
                      <button
                        disabled={filter.page === 1}
                        onClick={() => change({ ...filter, page: filter.page - 1 })}
                      >
                        Previous
                      </button>
                      Page {filter.page}
                      <button
                        disabled={!list.data.more}
                        onClick={() => change({ ...filter, page: filter.page + 1 })}
                      >
                        Next
                      </button>
                    </div>
                  </>
                ) : (
                  !list.error && <TableSkeleton tab={tab} />
                )}
              </>
            )}
            {tab === "roles" && <Roles o={o} />}
            {tab === "usage" && <Usage usage={o.usage} />}
            {tab === "asks" && <AskLog overview={o} />}
          </section>
        </div>
      )}
    </main>
  );
}

function Summary({ o }) {
  const j = o.jobs,
    d = o.documents,
    m = o.metrics ?? {};
  const done = j.completed || 0,
    failed = j.failed || 0;
  const total = Object.values(d).reduce((a, b) => a + b, 0);
  const active = total - (d.completed || 0) - (d.deleted || 0) - (d.failed || 0);
  const recovered = m.causes?.reduce((n, r) => n + r.recovered, 0);
  const totals = (key) => (m.roles ?? []).reduce((n, r) => n + (r[key] || 0), 0);
  const measured = m.roles?.some((r) => r.calls > r.missing);
  const cells = [
    [
      "Documents",
      num(total),
      active +
        " active · " +
        (d.completed || 0) +
        " completed · " +
        (d.failed || 0) +
        " failed · " +
        (d.deleted || 0) +
        " deleted",
    ],
    [
      "Completed jobs",
      num(done),
      done + failed
        ? num((100 * done) / (done + failed)) + "% success · completed and failed jobs"
        : "No finished jobs",
    ],
    [
      "Failed jobs",
      num(failed),
      recovered == null ? "Recovery history unavailable" : recovered + " historical failures recovered",
    ],
    [
      "In progress",
      num((j.running || 0) + (j.queued || 0)),
      (j.queued || 0) +
        " queued · " +
        (j.running || 0) +
        " running · " +
        num(m.retrying) +
        " retrying · " +
        (j.stopped || 0) +
        " stopped",
    ],
    [
      "Recorded tokens",
      num(totals("tokens") || Object.values(o.tokens ?? {}).reduce((a, b) => a + b, 0) || null),
      done && totals("completed_tokens")
        ? num(totals("completed_tokens") / done) + " per completed job"
        : "Job calls",
    ],
    [
      "Estimated cost",
      usd(measured ? totals("cost") : null),
      done && totals("measured_completed")
        ? usd(totals("completed_cost") / done) + " per completed job"
        : "Job calls",
    ],
    ["Median duration", seconds(m.median), "Completed jobs · includes queue"],
    ["P95 duration", seconds(m.p95), "Completed jobs · includes queue"],
  ];
  return (
    <>
      <div className="ev-grid">
        {cells.map(([name, value, note]) => (
          <div key={name}>
            <span>{name}</span>
            <strong className={name === "Failed jobs" && failed ? "error" : ""}>{value}</strong>
            <small>{note}</small>
          </div>
        ))}
      </div>
      <p className="ev-note">
        All retained records · Job usage excludes Ask. Older jobs and calls with missing usage may have incomplete
        totals.
      </p>
    </>
  );
}

function Filters({ filter, change }) {
  const bind = (key) => ({
    value: filter[key],
    onChange: (e) => change({ ...filter, [key]: e.target.value, page: 1 }),
  });
  return (
    <div className="ev-filters">
      <input
        type="search"
        aria-label="Search jobs"
        placeholder="Filename, job ID or trace ID"
        maxLength={200}
        {...bind("q")}
      />
      <select aria-label="Current job status" {...bind("status")}>
        <option value="">All job statuses</option>
        {["completed", "failed", "queued", "running", "stopped"].map((x) => (
          <option key={x}>{x}</option>
        ))}
      </select>
      <select aria-label="Stage" {...bind("stage")}>
        <option value="">All stages</option>
        {Object.keys(stages).map((x) => (
          <option key={x} value={x}>
            {label(x)}
          </option>
        ))}
      </select>
    </div>
  );
}

const columns = {
  runs: ["Suite", "Result", "Git", "Deployment", "When"],
  failures: ["Document", "Stage", "Reason", "Current job", "When"],
  jobs: ["Document", "Operation", "Stage", "Status", "Duration", "Tokens", "Updated"],
};

function SkeletonLine({ width, height }) {
  return <span className="ev-skeleton" style={{ width, height }} />;
}

function TableSkeleton({ tab }) {
  return (
    <div role="status" aria-label={`Loading ${tabs[tab]}`} className="ev-scroll">
      <table aria-hidden="true">
        <thead>
          <tr>
            {columns[tab].map((name) => (
              <th key={name}>{name}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {[0, 1, 2, 3, 4].map((row) => (
            <tr key={row}>
              {columns[tab].map((name, col) => (
                <td key={name}>
                  <SkeletonLine width={`${90 - ((row + col) % 3) * 14}%`} />
                  {col === 0 && tab !== "runs" && <SkeletonLine width="55%" />}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function PageSkeleton({ detail }) {
  if (detail) {
    const job = detail === "jobs";
    return (
      <section className="panel" role="status" aria-label={job ? "Loading job" : "Loading eval run"}>
        <div aria-hidden="true">
          <SkeletonLine width="38%" height={22} />
          <SkeletonLine width="65%" />
          <h3>{job ? "Execution timeline" : "Phases"}</h3>
          <ol className={job ? "ev-timeline" : "ev-phase-skeleton"}>
            {["40%", "55%", "32%", "46%", "38%"].map((width) => (
              <li key={width}>
                <SkeletonLine width={76} />
                <SkeletonLine width={width} />
              </li>
            ))}
          </ol>
        </div>
      </section>
    );
  }
  return (
    <div role="status" aria-label="Loading evaluation overview">
      <div aria-hidden="true">
        <div className="ev-grid">
          {Array.from({ length: 8 }, (_, i) => (
            <div key={i}>
              <SkeletonLine width="58%" />
              <SkeletonLine width={i % 2 ? "32%" : "42%"} height={26} />
              <SkeletonLine width="84%" />
            </div>
          ))}
        </div>
        <p className="ev-note">
          <SkeletonLine width="65%" />
        </p>
        <section className="panel">
          <div className="ev-head">
            <h2>Recent failures</h2>
          </div>
          <TableSkeleton tab="failures" />
        </section>
        <section className="panel">
          <SkeletonLine width="48%" height={24} />
          <TableSkeleton tab="jobs" />
        </section>
      </div>
    </div>
  );
}

function Rows({ rows, tab, remember }) {
  const runs = tab === "runs",
    failures = tab === "failures";
  const heads = columns[tab];
  if (!rows.length) return <p className="intro">No {tabs[tab].toLowerCase()} found.</p>;
  return (
    <div className="ev-scroll">
      <table>
        <thead>
          <tr>
            {heads.map((h) => (
              <th key={h}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            const href =
              "#eval/" +
              (runs ? "runs" : "jobs") +
              "/" +
              encodeURIComponent(r.id) +
              (failures && r.event_id ? "/" + r.event_id : "");
            return (
              <tr
                key={href}
                className="ev-row"
                onClick={(e) => {
                  remember();
                  if (!e.target.closest("a") && !window.getSelection().toString()) location.hash = href;
                }}
              >
                <td>
                  <a href={href}>{runs ? r.suite : r.name}</a>
                  {!runs && <small>{r.actor}</small>}
                </td>
                {runs ? (
                  <>
                    <td>
                      <Mark kind={r.ok ? "ok" : "failed"}>{r.ok ? "Passed" : "Failed"}</Mark>
                      {!r.ok && <FailNote row={r} />}
                    </td>
                    <td>{short(r.git_sha)}</td>
                    <td>{r.deployment}</td>
                    <td>{stamp(r.time)}</td>
                  </>
                ) : (
                  <>
                    {!failures && <td>{r.type === "index" ? "Upload" : "Re-analysis"}</td>}
                    <td>{label(r.stage)}</td>
                    {failures && <td className="error">{r.reason}</td>}
                    <td>
                      {failures && r.status === "completed" ? (
                        <Mark kind="ok">recovered</Mark>
                      ) : (
                        <StatusText status={r.status} />
                      )}
                    </td>
                    {!failures && (
                      <>
                        <td>{elapsed(r)}</td>
                        <td>{num(r.tokens)}</td>
                      </>
                    )}
                    <td>{stamp(r.occurred || r.updated)}</td>
                  </>
                )}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function Roles({ o }) {
  const m = o.metrics;
  if (!m) return <Counts title="Recorded job tokens by role" counts={o.tokens || {}} />;
  return (
    <>
      <h2>Job roles</h2>
      <p>
        {num(m.retried)} completed jobs with recorded retries · {num(m.passes)} average successful analysis calls
        per measured completed job
      </p>
      <RoleTable rows={m.roles} />
      <p className="ev-note">
        One call includes its model retries. Missing usage can lower totals. Deterministic checks are excluded.
      </p>
      <h3>Failure history</h3>
      {m.causes?.length ? (
        <table>
          <thead>
            <tr>
              <th>Stage</th>
              <th>Cause</th>
              <th>Failures</th>
              <th>Recovered</th>
            </tr>
          </thead>
          <tbody>
            {m.causes.map((r, i) => (
              <tr key={i}>
                <td>{label(r.stage)}</td>
                <td>{r.cause || "Unknown"}</td>
                <td>{r.failures}</td>
                <td>{r.recovered}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p>No failures recorded.</p>
      )}
      <Counts title="Field outcomes · latest analysis per document" counts={o.fields} />
      <h3>Ask roles · latest {o.usage.asks_retained} retained traces</h3>
      <RoleTable rows={m.ask_roles} />
    </>
  );
}

function RoleTable({ rows = [] }) {
  if (!rows.length) return <p>No model calls recorded.</p>;
  return (
    <div className="ev-scroll">
      <table>
        <thead>
          <tr>
            {["Role", "Calls", "Failed", "Input", "Output", "Total", "Est. cost", "Avg. ms", "Missing usage"].map(
              (x) => (
                <th key={x}>{x}</th>
              ),
            )}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={`${r.surface || "jobs"}-${r.role}`}>
              <td>{r.surface === "report_chat" ? `Report chat · ${r.role}` : r.role}</td>
              <td>{num(r.calls)}</td>
              <td>{num(r.failed)}</td>
              <td>{num(r.calls === r.missing ? null : r.inputs)}</td>
              <td>{num(r.calls === r.missing ? null : r.outputs)}</td>
              <td>{num(r.tokens || null)}</td>
              <td>{usd(r.calls === r.missing ? null : r.cost)}</td>
              <td>{num(r.latency)}</td>
              <td>{num(r.missing)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const events = {
  submitted: "Submitted",
  claimed: "Worker started",
  redelivery: "Queue redelivery",
  started: "Started",
  skipped: "Already complete",
  finished: "Finished",
  stage_retry: "Automatic stage retry",
  manual_retry: "Manual retry requested",
  retry_send_failed: "Retry submission failed",
  lock_lost: "Queue lock lost",
  stopped: "Stopped",
  failed: "Failed",
  completed: "Completed",
  model_ok: "Model responded",
  model_failed: "Model request failed",
  model_retry: "Model retry",
  evidence: "Evidence retained",
  validated: "Report fields checked",
  more_evidence: "Additional evidence requested",
  no_evidence: "No usable evidence",
};
function describe(e) {
  const d = e.details;
  return [
    label(e.stage),
    d.role,
    d.pass_number && "pass " + d.pass_number,
    events[e.kind] || e.kind,
    d.attempt > 1 && "stage attempt " + d.attempt,
    d.model_attempt && "model attempt " + d.model_attempt,
    d.prompt,
    d.count && d.count + " chunks",
    d.dropped != null && d.dropped + " claims dropped",
  ]
    .filter(Boolean)
    .join(" · ");
}

function Timeline({ items, selected }) {
  const starts = new Map();
  return (
    <ol className="ev-timeline">
      {items.map((e) => {
        const key = [e.execution, e.stage, e.details.attempt].join("/");
        if (e.kind === "started") starts.set(key, Date.parse(e.time));
        const duration =
          starts.has(key) && ["finished", "stage_retry", "failed", "lock_lost"].includes(e.kind)
            ? seconds((Date.parse(e.time) - starts.get(key)) / 1000)
            : "";
        return (
          <li key={e.id} className={(e.cause ? "issue " : "") + (selected === e ? "selected" : "")}>
            <time title={stamp(e.time)}>{new Date(e.time).toLocaleTimeString()}</time>
            <div>
              {describe(e)} {duration && <b> · {duration}</b>}
              {e.reason && <small>{e.reason}</small>}
            </div>
          </li>
        );
      })}
    </ol>
  );
}

function CopyId({ name, value }) {
  const [copied, set] = useState(false);
  return (
    <p>
      {name} <code>{value}</code>{" "}
      <button
        onClick={async () => {
          try {
            await navigator.clipboard.writeText(value);
            set(true);
          } catch {
            set(false);
          }
        }}
      >
        {copied ? "Copied" : "Copy"}
      </button>
    </p>
  );
}

function JobDetail({ job, eventId }) {
  const j = job.job,
    items = job.events ?? [];
  const failures = items.filter((e) => e.kind === "failed");
  const selected = eventId
    ? failures.find((e) => String(e.id) === eventId)
    : j.status === "failed"
      ? failures.at(-1)
      : null;
  const before = selected ? items.slice(0, items.indexOf(selected)) : items;
  const last = before.findLast((e) => ["finished", "model_ok", "validated", "evidence"].includes(e.kind));
  const recovered = failures.length > 0 && j.status === "completed";
  return (
    <section className="panel">
      <div className="ev-head">
        <h2>{job.name}</h2>
        <StatusText status={j.status} />
      </div>
      <p className="intro">
        {j.type === "index" ? "Upload" : "Re-analysis"} · {job.actor} · {stamp(j.created)} · {elapsed(j)} ·{" "}
        {usd(job.cost_usd)} estimated
      </p>
      {eventId && !selected && <p className="error">This failure event is unavailable.</p>}
      {(selected || j.status === "failed") && (
        <div className="ev-alert">
          <h3>{selected?.stage || j.stage ? label(selected?.stage || j.stage) + " failed" : "Job failed"}</h3>
          <p>{selected?.reason || j.reason || "The exact cause was not recorded."}</p>
          {selected && (
            <p>
              {stamp(selected.time)} · {describe(selected)}
            </p>
          )}
          {last && <p>Last success · {describe(last)}</p>}
        </div>
      )}
      {recovered && (
        <p className="ev-success">
          Recovered after {failures.length} recorded {failures.length === 1 ? "failure" : "failures"}. Completed{" "}
          {stamp(j.updated)}.
        </p>
      )}
      <h3>Execution timeline</h3>
      {items.some((e) => e.details.legacy) && <p>Earlier failure details are incomplete.</p>}
      {items.length ? (
        <Timeline items={items} selected={selected} />
      ) : (
        <p>Detailed history was not recorded for this job. Only saved job information is available.</p>
      )}
      <details>
        <summary>Role calls and usage ({job.roles.length})</summary>
        <div className="ev-scroll">
          <table>
            <thead>
              <tr>
                <th>Role</th>
                <th>Prompt</th>
                <th>Pass</th>
                <th>Deployment</th>
                <th>Model</th>
                <th>Latency</th>
                <th>Tokens</th>
                <th>In</th>
                <th>Out</th>
                <th>Cost</th>
                <th>Evidence</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {job.roles.map((call, index) => (
                <tr key={`${call.role}-${index}`}>
                  <td>{call.role}</td>
                  <td>{call.prompt_version}</td>
                  <td>{call.pass_number ?? ""}</td>
                  <td>{call.deployment}</td>
                  <td>{call.model_version}</td>
                  <td>{call.latency_ms ? call.latency_ms + " ms" : "—"}</td>
                  <td>{call.tokens || "—"}</td>
                  <td>{call.tokens ? call.input_tokens : "—"}</td>
                  <td>{call.tokens ? call.output_tokens : "—"}</td>
                  <td>{usd(call.cost_usd)}</td>
                  <td>{call.evidence_ids.join(", ")}</td>
                  <td>{call.status}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
      <details>
        <summary>Checked fields and rejected claims ({job.fields.length} fields)</summary>
        <h3>Checked fields</h3>
        <table>
          <thead>
            <tr>
              <th>Field</th>
              <th>State</th>
              <th>Quote</th>
              <th>Number</th>
            </tr>
          </thead>
          <tbody>
            {job.fields.map((field) => (
              <tr key={field.path}>
                <td>{field.path}</td>
                <td>{field.state}</td>
                <td>{field.quote || ""}</td>
                <td>{field.number ?? ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <h3>Scorer</h3>
        <Scorer copy={job.scorer} />
      </details>
      <details>
        <summary>Technical diagnostics</summary>
        <CopyId name="Job" value={j.id} />
        <CopyId name="Document" value={j.document_id} />
        <CopyId name="Trace" value={j.trace_id} />
        <p>Current error code · {j.error_code || "—"}</p>
        <pre className="eval-json">{JSON.stringify(items, null, 2)}</pre>
      </details>
    </section>
  );
}

function Scorer({ copy }) {
  if (!copy) return <p className="intro">No scorer copy.</p>;
  const dropped = copy.dropped || [];
  return (
    <>
      {dropped.length ? (
        <table>
          <thead>
            <tr>
              <th>Dropped field</th>
              <th>Quote</th>
            </tr>
          </thead>
          <tbody>
            {dropped.map((claim, index) => (
              <tr key={index}>
                <td>{claim.field || ""}</td>
                <td>{claim.quote || ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p className="intro">No dropped claims.</p>
      )}
      <pre className="eval-json">{JSON.stringify(copy.analysis ?? copy, null, 2)}</pre>
    </>
  );
}

function RunDetail({ run }) {
  const report = run.report || {};
  const failedPhases = Object.entries(report.phases || {}).flatMap(([phase, value]) =>
    (value.failures || []).map((item) => ({ ...item, phase })),
  );
  const rules = [
    report.answered_when_absent > 0 && "The suite requires zero answers when evidence is absent.",
    report.abstained_when_present > 0 && "The suite requires an answer when evidence is present.",
    failedPhases.length > 0 &&
      "All phases must pass. Failed phases include " +
        [...new Set(failedPhases.map((row) => row.phase))].join(", ") +
        ".",
    run.first_miss && "First recorded miss · " + run.first_miss,
  ].filter(Boolean);
  const rule = rules.join(" ") || "No specific failure rule was recorded.";
  return (
    <section className="panel">
      <h2>
        {run.suite} <Mark kind={run.ok ? "ok" : "failed"}>{run.ok ? "Passed" : "Failed"}</Mark>
      </h2>
      <p>
        {stamp(run.time)} · {run.git_sha} · {run.deployment} · {run.model_version}
      </p>
      {!run.ok && <div className="ev-alert">{rule}</div>}
      <PassRule report={report} />
      <Counts title="Phases" counts={phaseCounts(report.phases)} />
      {report.hit_rate_at_k != null && <p>Hit rate at k · {report.hit_rate_at_k}</p>}
      <Misses title="Misses" rows={report.misses || []} />
      <Misses title="Failures" rows={failedPhases.length ? failedPhases : report.failures || []} />
      {report.retrieval_misses?.length > 0 && <p>Retrieval misses · {report.retrieval_misses.join(", ")}</p>}
      <PinRanks rows={report.pin_ranks || []} />
      <Counts title="Tokens" counts={report.tokens || {}} />
      <details>
        <summary>Prompt hashes and diagnostics</summary>
        <Counts title="Prompt hashes" counts={report.prompt_hashes || {}} />
        <pre className="eval-json">{JSON.stringify(report, null, 2)}</pre>
      </details>
    </section>
  );
}

function AskLog({ overview }) {
  const [surface, setSurface] = useState("all");
  const asks = overview.asks.filter((row) => surface === "all" || (row.surface || "ask") === surface);
  return (
    <div className="ev-scroll">
      <label>
        Surface{" "}
        <select value={surface} onChange={(event) => setSurface(event.target.value)}>
          <option value="all">All requests</option>
          <option value="ask">Ask</option>
          <option value="report_chat">Report chat</option>
        </select>
      </label>
      <p className="intro">Showing the latest {overview.asks.length} stored requests before filtering.</p>
      {asks.length ? (
        <table>
          <thead>
            <tr>
              <th>Surface</th>
              <th>Who</th>
              <th>When</th>
              <th>Request</th>
              <th>Reason</th>
              <th>Latency</th>
              <th>Tokens</th>
              <th>Cost</th>
              <th>Route</th>
              <th>Retrieved</th>
              <th>Kept</th>
              <th>Drop</th>
            </tr>
          </thead>
          <tbody>
            {asks.map((row) => (
              <tr key={row.id}>
                <td>{row.surface === "report_chat" ? "Report chat" : "Ask"}</td>
                <td>{row.actor}</td>
                <td>{row.time}</td>
                <td>{row.request_id}</td>
                <td>{[row.http_status, row.reason || "answered", row.source].filter(Boolean).join(" · ")}</td>
                <td>{row.latency_ms} ms</td>
                <td>{row.total_tokens}</td>
                <td>{row.cost_usd}</td>
                <td>{row.rewritten ? "Rewritten" : routeText(row.route)}</td>
                <td>{row.retrieved_count ?? ((row.chunk_ids || []).join(", ") || "none")}</td>
                <td>{row.kept_count ?? ((row.kept || []).join(", ") || "none")}</td>
                <td>{row.draft?.drop || ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p className="intro">No ask traces stored.</p>
      )}
      {asks.some((row) => (row.children || []).length) ? <AskChildren asks={asks} /> : null}
    </div>
  );
}

function Usage({ usage }) {
  const days = usage?.days || [];
  const people = usage?.users || [];
  return (
    <section className="panel">
      <h2>Usage</h2>
      <p className="intro">UTC days include job calls and the latest {usage.asks_retained} Ask traces.</p>
      {days.length ? (
        <>
          <table>
            <thead>
              <tr>
                <th>Day</th>
                <th>Calls</th>
                <th>Embed</th>
                <th>Chat</th>
                <th>Cost</th>
              </tr>
            </thead>
            <tbody>
              {days.map((day) => (
                <tr key={day.day}>
                  <td>{day.day}</td>
                  <td>{day.calls}</td>
                  <td>{day.embed_tokens}</td>
                  <td>{day.chat_tokens}</td>
                  <td>{money(day.cost_usd)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <h3>Tokens by user</h3>
          {people.length ? (
            <table>
              <thead>
                <tr>
                  <th>Day</th>
                  <th>Who</th>
                  <th>Tokens</th>
                  <th>In</th>
                  <th>Out</th>
                  <th>Cost</th>
                  <th>Jobs</th>
                  <th>Asks</th>
                </tr>
              </thead>
              <tbody>
                {people.map((row) => (
                  <tr key={`${row.day}-${row.actor}`}>
                    <td>{row.day}</td>
                    <td>{row.actor}</td>
                    <td>{row.tokens}</td>
                    <td>{row.input_tokens}</td>
                    <td>{row.output_tokens}</td>
                    <td>{money(row.cost_usd)}</td>
                    <td>{row.job_tokens}</td>
                    <td>{row.ask_tokens}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <p className="intro">No token usage stored.</p>
          )}
        </>
      ) : (
        <p className="intro">No token usage stored.</p>
      )}
    </section>
  );
}

function money(value) {
  if (value == null || Number.isNaN(Number(value))) return "";
  return String(Number(Number(value).toFixed(6)));
}

function Counts({ title, counts }) {
  const entries = Object.entries(counts || {});
  if (!entries.length) return null;
  return (
    <>
      <h3>{title}</h3>
      <table>
        <tbody>
          {entries.map(([name, value]) => (
            <tr key={name}>
              <td>{name}</td>
              <td>{String(value)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}

function Misses({ title, rows }) {
  if (!rows.length) return null;
  return (
    <>
      <h3>{title}</h3>
      <table>
        <thead>
          <tr>
            <th>Id</th>
            <th>Phase</th>
            <th>Expected</th>
            <th>Actual</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={index}>
              <td>{row.id || ""}</td>
              <td>{row.phase || ""}</td>
              <td>{text(row.expected)}</td>
              <td>{text(row.actual ?? row.errors)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}

function PinRanks({ rows }) {
  if (!rows.length) return null;
  return (
    <>
      <h3>Pin ranks</h3>
      <table>
        <thead>
          <tr>
            <th>Item</th>
            <th>Rank</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.id}>
              <td>{row.id}</td>
              <td>{row.rank}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}

function AskChildren({ asks }) {
  return (
    <>
      <h3>Ask calls</h3>
      <table>
        <thead>
          <tr>
            <th>Call</th>
            <th>Prompt</th>
            <th>Deployment</th>
            <th>Model</th>
            <th>Latency</th>
            <th>In</th>
            <th>Out</th>
          </tr>
        </thead>
        <tbody>
          {asks.flatMap((row) =>
            (row.children || []).map((child, index) => (
              <tr key={`${row.id}-${index}`}>
                <td>{child.name}</td>
                <td>{child.prompt_id}</td>
                <td>{child.deployment}</td>
                <td>{child.model_version}</td>
                <td>{child.latency_ms} ms</td>
                <td>{child.input_tokens ?? ""}</td>
                <td>{child.output_tokens ?? ""}</td>
              </tr>
            )),
          )}
        </tbody>
      </table>
    </>
  );
}

function Mark({ kind, children }) {
  return <span className={`eval-mark ${kind}`}>{children}</span>;
}

function StatusText({ status }) {
  const kind = status === "completed" || status === "finished" ? "ok" : status === "failed" ? "failed" : "";
  if (!kind) return status;
  return <Mark kind={kind}>{status}</Mark>;
}

function FailNote({ row }) {
  const parts = [];
  if (row.answered_when_absent != null) parts.push(`answered when absent ${row.answered_when_absent}`);
  if (row.abstained_when_present != null) parts.push(`abstained when present ${row.abstained_when_present}`);
  if (row.first_miss) parts.push(row.first_miss);
  if (!parts.length) return null;
  return <span className="eval-fail-note">{parts.join(" · ")}</span>;
}

function PassRule({ report }) {
  if (report.answered_when_absent == null && report.abstained_when_present == null) return null;
  return (
    <p>
      Answered when absent: {report.answered_when_absent ?? 0}. Abstained when present:{" "}
      {report.abstained_when_present ?? 0}.
    </p>
  );
}

function phaseCounts(phases) {
  if (!phases) return {};
  return Object.fromEntries(
    Object.entries(phases).map(([name, phase]) => [name, `${phase.passed}/${phase.items ?? ""}`]),
  );
}

function routeText(route) {
  if (!route) return "";
  const field = route.comparison_field ? ` ${route.comparison_field}` : "";
  return `${route.intent || ""}${field}`;
}

function short(value) {
  if (!value) return "";
  return value.length > 12 ? value.slice(0, 12) : value;
}

function text(value) {
  if (value == null || value === "") return "";
  if (typeof value === "string") return value;
  return JSON.stringify(value);
}

async function pull(path, user, signal) {
  const response = await fetch(path, { headers: await authHeaders(user), signal });
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || "unavailable");
  return body;
}
