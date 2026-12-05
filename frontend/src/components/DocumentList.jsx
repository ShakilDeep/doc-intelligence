/** Scrollable list of document summaries with status badges and a review flag. */
export default function DocumentList({ docs, selectedId, onSelect }) {
  if (!docs.length) return <p className="muted empty">No documents.</p>;
  return (
    <ul className="list">
      {docs.map((d) => (
        <li
          key={d.id}
          className={d.id === selectedId ? "selected" : ""}
          onClick={() => onSelect(d.id)}
        >
          <span className="name" title={d.filename}>{d.filename}</span>
          <span className="meta">
            <span className={`badge ${d.status}`}>{d.status}</span>
            {d.requires_review && <span className="badge review">review</span>}
            {d.doc_type && <span className="type">{d.doc_type}</span>}
          </span>
        </li>
      ))}
    </ul>
  );
}
