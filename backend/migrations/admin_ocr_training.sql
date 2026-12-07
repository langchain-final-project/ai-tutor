CREATE TABLE IF NOT EXISTS didgo_app.ocr_training_samples (
    id BIGSERIAL PRIMARY KEY,

    submission_id BIGINT NOT NULL
        REFERENCES didgo_app.problem_submissions(id),

    source_input_version_id BIGINT NOT NULL
        REFERENCES didgo_app.problem_input_versions(id),

    source_ocr_result_id BIGINT NOT NULL
        REFERENCES didgo_app.problem_ocr_results(id),

    uploaded_problem_id BIGINT NOT NULL
        REFERENCES didgo_app.uploaded_problems(id),

    reviewer_id VARCHAR(36) NOT NULL
        REFERENCES didgo_app.users(id),

    target_scope TEXT NOT NULL
        DEFAULT 'qwen_body_equations_choices'
        CHECK (target_scope = 'qwen_body_equations_choices'),

    problem_group_key TEXT NOT NULL
        CHECK (length(trim(problem_group_key)) BETWEEN 1 AND 160),

    final_text TEXT NOT NULL
        CHECK (length(trim(final_text)) > 0),

    final_text_sha256 TEXT NOT NULL
        CHECK (length(final_text_sha256) = 64),

    image_context_sha256 TEXT NOT NULL
        CHECK (length(image_context_sha256) = 64),

    selected_region JSONB,

    rotation_ccw SMALLINT NOT NULL DEFAULT 0
        CHECK (rotation_ccw IN (0, 90, 180, 270)),

    status TEXT NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'trained', 'withdrawn')),

    reviewed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    used_in_training_at TIMESTAMPTZ,

    UNIQUE (
        source_input_version_id,
        target_scope,
        final_text_sha256,
        image_context_sha256
    )
);

CREATE INDEX IF NOT EXISTS ix_ocr_training_samples_queue
    ON didgo_app.ocr_training_samples(status, problem_group_key);
