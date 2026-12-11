import { useEffect, useState } from "react";
import { authHeaders } from "./session";

export function EvalPage({ user }) {
  const [overview, setOverview] = useState(null);
  const [problem, setProblem] = useState("");
  const [job, setJob] = useState(null);
  const [run, setRun] = useState(null);

  useEffect(() => {
    let stop = false;
    pull("/eval/overview", user)
      .then((body) => {
        if (!stop) setOverview(body);
      })
      .catch((error) => {
        if (!stop) setProblem(String(error.message || error));
      });
    return () => {
      stop = true;
    };
  }, [user]);

  function openJob(id) {
    setRun(null);
    setProblem("");
    pull(`/eval/jobs/${id}`, user)
      .then(setJob)
      .catch((error) => setProblem(String(error.message || error)));
  }

  function openRun(id) {
    setJob(null);
    setProblem("");
    pull(`/eval/runs/${id}`, user)
      .then(setRun)
      .catch((error) => setProblem(String(error.message || error)));
  }

  return (
    <main className="eval-page">
      <header className="page-head">
        <div>
          <h1>Evaluation</h1>
          <p className="intro">Pipeline jobs, ask traces, and stored golden-set runs.</p>
        </div>
      </header>
      {problem ? <p className="error">{problem}</p> : null}
      {job ? <JobDetail job={job} onBack={() => setJob(null)} /> : null}
      {run ? <RunDetail run={run} onBack={() => setRun(null)} /> : null}
      {!job && !run && !overview && !problem ? <p className="intro">Loading.</p> : null}
      {!job && !run && overview ? (
        <Overview overview={overview} onJob={openJob} onRun={openRun} />
      ) : null}
    </main>
  );
}

function Overview({ overview, onJob, onRun }) {
  return (
    <>
      <Usage usage={overview.usage} />
      <section className="panel">
        <h2>Operations</h2>
        <Counts title="Documents" counts={overview.documents} />
        <Counts title="Jobs" counts={overview.jobs} />
        <Counts title="Tokens by role" counts={overview.tokens} />
        <Counts title="Field outcomes" counts={overview.fields} />
        <h3>Recent failures</h3>
        {overview.failures.length ? (
          <table>
            <thead>
              <tr>
                <th>Document</th>
                <th>Who</th>
                <th>Model</th>
                <th>Error</th>
                <th>Trace</th>
              </tr>
            </thead>
            <tbody>
              {overview.failures.map((row) => (
                <tr key={row.id}>
                  <td>
                    <button type="button" className="back" onClick={() => onJob(row.id)}>
                      {row.name}
                    </button>
                  </td>
                  <td>{row.actor}</td>
                  <td>{modelText(row.models)}</td>
                  <td className="error">{row.reason}</td>
                  <td>{row.trace_id}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="intro">No failed jobs.</p>
        )}
      </section>
      <section className="panel">
        <h2>Eval runs</h2>
        {overview.runs.length ? (
          <table>
            <thead>
              <tr>
                <th>Suite</th>
                <th>Result</th>
                <th>Git</th>
                <th>Deployment</th>
                <th>When</th>
              </tr>
            </thead>
            <tbody>
              {overview.runs.map((row) => (
                <tr key={row.id}>
                  <td>
                    <button type="button" className="back" onClick={() => onRun(row.id)}>
                      {row.suite}
                    </button>
                  </td>
                  <td>
                    <Mark kind={row.ok ? "ok" : "failed"}>{row.ok ? "ok" : "failed"}</Mark>
                    {row.ok ? null : <FailNote row={row} />}
                  </td>
                  <td>{short(row.git_sha)}</td>
                  <td>{row.deployment}</td>
                  <td>{row.time}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="intro">No eval run is stored on this server.</p>
        )}
      </section>
      <section className="panel">
        <h2>Recent jobs</h2>
        <JobTable rows={overview.recent_jobs} onJob={onJob} />
      </section>
      <section className="panel">
        <h2>Ask log</h2>
        {overview.asks.length ? (
          <table>
            <thead>
              <tr>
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
              {overview.asks.map((row) => (
                <tr key={row.id}>
                  <td>{row.actor}</td>
                  <td>{row.time}</td>
                  <td>{row.request_id}</td>
                  <td>{row.reason || "answered"}</td>
                  <td>{row.latency_ms} ms</td>
                  <td>{row.total_tokens}</td>
                  <td>{row.cost_usd}</td>
                  <td>{routeText(row.route)}</td>
                  <td>{(row.chunk_ids || []).join(", ") || "none"}</td>
                  <td>{(row.kept || []).join(", ") || "none"}</td>
                  <td>{row.draft?.drop || ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="intro">No ask traces stored.</p>
        )}
        {overview.asks.some((row) => (row.children || []).length) ? (
          <AskChildren asks={overview.asks} />
        ) : null}
      </section>
    </>
  );
}

function JobDetail({ job, onBack }) {
  return (
    <section className="panel">
      <button type="button" className="back" onClick={onBack}>
        Back
      </button>
      <h2>{job.name}</h2>
      {job.job.status === "failed" && job.job.reason ? <p className="error">{job.job.reason}</p> : null}
      <p className="intro">
        <StatusText status={job.job.status} /> · {job.actor} · {job.job.type} · trace {job.job.trace_id}
        {job.cost_usd == null ? "" : ` · cost ${job.cost_usd}`}
      </p>
      <h3>Stages</h3>
      <table>
        <thead>
          <tr>
            <th>Stage</th>
            <th>Status</th>
            <th>Updated</th>
          </tr>
        </thead>
        <tbody>
          {job.stages.map((stage) => (
            <tr key={stage.name}>
              <td>{stage.name}</td>
              <td>
                <StatusText status={stage.status} />
              </td>
              <td>{stage.updated}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <h3>Role calls</h3>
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
              <td>{call.latency_ms} ms</td>
              <td>{call.tokens}</td>
              <td>{call.input_tokens}</td>
              <td>{call.output_tokens}</td>
              <td>{call.cost_usd ?? ""}</td>
              <td>{call.evidence_ids.join(", ")}</td>
              <td>{call.status}</td>
            </tr>
          ))}
        </tbody>
      </table>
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

function RunDetail({ run, onBack }) {
  const report = run.report || {};
  return (
    <section className="panel">
      <button type="button" className="back" onClick={onBack}>
        Back
      </button>
      <h2>
        {run.suite} · <Mark kind={run.ok ? "ok" : "failed"}>{run.ok ? "ok" : "failed"}</Mark>
      </h2>
      <p className="intro">
        {run.time} · {run.git_sha} · {run.deployment} · {run.model_version}
      </p>
      <PassRule report={report} />
      <Counts title="Phases" counts={phaseCounts(report.phases)} />
      <Counts title="Tokens" counts={report.tokens || {}} />
      <Counts title="Prompt hashes" counts={report.prompt_hashes || {}} />
      {report.hit_rate_at_k != null ? <p>Hit rate at k: {report.hit_rate_at_k}</p> : null}
      <Misses title="Misses" rows={report.misses || []} />
      <Misses title="Failures" rows={report.failures || []} />
      <PinRanks rows={report.pin_ranks || []} />
    </section>
  );
}

function Usage({ usage }) {
  const days = usage?.days || [];
  const people = usage?.users || [];
  return (
    <section className="panel">
      <h2>Usage</h2>
      <p className="intro">
        Bars are tokens that day. The line is the running total, drawn to the height of the chart. Days are UTC.
        Ask days include only the newest {usage?.asks_retained ?? 100} traces. Job calls are kept.
      </p>
      {days.length ? (
        <>
          <UsageChart days={days} />
          <p className="usage-legend">
            <span>
              <i className="usage-swatch input" />
              Input
            </span>
            <span>
              <i className="usage-swatch output" />
              Output
            </span>
            <span>
              <i className="usage-swatch total" />
              Running total
            </span>
          </p>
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

function UsageChart({ days }) {
  const width = 640;
  const height = 200;
  const padTop = 12;
  const padBottom = 32;
  const plotH = height - padTop - padBottom;
  const plotW = width - 8;
  const slot = plotW / days.length;
  const barW = Math.min(28, slot * 0.55);
  const maxDay = Math.max(...days.map((day) => day.tokens), 1);
  let running = 0;
  const points = days.map((day) => {
    running += day.tokens;
    return running;
  });
  const maxTotal = Math.max(points[points.length - 1], 1);
  const base = padTop + plotH;
  const coords = days.map((day, index) => {
    const x = 4 + slot * index + slot / 2;
    const y = base - (points[index] / maxTotal) * plotH;
    return { x, y, day };
  });
  return (
    <svg className="usage-chart" viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Tokens per day">
      <title>Tokens per day. The line is the running total.</title>
      {coords.map(({ x, day }) => {
        const inH = (day.input_tokens / maxDay) * plotH;
        const outH = (day.output_tokens / maxDay) * plotH;
        return (
          <g key={day.day}>
            <rect className="usage-output" x={x - barW / 2} y={base - inH - outH} width={barW} height={outH} />
            <rect className="usage-input" x={x - barW / 2} y={base - inH} width={barW} height={inH} />
            <title>{`${day.day}: ${day.tokens} tokens`}</title>
          </g>
        );
      })}
      {coords.length > 1 ? (
        <polyline className="usage-total" points={coords.map(({ x, y }) => `${x},${y}`).join(" ")} />
      ) : (
        <circle className="usage-total" cx={coords[0].x} cy={coords[0].y} r="3" />
      )}
      {coords.map(({ x, day }, index) =>
        showDay(index, days.length) ? (
          <text key={day.day} x={x} y={height - 10} textAnchor="middle">
            {day.day.slice(5)}
          </text>
        ) : null,
      )}
    </svg>
  );
}

function showDay(index, count) {
  if (count <= 10) return true;
  const step = Math.ceil(count / 8);
  return index === 0 || index === count - 1 || index % step === 0;
}

function modelText(models) {
  if (!models || !models.length) return "not recorded";
  return models
    .map((row) => (row.model_version ? `${row.deployment} / ${row.model_version}` : row.deployment))
    .join(", ");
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
              <td>{text(row.expected ?? row.errors)}</td>
              <td>{text(row.actual)}</td>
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

function JobTable({ rows, onJob }) {
  if (!rows.length) return <p className="intro">No jobs.</p>;
  return (
    <table>
      <thead>
        <tr>
          <th>Document</th>
          <th>Who</th>
          <th>Model</th>
          <th>Type</th>
          <th>Status</th>
          <th>Updated</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => (
          <tr key={row.id}>
            <td>
              <button type="button" className="back" onClick={() => onJob(row.id)}>
                {row.name}
              </button>
            </td>
            <td>{row.actor}</td>
            <td>{modelText(row.models)}</td>
            <td>{row.type}</td>
            <td>
              <StatusText status={row.status} />
            </td>
            <td>{row.updated}</td>
          </tr>
        ))}
      </tbody>
    </table>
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

async function pull(path, user) {
  const response = await fetch(path, { headers: authHeaders(user) });
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || "unavailable");
  return body;
}
