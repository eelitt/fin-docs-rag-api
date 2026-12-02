import { stateLabel } from "./fields";

export function FieldList({ fields }) {
  if (!fields.length) return null;
  return (
    <dl className="fields">
      {fields.map((field) => (
        <div key={field.label}>
          <dt>{field.label}</dt>
          <dd>{field.value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function FieldStates({ fields }) {
  if (!fields.length) return null;
  return (
    <dl className="fields">
      {fields.map((field) => (
        <div key={field.label}>
          <dt>{field.label}</dt>
          <dd>
            <span className={`state state-${field.state}`}>{stateLabel(field.state)}</span>
            {field.value ? <span>{field.value}</span> : null}
          </dd>
        </div>
      ))}
    </dl>
  );
}
