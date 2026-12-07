CREATE TABLE admin_ocr_documents (
    submission_id BIGINT NOT NULL,
    revision INTEGER NOT NULL,
    source_ocr_result_id BIGINT REFERENCES problem_ocr_results(id),
    document_json TEXT NOT NULL,
    PRIMARY KEY (submission_id, revision),
    FOREIGN KEY (submission_id, revision)
        REFERENCES admin_ocr_corrections(submission_id, revision)
);
