/** Dashboard shell: wires search filters, upload, the document list, and the detail panel. */
import { useCallback, useEffect, useState } from "react";
import * as api from "./api.js";
import UploadZone from "./components/UploadZone.jsx";
import DocumentList from "./components/DocumentList.jsx";
import DocumentDetail from "./components/DocumentDetail.jsx";

export default function App() {
  const [params, setParams] = useState({ q: "", mode: "keyword", status: "", requires_review: "" });
  const [docs, setDocs] = useState([]);
  const [selected, setSelected] = useState(null);
  const [error, setError] = useState("");

  const refresh = useCallback(async () => {
    try {
      const { documents } = await api.search(params);
      setDocs(documents);
      setError("");
    } catch (e) {
      setError(e.message);
    }
  }, [params]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  useEffect(() => {
    if (!docs.some((d) => d.status === "pending" || d.status === "processing")) return;
    const timer = setInterval(refresh, 2500);
    return () => clearInterval(timer);
  }, [docs, refresh]);

  const set = (patch) => setParams((p) => ({ ...p, ...patch }));

  return (
    <div className="app">
      <header>
        <h1>Document Intelligence</h1>
        <UploadZone onUploaded={refresh} />
      </header>
      <div className="filters">
        <input
          placeholder="Search invoices, suppliers, line items…"
          value={params.q}
          onChange={(e) => set({ q: e.target.value })}
          onKeyDown={(e) => e.key === "Enter" && refresh()}
        />
        <select value={params.mode} onChange={(e) => set({ mode: e.target.value })}>
          <option value="keyword">Keyword</option>
          <option value="semantic">Semantic</option>
        </select>
        <select value={params.status} onChange={(e) => set({ status: e.target.value })}>
          <option value="">Any status</option>
          {["pending", "processing", "completed", "failed"].map((s) => (
            <option key={s} value={s}>{s}</option>
          ))}
        </select>
        <label className="review-filter">
          <input
            type="checkbox"
            checked={params.requires_review === "true"}
            onChange={(e) => set({ requires_review: e.target.checked ? "true" : "" })}
          />
          Needs review
        </label>
        <button onClick={refresh}>Search</button>
      </div>
      {error && <p className="error">{error}</p>}
      <div className="panes">
        <DocumentList docs={docs} selectedId={selected} onSelect={setSelected} />
        {selected && (
          <DocumentDetail id={selected} onClose={() => setSelected(null)} onChange={refresh} />
        )}
      </div>
    </div>
  );
}
