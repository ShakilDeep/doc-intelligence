# AI Assistance

This document satisfies deliverable 9: the AI prompts the system sends at runtime, and a
disclosure of how AI assisted in building the project.

---

## 1. Runtime prompts

The system makes two kinds of LLM calls. Both run at `temperature=0` for determinism. The
prompts live in source (`backend/app/extraction/prompts.py` and
`backend/app/processing/ocr.py`) so they are reviewable and diffable.

### 1a. Invoice extraction (text model)

Model: `GROQ_EXTRACTION_MODEL` (default `openai/gpt-oss-120b`), called with
`response_format={"type": "json_object"}`.

**System prompt** (`prompts.SYSTEM`):

```
You are an invoice data extraction engine. Read the document text and return a single
JSON object with exactly these keys: invoice_number, invoice_date, supplier_name,
customer_name, subtotal, tax, total, currency, line_items.
line_items is an array of objects, each with: description, quantity, unit_price, amount.
Rules:
- Output ONLY the JSON object, no prose, no markdown fences.
- If a value is missing, illegible, or uncertain, use null. Never guess or invent a value,
  and never copy a value from an unrelated field.
- Use ISO 8601 (YYYY-MM-DD) for invoice_date when it can be determined without guessing;
  otherwise return it as printed or null.
- Use an ISO 4217 code (e.g. USD, EUR, GBP) for currency when identifiable, else null.
- Amounts must be plain numbers without currency symbols or thousands separators.
- Include every line item you find; if there are none, use an empty array.
```

**User prompt** (`prompts.build_user(text)`):

```
Extract the invoice fields from the document text below.

{document_text}
```

**Why this design**
- The anti-fabrication rule ("use null, never guess") is the core Task 2 requirement and is
  stated first; it is reinforced structurally by the Pydantic schema (every field optional).
- JSON-object mode + Pydantic validation (rather than strict `json_schema`) keeps the
  extractor portable across Groq models whose strict-schema support varies.
- Only the system prompt carries the field inventory and rules; the user message carries
  just the document body, keeping per-request tokens low on large multi-page documents.

### 1b. OCR transcription (vision model)

Model: `GROQ_VISION_MODEL` (default `qwen/qwen3.8-27b`), image sent as a base64 data URL
after grayscale + autocontrast + resize preprocessing. A local Tesseract fallback
(`OCR_ENGINE=auto`/`local`) transcribes without an LLM when the vision API is rate-limited,
keyless, or quota-exhausted — the local path uses no prompt.

**Prompt** (`ocr._PROMPT`):

```
Transcribe all text in this image exactly as written, preserving line breaks and table
layout. Output only the transcription. If nothing is legible, output nothing.
```

OCR output is fed into the extraction prompt above, so the two stages compose: image →
text → structured invoice. The "output nothing if illegible" instruction prevents the
vision model from fabricating text, upholding the same no-invention rule downstream.

---

## 2. Model configuration notes

- **Embeddings are local, not Groq.** The configured Groq account exposes no embeddings
  model, so semantic search uses `fastembed` (`BAAI/bge-small-en-v1.5`, ONNX) locally and
  ranks by NumPy cosine similarity. No prompt is involved.
- Model ids are overridable via `.env` (`GROQ_EXTRACTION_MODEL`, `GROQ_VISION_MODEL`,
  `EMBEDDING_MODEL`) so the system adapts to whatever a given account exposes.

---

