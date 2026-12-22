import { formatCost } from "./fields";

export function AnswerView({ answer }) {
  return (
    <section>
      {answer.answer ? <p>{answer.answer}</p> : null}
      {answer.reason ? <p>{answer.reason}</p> : null}
      {answer.documents_searched?.length ? <p>Documents searched: {answer.documents_searched.join(", ")}</p> : null}
      {answer.citations?.length ? (
        <ul>
          {answer.citations.map((citation, index) => (
            <li key={`${citation.source_id}-${index}`}>
              {citation.quote}
              {citation.source_version && <small title={`SHA-256 ${citation.source_version}`}>
                {" "}{citation.source_publisher} · Retrieved {citation.source_retrieved}
              </small>}
            </li>
          ))}
        </ul>
      ) : null}
      <Trace trace={answer.trace} />
    </section>
  );
}

function Trace({ trace }) {
  if (!trace) return null;
  const children = trace.children || [];
  return (
    <section className="trace">
      <h3>Trace</h3>
      <dl className="fields">
        <div>
          <dt>Chunks</dt>
          <dd>{trace.chunk_ids?.length ? trace.chunk_ids.join(", ") : "none"}</dd>
        </div>
        <div>
          <dt>Tokens</dt>
          <dd>{trace.total_tokens}</dd>
        </div>
        <div>
          <dt>Estimated cost</dt>
          <dd>{formatCost(trace.cost_usd)} USD</dd>
        </div>
        <div>
          <dt>Latency</dt>
          <dd>{trace.latency_ms} ms</dd>
        </div>
      </dl>
      {children.length ? (
        <ul>
          {children.map((child, index) => (
            <li key={`${child.name}-${index}`}>
              {child.name}: {child.deployment} {child.model_version}, {child.input_tokens} in, {child.output_tokens} out,{" "}
              {child.latency_ms} ms
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}
