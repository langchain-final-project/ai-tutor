CREATE TABLE IF NOT EXISTS didgo_app.ocr_auto_training_runs (
    id TEXT PRIMARY KEY,
    batch_sha256 TEXT NOT NULL UNIQUE,
    batch_base_sha256 TEXT NOT NULL,
    attempt_number INTEGER NOT NULL CHECK (attempt_number BETWEEN 1 AND 3),
    sample_ids JSONB NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('preparing', 'running', 'completed', 'failed')),
    qwen_result JSONB,
    omniedu_result JSONB,
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at TIMESTAMPTZ,
    UNIQUE (batch_base_sha256, attempt_number)
);
