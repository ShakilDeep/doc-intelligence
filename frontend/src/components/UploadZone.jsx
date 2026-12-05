/** Multi-file upload control: posts the selected files and reports created/rejected names. */
import { useRef, useState } from "react";
import * as api from "../api.js";

export default function UploadZone({ onUploaded }) {
  const input = useRef(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");

  async function send(files) {
    if (!files.length) return;
    setBusy(true);
    try {
      const { documents, rejected } = await api.upload(files);
      const parts = [`${documents.length} uploaded`];
      if (rejected.length) parts.push(`rejected: ${rejected.join(", ")}`);
      setNote(parts.join(" · "));
      onUploaded();
    } catch (e) {
      setNote(e.message);
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  }

  return (
    <div className="upload">
      <input
        ref={input}
        type="file"
        multiple
        accept=".pdf,.jpg,.jpeg,.png,.tif,.tiff,.xlsx,.xls,.csv"
        disabled={busy}
        onChange={(e) => send(e.target.files)}
      />
      {busy && <span className="muted">Uploading…</span>}
      {note && <span className="muted">{note}</span>}
    </div>
  );
}
