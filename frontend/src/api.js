/** Thin REST client for the document-intelligence backend's seven endpoints. */
const BASE = "/documents";

const clean = (params) =>
  Object.fromEntries(Object.entries(params).filter(([, v]) => v !== "" && v != null));

async function request(url, opts) {
  const res = await fetch(url, opts);
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail || `${res.status} ${res.statusText}`);
  }
  return res.json();
}

export function upload(files) {
  const form = new FormData();
  [...files].forEach((f) => form.append("files", f));
  return request(BASE, { method: "POST", body: form });
}

export const search = (params = {}) =>
  request(`${BASE}/search?${new URLSearchParams(clean(params))}`);

export const get = (id) => request(`${BASE}/${id}`);

export const correct = (id, fields) =>
  request(`${BASE}/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(fields),
  });

export const reprocess = (id) => request(`${BASE}/${id}/reprocess`, { method: "POST" });
