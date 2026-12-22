import { useState } from "react";
import { FIELD_LABELS, SCENARIO_COLUMNS } from "./labels";
import { reportValue, scenarioTables, statedValue } from "./fields";
import "./Report.css";

const KEY_FIELDS = ["sri", "ongoing_charge", "holding_period"];
const COSTS = ["entry_cost", "exit_cost", "ongoing_charge", "transaction_cost", "performance_fee"];
const OVERVIEW = ["description", "intended_investor", "benchmark"];

export function KeyFigures({ fields, onSelect, selected }) {
  return (
    <div className="key-figures">
      {KEY_FIELDS.map(key => {
        const cell = fields[key];
        const risk = key === "sri" && cell?.state === "stated" && Number.isInteger(cell.number)
          && cell.number >= 1 && cell.number <= 7 ? cell.number : null;
        const content = <>
          <span>{FIELD_LABELS[key]}</span>
          <strong className={statedValue(cell) ? "" : "missing"}>{reportValue(cell)}</strong>
          {risk && <span className="risk-scale" role="img" aria-label={`Risk ${risk} of 7`}>
            {Array.from({ length: 7 }, (_, index) => <i key={index} className={index < risk ? "filled" : ""} />)}
          </span>}
          {onSelect && <span className="field-hint">{selected === key ? "Hide details" : cell?.citation ? "View source" : "Details"}</span>}
        </>;
        return onSelect ? (
          <button key={key} className="figure" aria-expanded={selected === key} onClick={() => onSelect(key)}>{content}</button>
        ) : <div key={key} className="figure">{content}</div>;
      })}
    </div>
  );
}

export function Citation({ citation }) {
  if (!citation) return null;
  const location = [citation.page != null && `Page ${citation.page}`, citation.section].filter(Boolean).join(" · ");
  return <blockquote>
    <strong>{location || citation.title || "Document"}</strong>
    {citation.quote && <p>“{citation.quote}”</p>}
  </blockquote>;
}

function Evidence({ label, cell, onAsk }) {
  const [feedback, setFeedback] = useState("");
  const value = statedValue(cell);
  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      setFeedback("Copied");
    } catch {
      setFeedback("Could not copy. Select the value to copy it manually.");
    }
  }
  return <div className="field-evidence">
    {value ? (
      cell.citation ? <Citation citation={cell.citation} /> :
        <p>No source reference was saved for this value.</p>
    ) : <p>{cell?.state === "not_stated" ? "The report marks this information as absent from the document."
      : cell?.state === "not_extracted" ? "This information could not be extracted reliably."
      : "This value is unavailable in the saved data."}</p>}
    <div className="field-actions">
      {onAsk && <button onClick={() => onAsk(`What is the ${label.toLowerCase()}?`, cell)}>Ask about this</button>}
      {value && <button onClick={copy}>Copy value</button>}
      <span role="status">{feedback}</span>
    </div>
  </div>;
}

function FieldRows({ rows, onAsk }) {
  return <div className="field-rows">
    {rows.map(([label, cell]) => (
      <details key={label}>
        <summary>
          <span>{label}</span>
          <strong className={statedValue(cell) ? "" : "missing"}>{reportValue(cell)}</strong>
          <span className="field-hint">{statedValue(cell) && cell.citation ? "Source" : "Details"}</span>
        </summary>
        <Evidence label={label} cell={cell} onAsk={onAsk} />
      </details>
    ))}
  </div>;
}

function ScenarioTable({ horizons, metric, onAsk }) {
  const [selected, setSelected] = useState(null);
  const selectedCell = selected && horizons.find(item => item.title === selected.title)?.data[selected.key]?.[metric];
  const metricLabel = metric === "amount" ? "amount" : "annual return";
  return <section className="scenario-table">
    <FieldRows onAsk={onAsk} rows={horizons.map(({title, data}) => [title + " example amount", data.example_amount])} />
    <p className="scenario-tip">Select a figure for details.</p>
    <table>
      <caption>{metric === "amount" ? "Amount returned" : "Average annual return"}</caption>
      <thead><tr><th scope="col">Scenario</th>{horizons.map(({ title }) => <th scope="col" key={title}>{title}</th>)}</tr></thead>
      <tbody>{SCENARIO_COLUMNS.map(([key, scenario]) => (
        <tr key={key}>
          <th scope="row">{scenario}</th>
          {horizons.map(({ title, data }) => {
            const cell = data[key]?.[metric];
            const label = `${title} ${scenario.toLowerCase()} ${metricLabel}`;
            return <td key={title}><button aria-expanded={selected?.label === label}
              aria-label={label + ", " + reportValue(cell)}
              onClick={() => setSelected(selected?.label === label ? null : { label, key, title })}>{reportValue(cell)}</button></td>;
          })}
        </tr>
      ))}</tbody>
    </table>
    {selected && <div className="scenario-source">
      <strong>{selected.label}</strong>
      <Evidence key={selected.label} label={selected.label} cell={selectedCell} onAsk={onAsk} />
    </div>}
  </section>;
}

export function ReportFields({ fields, summary, onAsk }) {
  const [tab, setTab] = useState("Overview");
  const [metric, setMetric] = useState("amount");
  const [figure, setFigure] = useState("");
  const tables = scenarioTables(fields.performance_scenarios);
  const keys = Object.keys(fields).filter(key => fields[key]?.state);
  const details = keys.filter(key => ![...COSTS, ...OVERVIEW, ...KEY_FIELDS, "minimum_return"].includes(key));
  const rows = names => names.filter(key => fields[key]).map(key => [FIELD_LABELS[key] || key, fields[key]]);
  const tabs = ["Overview", "Costs", "Performance", "Details"];
  return <>
    <nav className="report-tabs" aria-label="Report sections">
      {tabs.map(name => <button key={name} aria-pressed={tab === name} onClick={() => setTab(name)}>{name}</button>)}
    </nav>
    {tab === "Overview" && <>
      <KeyFigures fields={fields} selected={figure} onSelect={key => setFigure(key === figure ? "" : key)} />
      {figure && <section className="figure-source"><strong>{FIELD_LABELS[figure]}</strong>
        <Evidence key={figure} label={FIELD_LABELS[figure]} cell={fields[figure]} onAsk={onAsk} />
      </section>}
      {summary.length > 0 && <section className="report-summary"><h2>Summary</h2>
        {summary.map((line, index) => <p key={index}>{line}</p>)}
      </section>}
      {rows(OVERVIEW).length > 0 && <>
        <h2>Investment information</h2>
        <FieldRows rows={rows(OVERVIEW)} onAsk={onAsk} />
      </>}
    </>}
    {tab === "Costs" && <>
      <h2>Reported costs</h2>
      <FieldRows rows={COSTS.map(key => [FIELD_LABELS[key], fields[key]])} onAsk={onAsk} />
      {tables.flat().map(({title, data}) => <section key={title}>
        <h2>Costs over {title}</h2>
        <FieldRows rows={[[title + " example amount", data.example_amount], [title + " total cost", data.total_cost],
          [title + " cost impact", data.cost_impact]]} onAsk={onAsk} />
      </section>)}
    </>}
    {tab === "Performance" && <>
      <h2>Performance scenarios</h2>
      {tables.length ? <>
        <div className="metric-switch">
          <button aria-pressed={metric === "amount"} onClick={() => setMetric("amount")}>Amount returned</button>
          <button aria-pressed={metric === "annual_return"} onClick={() => setMetric("annual_return")}>Average annual return</button>
        </div>
        {tables.length > 1 && <p>Periods are shown separately because a shared amount and currency could not be confirmed.</p>}
        {tables.map(group => <ScenarioTable key={group[0].title + metric} horizons={group} metric={metric} onAsk={onAsk} />)}
      </> : <p>No performance scenarios are available.</p>}
      <FieldRows rows={rows(["minimum_return"])} onAsk={onAsk} />
    </>}
    {tab === "Details" && <>
      <h2>Product details</h2>
      {details.length ? <FieldRows rows={rows(details)} onAsk={onAsk} /> : <p>No product details are available.</p>}
    </>}
  </>;
}
