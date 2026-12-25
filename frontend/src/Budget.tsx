import { useState, type FormEvent } from "react";

/** Set, change or remove the usual budget per order, next to the cart it applies to. */
export function Budget(props: {
  budget: number | null;
  disabled: boolean;
  onSave: (budget: number | null) => Promise<void>;
}) {
  const { budget, disabled } = props;
  const [draft, setDraft] = useState<string | null>(null); // null while not editing
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  async function save(e: FormEvent) {
    e.preventDefault();
    setSaving(true);
    setError("");
    try {
      await props.onSave(draft ? Number(draft) : null);
      setDraft(null);
    } catch (err) {
      setError((err as Error).message);
    }
    setSaving(false);
  }

  if (draft === null)
    return (
      <p className="budget">
        <span className="quiet">{budget ? `Budget per order: ₹${budget}` : "No budget set"}</span>
        <button className="link" disabled={disabled} onClick={() => setDraft(budget ? String(budget) : "")}>
          {budget ? "Change budget" : "Add a budget"}
        </button>
      </p>
    );
  return (
    <form className="budget-form" onSubmit={save}>
      <label>
        Budget per order (₹)
        <input
          type="number"
          min={1}
          max={100000}
          step={1}
          autoFocus
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
        />
        <small>Includes delivery. You get a warning above it. Leave empty for no budget.</small>
      </label>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="row">
        <button className="primary" disabled={disabled || saving}>Save</button>
        <button type="button" disabled={saving} onClick={() => { setDraft(null); setError(""); }}>
          Cancel
        </button>
      </div>
    </form>
  );
}
