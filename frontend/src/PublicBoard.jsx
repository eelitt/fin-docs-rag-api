import { AnswerView } from "./AnswerView";
import { FieldList } from "./FieldList";
import { fundName, productSentence, publicFields } from "./fields";
import { EXAMPLES } from "./labels";

export function PublicBoard({
  funds,
  total,
  query,
  onQuery,
  sheetError,
  selected,
  onSelect,
  onClose,
  isinA,
  isinB,
  allFunds,
  onIsinA,
  onIsinB,
  comparison,
  compareError,
  question,
  onQuestion,
  onAsk,
  asking,
  answer,
  askError,
  questionPanel,
  evidence,
}) {
  return (
    <main className="public-page">
      <header className="page-head">
        <div>
          <h1>Public Documents</h1>
          <p className="intro">
            Explore our library of financial and investment documents. These are available to all users and can be
            used for analysis, comparison and learning.
          </p>
          <p className="disclaimer">
            This is a research aid over public documents. It is not investment advice, and it is not a product of any
            bank or fund company. Do not type personal holdings, amounts, or other personal data.
          </p>
        </div>
      </header>
      <div className="toolbar">
        <input
          type="search"
          value={query}
          placeholder="Search public documents"
          aria-label="Search public documents"
          onChange={(event) => onQuery(event.target.value)}
        />
        <p className="sort">Sort by name</p>
      </div>
      {sheetError ? <p className="error">{sheetError}</p> : null}
      <p className="count">Showing {funds.length} of {total} documents</p>
      <div className="public-layout">
        <div className="card-grid">
          {funds.map((fund) => (
            <PublicCard key={fund.isin} fund={fund} onOpen={() => onSelect(fund.isin)} />
          ))}
        </div>
        {selected ? <PublicDrawer fund={selected} onClose={onClose}>{evidence}</PublicDrawer> : null}
      </div>
      <section className="panel" id="compare">
        <h2>Comparison</h2>
        <div className="pair">
          <FundSelect label="First fund" value={isinA} funds={allFunds} onChange={onIsinA} />
          <FundSelect label="Second fund" value={isinB} funds={allFunds} onChange={onIsinB} />
        </div>
        {compareError ? <p className="error">{compareError}</p> : null}
        {comparison ? <p>{comparison.sentence}</p> : null}
        {isinA && isinB && isinA !== isinB ? (
          <div className="pair">
            <article className="plain-card">
              <h3>{isinA}</h3>
              {comparison?.firstCost && <strong>{comparison.firstCost}</strong>}
              <p>{productSentence(allFunds.find((fund) => fund.isin === isinA))}</p>
            </article>
            <article className="plain-card">
              <h3>{isinB}</h3>
              {comparison?.secondCost && <strong>{comparison.secondCost}</strong>}
              <p>{productSentence(allFunds.find((fund) => fund.isin === isinB))}</p>
            </article>
          </div>
        ) : null}
      </section>
      {questionPanel || <section className="panel">
        <h2>Question</h2>
        <div className="examples">
          {EXAMPLES.map((example) => (
            <button key={example.label} type="button" className="secondary" onClick={() => onQuestion(example.question)}>
              {example.label}
            </button>
          ))}
        </div>
        <form onSubmit={onAsk}>
          <label htmlFor="question">Question</label>
          <textarea id="question" value={question} maxLength={1000} onChange={(event) => onQuestion(event.target.value)} />
          <button type="submit" disabled={asking || !question.trim()}>
            {asking ? "Asking" : "Ask"}
          </button>
        </form>
        {askError ? <p className="error">{askError}</p> : null}
        {answer ? <AnswerView answer={answer} /> : null}
      </section>}
    </main>
  );
}

function PublicCard({ fund, onOpen }) {
  const fields = publicFields(fund);
  const title = fields.find((field) => field.label === "Product")?.value || fund.isin;
  return (
    <article className="doc-card">
      <button type="button" className="card-hit" onClick={onOpen}>
        <span className="pdf-mark" aria-hidden="true">PDF</span>
        <span>
          <h3>{title}</h3>
          <FieldList fields={fields.filter((field) => field.label !== "Product")} />
        </span>
      </button>
    </article>
  );
}

function PublicDrawer({ fund, onClose, children }) {
  const fields = publicFields(fund);
  const title = fields.find((field) => field.label === "Product")?.value || fund.isin;
  return (
    <aside className="drawer">
      <div className="drawer-head">
        <h2>{title}</h2>
        <button type="button" className="secondary" onClick={onClose}>
          Close
        </button>
      </div>
      <FieldList fields={fields} />
      {children}
    </aside>
  );
}

function FundSelect({ label, value, funds, onChange }) {
  const id = label.replace(/\s+/g, "-").toLowerCase();
  return (
    <p>
      <label htmlFor={id}>{label}</label>
      <select id={id} value={value} onChange={(event) => onChange(event.target.value)}>
        <option value="">Select a fund</option>
        {funds.map((fund) => (
          <option key={fund.isin} value={fund.isin}>
            {fundName(fund)}
          </option>
        ))}
      </select>
    </p>
  );
}
