-- Extend v1 without changing its checksum or promoting body-only reviews.
ALTER TABLE didgo_app.ocr_training_samples
    ADD COLUMN IF NOT EXISTS reviewed_sections JSONB;

ALTER TABLE didgo_app.ocr_training_samples
    DROP CONSTRAINT ocr_training_samples_target_scope_check;
ALTER TABLE didgo_app.ocr_training_samples
    ADD CONSTRAINT ocr_training_samples_target_scope_check
    CHECK (target_scope IN ('qwen_body_equations_choices', 'hybrid_full_transcription'));

ALTER TABLE didgo_app.ocr_training_samples
    DROP CONSTRAINT ocr_training_samples_status_check;
ALTER TABLE didgo_app.ocr_training_samples
    ADD CONSTRAINT ocr_training_samples_status_check
    CHECK (status IN ('draft', 'queued', 'trained', 'withdrawn'));

ALTER TABLE didgo_app.ocr_training_samples
    ADD CONSTRAINT ocr_training_samples_sections_check CHECK (
        (target_scope = 'qwen_body_equations_choices' AND reviewed_sections IS NULL)
        OR (target_scope = 'hybrid_full_transcription' AND reviewed_sections IS NOT NULL
            AND jsonb_typeof(reviewed_sections) = 'object'
            AND reviewed_sections ?& ARRAY['body', 'table', 'visual', 'unreadable']
            AND jsonb_typeof(reviewed_sections->'body') = 'string'
            AND jsonb_typeof(reviewed_sections->'table') = 'string'
            AND jsonb_typeof(reviewed_sections->'visual') = 'string'
            AND jsonb_typeof(reviewed_sections->'unreadable') = 'string'
            AND length(trim(reviewed_sections->>'body')) > 0
            AND length(trim(reviewed_sections->>'table')) > 0
            AND length(trim(reviewed_sections->>'visual')) > 0
            AND length(trim(reviewed_sections->>'unreadable')) > 0)
    );
