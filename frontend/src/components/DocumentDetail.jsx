/** Detail panel: inspect extracted fields, edit/correct them, review validation issues, reprocess. */
import { useEffect, useState } from "react";
import * as api from "../api.js";

const FIELDS = [
  "invoice_number", "invoice_date", "supplier_name", "customer_name",
  "subtotal", "tax", "total", "currency",
];

export default function DocumentDetail({ id, onClose, onChange }) {
  const [doc, setDoc] = useState(null);
  const [edits, setEdits] = useState({});
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");

  const load = async () => {
    const d = await api.get(id);
    setDoc(d);
    setEdits(Object.fromEntries(FIELDS.map((f) => [f, d.extracted?.[f] ?? ""])));
  };

  useEffect(() => { load().catch((e) => setMsg(e.message)); }, [id]);

  if (!doc) return <section className="detail"><p className="muted">Loading…</p></section>;

  const run = async (fn, ok) => {
    setBusy(true); setMsg("");
    try { await fn(); setMsg(ok); onChange(); } catch (e) { setMsg(e.message); } finally { setBusy(false); }
  };
  const save = () => run(() => api.correct(id, edits).then((d) => { setDoc(d); }), "Saved");
  const retry = () => run(() => api.reprocess(id), "Reprocessing queued");

  const issues = doc.validation?.issues || [];
  const items = doc.extracted?.line_items || [];

  return (
    <section className="detail">
      <div className="detail-head">
        <h2 title={doc.filename}>{doc.filename}</h2>
        <button className="link" onClick={onClose}>close</button>
      </div>
      <p>
        <span className={`badge ${doc.status}`}>{doc.status}</span>
        {doc.requires_review && <span className="badge review">needs review</span>}
      </p>
      {doc.error && <p className="error">{doc.error}</p>}

      {issues.length > 0 && (
        <ul className="issues">
          {issues.map((i, n) => (
            <li key={n} className={i.severity}>
              <strong>{i.severity}</strong> · {i.field}: {i.message}
            </li>
          ))}
        </ul>
      )}

      <div className="fields">
        {FIELDS.map((f) => (
          <label key={f}>
            {f.replace(/_/g, " ")}
            <input value={edits[f] ?? ""} onChange={(e) => setEdits((p) => ({ ...p, [f]: e.target.value }))} />
          </label>
        ))}
      </div>
      <div className="actions">
        <button onClick={save} disabled={busy}>Save corrections</button>
        <button onClick={retry} disabled={busy}>Reprocess</button>
        {msg && <span className="muted">{msg}</span>}
      </div>

      {items.length > 0 && (
        <table className="items">
          <thead><tr><th>Description</th><th>Qty</th><th>Unit</th><th>Amount</th></tr></thead>
          <tbody>
            {items.map((it, n) => (
              <tr key={n}>
                <td>{it.description}</td><td>{it.quantity}</td><td>{it.unit_price}</td><td>{it.amount}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {doc.text && <details><summary>Extracted text</summary><pre>{doc.text}</pre></details>}
    </section>
  );
}
