CREATE TABLE documents (
	id VARCHAR(32) NOT NULL,
	filename VARCHAR(255) NOT NULL,
	stored_path VARCHAR(1024) NOT NULL,
	doc_type VARCHAR(32),
	status VARCHAR(16) NOT NULL,
	text TEXT,
	extracted JSON,
	validation JSON,
	requires_review BOOLEAN NOT NULL,
	dedupe_key VARCHAR(320),
	embedding JSON,
	error TEXT,
	created_at DATETIME NOT NULL,
	updated_at DATETIME NOT NULL,
	PRIMARY KEY (id)
);

CREATE INDEX ix_documents_status ON documents (status);
CREATE INDEX ix_documents_requires_review ON documents (requires_review);
CREATE INDEX ix_documents_dedupe_key ON documents (dedupe_key);
