"""ORM model for a processed document and its results (Task 4 / Task 5 foundation).

Role
    Defines ``Document``, the single table that records everything the system knows about
    one uploaded file: where its bytes are stored, how processing is progressing, the text
    that was extracted, the structured invoice, the validation findings, and the audit
    timestamps. Every API endpoint and the background worker read and write rows of this
    table, so it is the durable state behind the whole backend.

Lifecycle encoded in ``status``
    A document moves through ``pending`` (uploaded, not yet processed) -> ``processing``
    (the worker is running the pipeline) -> ``completed`` or ``failed``. The column is
    indexed because the status list and the reprocessing queue filter on it constantly. A
    failed document keeps its ``error`` text so the cause is visible and it can be
    reprocessed without re-uploading.

Identifier
    The primary key is a random 32-character hex UUID rather than an auto-increment integer
    so ids are not guessable or enumerable in URLs — a small security measure for an API
    that serves documents by id. It is generated application-side so the id is known before
    the row is flushed, which lets the upload handler name the stored file after it.

Columns
    - ``filename``        : the original upload name, shown in listings and search.
    - ``stored_path``     : path to the saved bytes (under ``UPLOAD_DIR``); the worker reads this and
                            reprocessing re-reads it, so uploads are persisted, not streamed.
    - ``doc_type``        : pdf | image | spreadsheet | unknown, set once processed.
    - ``status``          : the lifecycle state above (indexed).
    - ``text``            : the full extracted text, stored for display and keyword search.
    - ``extracted``       : the ``Invoice`` as JSON (nine fields plus line items).
    - ``validation``      : the ``ValidationResult`` as JSON (issues plus the verdict).
    - ``requires_review`` : the manual-review flag, mirrored from validation and indexed so
                            the review queue filters on it without parsing the JSON.
    - ``dedupe_key``      : the normalised supplier|number key, indexed; the worker collects
                            these from other rows to drive duplicate detection efficiently.
    - ``embedding``       : the extracted text as a dense vector (JSON list of floats) for
                            semantic search; null until processed or when there is no text.
    - ``error``           : failure cause when status is ``failed``, else null.
    - ``created_at`` / ``updated_at`` : audit timestamps; ``updated_at`` refreshes on every
                            change via ``onupdate``, giving a lightweight processing history.

JSON columns
    ``extracted`` and ``validation`` use the portable ``JSON`` type so the structured result
    is stored whole without a wide, brittle column-per-field schema, and round-trips to the
    API response unchanged. SQLite stores JSON as text and PostgreSQL as native JSON, so the
    model is portable across both with no change here. ``embedding`` uses ``none_as_null`` so
    an absent vector is SQL NULL, letting semantic search exclude it with a plain ``IS NOT
    NULL`` rather than decoding a JSON ``"null"``.

Serialisation helpers
    ``as_dict`` renders the full record for the results endpoint, converting timestamps to
    ISO strings so the result is JSON-ready; ``summary`` returns the lighter projection the
    list and search endpoints use, omitting the heavy ``text``/``extracted``/``validation``
    payloads. Keeping serialisation on the model means every endpoint emits the same shape
    and a field added here appears everywhere at once. This module defines structure and
    serialisation only: the worker owns state transitions and the routers own queries.

Indexes
    ``status``, ``requires_review`` and ``dedupe_key`` are indexed because they drive the hot read
    paths: status/list filters, the review queue, and the worker's duplicate lookup. The primary
    key is indexed implicitly; search's substring match over ``text`` would not benefit from one.

Nullability
    ``filename`` and ``stored_path`` are required; ``doc_type``, ``text``, ``extracted``,
    ``validation``, ``dedupe_key``, ``embedding`` and ``error`` are nullable because they fill
    progressively, so a ``pending`` row is valid with most columns null. Every column type maps
    cleanly to SQLite and PostgreSQL; timestamps are timezone-aware UTC, serialised to ISO strings.
"""
import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from . import Base


def _uuid():
    return uuid.uuid4().hex


def _now():
    return datetime.now(timezone.utc)


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    filename: Mapped[str] = mapped_column(String(255))
    stored_path: Mapped[str] = mapped_column(String(1024))
    doc_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    text: Mapped[str | None] = mapped_column(Text, nullable=True)
    extracted: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    validation: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    requires_review: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    dedupe_key: Mapped[str | None] = mapped_column(String(320), nullable=True, index=True)
    embedding: Mapped[list | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)

    def summary(self):
        return {"id": self.id, "filename": self.filename, "doc_type": self.doc_type,
                "status": self.status, "requires_review": self.requires_review,
                "error": self.error, "created_at": self.created_at.isoformat() if self.created_at else None}

    def as_dict(self):
        data = self.summary()
        data.update({"stored_path": self.stored_path, "text": self.text, "extracted": self.extracted,
                     "validation": self.validation,
                     "updated_at": self.updated_at.isoformat() if self.updated_at else None})
        return data
