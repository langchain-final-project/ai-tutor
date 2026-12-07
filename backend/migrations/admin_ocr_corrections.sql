CREATE TABLE admin_ocr_corrections (
    submission_id BIGINT NOT NULL REFERENCES problem_submissions(id),
    revision INTEGER NOT NULL CHECK (revision > 0),
    source_input_version_id BIGINT REFERENCES problem_input_versions(id),
    content_text TEXT NOT NULL CHECK (length(trim(content_text)) > 0),
    reviewer_id TEXT NOT NULL CHECK (length(trim(reviewer_id)) > 0),
    corrected_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    PRIMARY KEY (submission_id, revision)
);
