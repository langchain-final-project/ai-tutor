-- 사용자가 수정 후 확인 완료한 Qwen 본문·수식·선택지의 자동 수집 기록.
-- 원본 사진·OCR·입력 버전은 수정하지 않는다.
CREATE TABLE IF NOT EXISTS ocr_training_reviews (
    id INTEGER PRIMARY KEY,
    input_version_id INTEGER NOT NULL UNIQUE REFERENCES problem_input_versions(id),
    problem_group_key TEXT NOT NULL CHECK(length(trim(problem_group_key)) BETWEEN 1 AND 160),
    reviewer_id TEXT NOT NULL CHECK(length(trim(reviewer_id)) > 0),
    status TEXT NOT NULL CHECK(status IN ('approved', 'revoked')),
    target_scope TEXT NOT NULL DEFAULT 'qwen_body_equations_choices'
        CHECK(target_scope = 'qwen_body_equations_choices'),
    body_sha256 TEXT NOT NULL,
    image_context_sha256 TEXT NOT NULL,
    reviewed_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    used_in_training_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_ocr_training_reviews_groups
    ON ocr_training_reviews(problem_group_key, status);
