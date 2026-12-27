CREATE TABLE IF NOT EXISTS problem_bank_candidates (
    submission_id BIGINT NOT NULL PRIMARY KEY
        REFERENCES problem_submissions(id),
    classification_status TEXT NOT NULL DEFAULT 'unclassified'
        CHECK (classification_status IN ('unclassified', 'classified')),
    created_at TEXT NOT NULL
);
