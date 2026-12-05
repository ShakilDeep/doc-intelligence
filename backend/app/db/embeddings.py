"""Embedding transport for semantic document search (Task 5).

Role
    Turns a piece of text into a dense vector so documents can be ranked by meaning rather
    than by the words they happen to contain. This module owns only the mechanism — load the
    model once, encode the text, return a plain list of floats — while the query that ranks
    stored vectors by cosine similarity lives in ``search.semantic_search`` and the stored
    vector itself lives on the ``Document`` model. That separation mirrors how the extraction
    layer keeps its transport (``extractor``) apart from its schema, and it keeps this file a
    thin, swappable adapter behind one function, ``embed``.

Why a local model (fastembed) rather than an API
    The AI stack otherwise talks to Groq, but the configured Groq account exposes no
    embeddings model, so vectors are produced locally with fastembed. fastembed runs the
    model through ONNX Runtime — already a dependency here — so it needs no deep-learning
    framework (no PyTorch), no API key, and no network once the model is cached, which keeps
    the deployment to a single local component with no extra secret and no per-call cost.
    The default model is ``BAAI/bge-small-en-v1.5`` (384-dimensional, small and fast,
    well-suited to short invoice and receipt text) and is overridable through
    ``EMBEDDING_MODEL`` so the deployment can track a different checkpoint without a code
    change. Swapping to a hosted embeddings API later is a change to this one function.

Empty-input short circuit
    If the incoming text is empty or whitespace — a blank page, an image that OCR'd to
    nothing, an empty sheet — ``embed`` returns ``None`` without loading or invoking the
    model, exactly as the extractor returns an empty ``Invoice`` for empty text. A document
    with no content therefore carries no vector and is simply absent from semantic results
    rather than costing work; ``None`` is the "not embeddable" signal, and the search query
    filters those rows out with a plain ``IS NOT NULL``.

Input length bound
    Embedding models cap their input, and this system ingests PDFs up to roughly a thousand
    pages, so the text is truncated to ``_MAX_CHARS`` characters before encoding. For an
    invoice or receipt the salient fields (supplier, numbers, line items) sit at the top of
    the extracted text, so the leading window captures what a semantic query would match;
    the full text remains available to keyword search, which reads the untruncated column.
    The limit is a conservative character budget rather than a token count, which keeps the
    guard simple while staying safely under the model's token ceiling.

Lazy, cached model
    The model is heavy to construct (it loads ONNX weights and a tokenizer) and must not be
    rebuilt per call, so ``_model`` builds it on first use and caches it in a module-level
    dict, and the import of ``fastembed`` lives inside that function. This keeps the ``db``
    package importable — and the offline unit tests fast — on a machine where the model has
    not been fetched: the suite monkeypatches ``embed`` and never constructs the model, and
    the first real embedding triggers a one-time model download. The cached instance is
    reused across documents and is safe to share because encoding holds no mutable state.

Return contract and boundaries
    ``embed`` returns a ``list[float]`` (the input's vector) or ``None`` for empty input. It
    performs no persistence, no ranking, and no error suppression: a model-load or encode
    error propagates to the caller, which for the background worker is caught and turned into
    a null vector so a search-index failure never marks a successfully extracted document as
    failed. Cosine ranking over the stored vectors is deliberately out of scope here and
    belongs to ``search.semantic_search``, which consumes these vectors.
"""
import os

_MODEL = os.getenv("EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5")
_MAX_CHARS = 8000
_cache = {}


def _model():
    from fastembed import TextEmbedding

    if "model" not in _cache:
        _cache["model"] = TextEmbedding(model_name=_MODEL)
    return _cache["model"]


def embed(text):
    if not text or not text.strip():
        return None
    vector = next(_model().embed([text.strip()[:_MAX_CHARS]]))
    return [float(value) for value in vector]
