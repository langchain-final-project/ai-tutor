-- PostgreSQL student persistence. Derived from the current SQLite invariants.
-- Shared public.questions/units/topics are retained, not recreated.
CREATE FUNCTION didgo_app.valid_json(value TEXT) RETURNS BOOLEAN
LANGUAGE plpgsql IMMUTABLE AS $fn$
BEGIN
 PERFORM value::jsonb;
 RETURN value IS NOT NULL;
EXCEPTION WHEN invalid_text_representation THEN RETURN FALSE;
END;
$fn$;


CREATE TABLE uploaded_problems (
    id BIGSERIAL PRIMARY KEY,
    original_filename TEXT NOT NULL CHECK (length(original_filename) > 0),
    mime_type TEXT NOT NULL CHECK (mime_type IN (
        'image/jpeg', 'image/png', 'image/webp', 'image/heic', 'image/heif'
    )),
    image_sha256 TEXT NOT NULL CHECK (length(image_sha256) = 64),
    image_content BYTEA NOT NULL CHECK (length(image_content) > 0),
    created_at TEXT NOT NULL DEFAULT (to_char(clock_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'))
);

CREATE TABLE problem_ocr_results (
    id BIGSERIAL PRIMARY KEY,
    uploaded_problem_id BIGINT NOT NULL,
    model_name TEXT NOT NULL CHECK (length(model_name) > 0),
    model_version TEXT,
    pipeline_version TEXT NOT NULL CHECK (length(pipeline_version) > 0),
    status TEXT NOT NULL CHECK (status IN ('completed', 'failed')),
    ocr_text TEXT,
    equation_latex TEXT,
    figure_text TEXT,
    raw_response_json TEXT CHECK (raw_response_json IS NULL OR didgo_app.valid_json(raw_response_json)),
    error_message TEXT,
    created_at TEXT NOT NULL DEFAULT (to_char(clock_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"')),
    CHECK (
        (status = 'completed' AND ocr_text IS NOT NULL AND length(trim(ocr_text)) > 0 AND error_message IS NULL)
        OR (status = 'failed' AND error_message IS NOT NULL AND length(trim(error_message)) > 0)
    )
);

CREATE TABLE problem_classifications (
    id BIGSERIAL PRIMARY KEY,
    ocr_result_id BIGINT NOT NULL,
    method TEXT NOT NULL CHECK (method IN ('exact_match', 'retrieval', 'model', 'hybrid', 'manual')),
    model_name TEXT,
    model_version TEXT,
    pipeline_version TEXT NOT NULL CHECK (length(pipeline_version) > 0),
    status TEXT NOT NULL CHECK (status IN ('classified', 'unclassified', 'failed')),
    source_topic_code TEXT,
    matched_question_id TEXT,
    confidence DOUBLE PRECISION CHECK (confidence BETWEEN 0.0 AND 1.0),
    reason TEXT,
    error_message TEXT,
    raw_response_json TEXT CHECK (raw_response_json IS NULL OR didgo_app.valid_json(raw_response_json)),
    created_at TEXT NOT NULL DEFAULT (to_char(clock_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"')),
    CHECK (
        (status = 'classified' AND source_topic_code IS NOT NULL AND error_message IS NULL)
        OR (status = 'unclassified' AND source_topic_code IS NULL AND matched_question_id IS NULL
            AND confidence IS NULL AND error_message IS NULL)
        OR (status = 'failed' AND source_topic_code IS NULL AND matched_question_id IS NULL
            AND confidence IS NULL AND error_message IS NOT NULL AND length(trim(error_message)) > 0)
    )
);

CREATE TABLE problem_classification_candidates (
    classification_id BIGINT NOT NULL,
    rank BIGINT NOT NULL CHECK (rank > 0),
    source_topic_code TEXT NOT NULL,
    matched_question_id TEXT,
    score DOUBLE PRECISION,
    score_name TEXT,
    reason TEXT,
    PRIMARY KEY (classification_id, rank),
    UNIQUE (classification_id, source_topic_code),
    CHECK ((score IS NULL AND score_name IS NULL)
        OR (score IS NOT NULL AND score_name IS NOT NULL AND length(trim(score_name)) > 0))
);

CREATE TABLE problem_submissions (
    id BIGSERIAL PRIMARY KEY,

    owner_id TEXT NOT NULL
        CHECK (length(trim(owner_id)) > 0),

    input_kind TEXT NOT NULL
        CHECK (input_kind IN ('photo', 'text')),

    uploaded_problem_id BIGINT UNIQUE,

    created_at TEXT NOT NULL
        DEFAULT (to_char(clock_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"')),

    CHECK (
        (input_kind = 'photo' AND uploaded_problem_id IS NOT NULL)
        OR
        (input_kind = 'text' AND uploaded_problem_id IS NULL)
    )
);

CREATE TABLE problem_input_versions (
    id BIGSERIAL PRIMARY KEY,

    submission_id BIGINT NOT NULL,

    version_number BIGINT NOT NULL
        CHECK (version_number > 0),

    source_ocr_result_id BIGINT,

    origin TEXT NOT NULL
        CHECK (origin IN ('ocr', 'student')),

    content_text TEXT NOT NULL
        CHECK (length(trim(content_text)) > 0),

    created_at TEXT NOT NULL
        DEFAULT (to_char(clock_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"')),

    confirmed_at TEXT,

    UNIQUE (submission_id, version_number),

    CHECK (
        origin = 'student'
        OR source_ocr_result_id IS NOT NULL
    )
);

CREATE TABLE problem_ocr_jobs (
    id TEXT PRIMARY KEY NOT NULL,

    submission_id BIGINT NOT NULL,

    status TEXT NOT NULL DEFAULT 'queued'
        CHECK (
            status IN ('queued', 'running', 'completed', 'failed')
        ),

    ocr_result_id BIGINT,

    error_message TEXT,

    created_at TEXT NOT NULL
        DEFAULT (to_char(clock_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"')),

    started_at TEXT,
    finished_at TEXT, selected_region_json TEXT
    CHECK (
        selected_region_json IS NULL
        OR (didgo_app.valid_json(selected_region_json)
            AND jsonb_typeof(selected_region_json::jsonb) = 'object')
    ),

    CHECK (
        (
            status = 'queued'
            AND started_at IS NULL
            AND finished_at IS NULL
            AND ocr_result_id IS NULL
            AND error_message IS NULL
        )
        OR
        (
            status = 'running'
            AND started_at IS NOT NULL
            AND finished_at IS NULL
            AND ocr_result_id IS NULL
            AND error_message IS NULL
        )
        OR
        (
            status = 'completed'
            AND started_at IS NOT NULL
            AND finished_at IS NOT NULL
            AND ocr_result_id IS NOT NULL
            AND error_message IS NULL
        )
        OR
        (
            status = 'failed'
            AND finished_at IS NOT NULL
            AND error_message IS NOT NULL
            AND length(trim(error_message)) > 0
        )
    )
, storage_order BIGSERIAL NOT NULL);

CREATE TABLE problem_ocr_job_events (
    id BIGSERIAL PRIMARY KEY,

    job_id TEXT NOT NULL,

    event_type TEXT NOT NULL
        CHECK (length(trim(event_type)) > 0),

    payload_json TEXT NOT NULL
        CHECK (
            didgo_app.valid_json(payload_json)
            AND jsonb_typeof(payload_json::jsonb) = 'object'
        ),

    created_at TEXT NOT NULL
        DEFAULT (to_char(clock_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'))
);

CREATE TABLE student_work_versions (
    id BIGSERIAL PRIMARY KEY,
    submission_id BIGINT NOT NULL,
    problem_input_version_id BIGINT NOT NULL,
    version_number BIGINT NOT NULL CHECK (version_number > 0),
    steps_json TEXT NOT NULL CHECK (
        didgo_app.valid_json(steps_json) AND jsonb_typeof(steps_json::jsonb) = 'array'
        AND jsonb_array_length(steps_json::jsonb) <= 100
    ),
    created_at TEXT NOT NULL DEFAULT (to_char(clock_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"')),
    confirmed_at TEXT,
    UNIQUE (problem_input_version_id, version_number),
    UNIQUE (id, problem_input_version_id)
);

CREATE TABLE solution_verifications (
    id BIGSERIAL PRIMARY KEY,
    submission_id BIGINT NOT NULL,
    problem_input_version_id BIGINT NOT NULL,
    work_version_id BIGINT,
    problem_version_number BIGINT NOT NULL CHECK (problem_version_number > 0),
    work_version_number BIGINT NOT NULL CHECK (work_version_number >= 0),
    input_fingerprint TEXT NOT NULL CHECK (length(input_fingerprint) = 64),
    verifier_version TEXT NOT NULL,
    problem_json TEXT NOT NULL CHECK (didgo_app.valid_json(problem_json) AND jsonb_typeof(problem_json::jsonb) = 'object'),
    work_json TEXT NOT NULL CHECK (didgo_app.valid_json(work_json) AND jsonb_typeof(work_json::jsonb) = 'object'),
    evaluation_json TEXT NOT NULL CHECK (didgo_app.valid_json(evaluation_json) AND jsonb_typeof(evaluation_json::jsonb) = 'object'),
    created_at TEXT NOT NULL DEFAULT (to_char(clock_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"')),
    CHECK ((work_version_id IS NULL AND work_version_number = 0)
           OR (work_version_id IS NOT NULL AND work_version_number > 0))
);

CREATE TABLE feedback_view_events (
    id BIGSERIAL PRIMARY KEY,
    verification_result_id BIGINT NOT NULL UNIQUE,
    feedback_json TEXT NOT NULL CHECK (didgo_app.valid_json(feedback_json) AND jsonb_typeof(feedback_json::jsonb) = 'object'),
    viewed_at TEXT NOT NULL DEFAULT (to_char(clock_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'))
);

CREATE TABLE photo_equation_sources (
    submission_id BIGSERIAL PRIMARY KEY,
    source_submission_id BIGINT NOT NULL,
    source_input_version_id BIGINT NOT NULL,
    created_at TEXT NOT NULL
        DEFAULT (to_char(clock_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"')));

CREATE TABLE problem_input_type_matches (
    id BIGSERIAL PRIMARY KEY,
    input_version_id BIGINT NOT NULL,
    scope_key TEXT NOT NULL,
    input_sha256 TEXT NOT NULL CHECK(length(input_sha256) = 64),
    result_json TEXT NOT NULL CHECK(didgo_app.valid_json(result_json)),
    created_at TEXT NOT NULL DEFAULT (to_char(clock_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'))
);

CREATE TABLE tutor_sessions (
    id BIGSERIAL PRIMARY KEY,
    submission_id BIGINT NOT NULL,
    input_version_id BIGINT NOT NULL,
    subject TEXT NOT NULL CHECK(length(trim(subject)) > 0),
    target_text TEXT NOT NULL CHECK(length(trim(target_text)) > 0),
    target_sha256 TEXT NOT NULL,
    problem_json TEXT NOT NULL CHECK(didgo_app.valid_json(problem_json)),
    state_json TEXT NOT NULL CHECK(didgo_app.valid_json(state_json)),
    revision BIGINT NOT NULL DEFAULT 0 CHECK(revision >= 0),
    created_at TEXT NOT NULL DEFAULT (to_char(clock_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"')),
    updated_at TEXT NOT NULL DEFAULT (to_char(clock_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"')),
    UNIQUE(input_version_id, subject, target_sha256)
);

CREATE TABLE tutor_turns (
    id BIGSERIAL PRIMARY KEY,
    session_id BIGINT NOT NULL,
    request_id TEXT NOT NULL,
    request_sha256 TEXT NOT NULL,
    expected_revision BIGINT NOT NULL CHECK(expected_revision >= 0),
    request_json TEXT NOT NULL CHECK(didgo_app.valid_json(request_json)),
    status TEXT NOT NULL CHECK(status IN ('running','completed','failed','stale')),
    lease_token TEXT NOT NULL,
    lease_expires_at DOUBLE PRECISION NOT NULL,
    response_json TEXT CHECK(response_json IS NULL OR didgo_app.valid_json(response_json)),
    state_after_json TEXT CHECK(state_after_json IS NULL OR didgo_app.valid_json(state_after_json)),
    error TEXT,
    created_at TEXT NOT NULL DEFAULT (to_char(clock_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"')),
    completed_at TEXT,
    UNIQUE(session_id, request_id),
    CHECK(status <> 'completed' OR (response_json IS NOT NULL AND state_after_json IS NOT NULL))
);

CREATE TABLE learning_activities (
    id BIGSERIAL PRIMARY KEY,
    path_id BIGINT NOT NULL,
    session_id BIGINT UNIQUE,
    catalog_item_id TEXT NOT NULL,
    source_question_id TEXT NOT NULL,
    question_text TEXT NOT NULL,
    target_text TEXT NOT NULL,
    mode TEXT NOT NULL CHECK(mode IN ('practice','independent','review')),
    status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','completed','needs_support')),
    is_new_question BIGINT NOT NULL CHECK(is_new_question IN (0,1)),
    selection_reason TEXT NOT NULL,
    outcome_json TEXT NOT NULL CHECK(didgo_app.valid_json(outcome_json)),
    created_at TEXT NOT NULL DEFAULT (to_char(clock_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"')),
    completed_at TEXT
);

CREATE TABLE "learning_paths" (
    id BIGSERIAL PRIMARY KEY,
    source_session_id BIGINT NOT NULL UNIQUE,
    type_code TEXT NOT NULL CHECK(length(trim(type_code)) > 0),
    type_name TEXT NOT NULL,
    phase TEXT NOT NULL DEFAULT 'remediation'
        CHECK(phase IN ('remediation','practice','independent','review_due','review')),
    revision BIGINT NOT NULL DEFAULT 0 CHECK(revision >= 0),
    current_activity_id BIGINT,
    review_due_at TEXT,
    review_count BIGINT NOT NULL DEFAULT 0 CHECK(review_count >= 0),
    policy_version TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (to_char(clock_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"')),
    updated_at TEXT NOT NULL DEFAULT (to_char(clock_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'))
);

CREATE INDEX ix_uploaded_problems_hash ON uploaded_problems (image_sha256);

CREATE INDEX ix_problem_ocr_upload ON problem_ocr_results (uploaded_problem_id);

CREATE INDEX ix_problem_classifications_ocr ON problem_classifications (ocr_result_id);

CREATE INDEX ix_problem_classifications_topic ON problem_classifications (source_topic_code);

CREATE INDEX ix_problem_classifications_question ON problem_classifications (matched_question_id);

CREATE INDEX ix_problem_candidates_topic ON problem_classification_candidates (source_topic_code);

CREATE UNIQUE INDEX ux_problem_ocr_jobs_active
ON problem_ocr_jobs (submission_id)
WHERE status IN ('queued', 'running');

CREATE INDEX ix_problem_ocr_job_events_job
ON problem_ocr_job_events (job_id, id);

CREATE UNIQUE INDEX ux_input_versions_id_submission
ON problem_input_versions (id, submission_id);

CREATE INDEX ix_input_type_match_version
ON problem_input_type_matches(input_version_id, scope_key, id);

CREATE UNIQUE INDEX ix_tutor_one_running ON tutor_turns(session_id) WHERE status='running';

CREATE INDEX ix_tutor_turn_history ON tutor_turns(session_id,id);

CREATE INDEX ix_tutor_submission ON tutor_sessions(submission_id,id);

CREATE INDEX ix_learning_activity_path ON learning_activities(path_id,id);

ALTER TABLE problem_ocr_results ADD FOREIGN KEY (uploaded_problem_id) REFERENCES uploaded_problems(id) DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE problem_classifications ADD FOREIGN KEY (ocr_result_id) REFERENCES problem_ocr_results(id) DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE problem_classifications ADD FOREIGN KEY (source_topic_code) REFERENCES topics(source_topic_code) DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE problem_classifications ADD FOREIGN KEY (matched_question_id) REFERENCES questions(id) DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE problem_classification_candidates ADD FOREIGN KEY (classification_id) REFERENCES problem_classifications(id) DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE problem_classification_candidates ADD FOREIGN KEY (source_topic_code) REFERENCES topics(source_topic_code) DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE problem_classification_candidates ADD FOREIGN KEY (matched_question_id) REFERENCES questions(id) DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE problem_submissions ADD FOREIGN KEY (uploaded_problem_id) REFERENCES uploaded_problems(id) DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE problem_input_versions ADD FOREIGN KEY (submission_id) REFERENCES problem_submissions(id) DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE problem_input_versions ADD FOREIGN KEY (source_ocr_result_id) REFERENCES problem_ocr_results(id) DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE problem_ocr_jobs ADD FOREIGN KEY (submission_id) REFERENCES problem_submissions(id) DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE problem_ocr_jobs ADD FOREIGN KEY (ocr_result_id) REFERENCES problem_ocr_results(id) DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE problem_ocr_job_events ADD FOREIGN KEY (job_id) REFERENCES problem_ocr_jobs(id) DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE student_work_versions ADD FOREIGN KEY (submission_id) REFERENCES problem_submissions(id) DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE student_work_versions ADD FOREIGN KEY (problem_input_version_id, submission_id)
        REFERENCES problem_input_versions (id, submission_id) DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE solution_verifications ADD FOREIGN KEY (submission_id) REFERENCES problem_submissions(id) DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE solution_verifications ADD FOREIGN KEY (problem_input_version_id, submission_id)
        REFERENCES problem_input_versions (id, submission_id) DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE solution_verifications ADD FOREIGN KEY (work_version_id, problem_input_version_id)
        REFERENCES student_work_versions (id, problem_input_version_id) DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE feedback_view_events ADD FOREIGN KEY (verification_result_id) REFERENCES solution_verifications(id) DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE photo_equation_sources ADD FOREIGN KEY (submission_id) REFERENCES problem_submissions(id) DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE photo_equation_sources ADD FOREIGN KEY (source_submission_id) REFERENCES problem_submissions(id) DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE photo_equation_sources ADD FOREIGN KEY (source_input_version_id, source_submission_id)
        REFERENCES problem_input_versions (id, submission_id) DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE problem_input_type_matches ADD FOREIGN KEY (input_version_id) REFERENCES problem_input_versions(id) DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE tutor_sessions ADD FOREIGN KEY (submission_id) REFERENCES problem_submissions(id) DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE tutor_sessions ADD FOREIGN KEY (input_version_id) REFERENCES problem_input_versions(id) DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE tutor_turns ADD FOREIGN KEY (session_id) REFERENCES tutor_sessions(id) DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE learning_activities ADD FOREIGN KEY (path_id) REFERENCES learning_paths(id) DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE learning_activities ADD FOREIGN KEY (session_id) REFERENCES tutor_sessions(id) DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE learning_paths ADD FOREIGN KEY (source_session_id) REFERENCES tutor_sessions(id) DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE learning_paths ADD FOREIGN KEY (current_activity_id) REFERENCES learning_activities(id) DEFERRABLE INITIALLY IMMEDIATE;

CREATE FUNCTION didgo_app.fn_trg_classification_ocr_insert() RETURNS TRIGGER LANGUAGE plpgsql AS $trigger$
BEGIN
IF NOT EXISTS (SELECT 1 FROM problem_ocr_results WHERE id = NEW.ocr_result_id AND status = 'completed') THEN

    RAISE EXCEPTION USING MESSAGE='classification requires completed OCR', ERRCODE='23514';

END IF;
RETURN NEW;
END;
$trigger$;
CREATE TRIGGER trg_classification_ocr_insert BEFORE INSERT ON problem_classifications
FOR EACH ROW EXECUTE FUNCTION didgo_app.fn_trg_classification_ocr_insert();

CREATE FUNCTION didgo_app.fn_trg_classification_ocr_update() RETURNS TRIGGER LANGUAGE plpgsql AS $trigger$
BEGIN
IF NOT EXISTS (SELECT 1 FROM problem_ocr_results WHERE id = NEW.ocr_result_id AND status = 'completed') THEN

    RAISE EXCEPTION USING MESSAGE='classification requires completed OCR', ERRCODE='23514';

END IF;
RETURN NEW;
END;
$trigger$;
CREATE TRIGGER trg_classification_ocr_update BEFORE UPDATE OF ocr_result_id ON problem_classifications
FOR EACH ROW EXECUTE FUNCTION didgo_app.fn_trg_classification_ocr_update();

CREATE FUNCTION didgo_app.fn_trg_ocr_status_update() RETURNS TRIGGER LANGUAGE plpgsql AS $trigger$
BEGIN
IF NEW.status <> 'completed' AND EXISTS (SELECT 1 FROM problem_classifications WHERE ocr_result_id = OLD.id) THEN

    RAISE EXCEPTION USING MESSAGE='classified OCR must remain completed', ERRCODE='23514';

END IF;
RETURN NEW;
END;
$trigger$;
CREATE TRIGGER trg_ocr_status_update BEFORE UPDATE OF status ON problem_ocr_results
FOR EACH ROW EXECUTE FUNCTION didgo_app.fn_trg_ocr_status_update();

CREATE FUNCTION didgo_app.fn_trg_classification_topic_insert() RETURNS TRIGGER LANGUAGE plpgsql AS $trigger$
BEGIN
IF NEW.matched_question_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM questions WHERE id = NEW.matched_question_id AND source_topic_code = NEW.source_topic_code
) THEN

    RAISE EXCEPTION USING MESSAGE='matched question topic mismatch', ERRCODE='23514';

END IF;
RETURN NEW;
END;
$trigger$;
CREATE TRIGGER trg_classification_topic_insert BEFORE INSERT ON problem_classifications
FOR EACH ROW EXECUTE FUNCTION didgo_app.fn_trg_classification_topic_insert();

CREATE FUNCTION didgo_app.fn_trg_classification_topic_update() RETURNS TRIGGER LANGUAGE plpgsql AS $trigger$
BEGIN
IF NEW.matched_question_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM questions WHERE id = NEW.matched_question_id AND source_topic_code = NEW.source_topic_code
) THEN

    RAISE EXCEPTION USING MESSAGE='matched question topic mismatch', ERRCODE='23514';

END IF;
RETURN NEW;
END;
$trigger$;
CREATE TRIGGER trg_classification_topic_update BEFORE UPDATE OF matched_question_id, source_topic_code ON problem_classifications
FOR EACH ROW EXECUTE FUNCTION didgo_app.fn_trg_classification_topic_update();

CREATE FUNCTION didgo_app.fn_trg_candidate_topic_insert() RETURNS TRIGGER LANGUAGE plpgsql AS $trigger$
BEGIN
IF NEW.matched_question_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM questions WHERE id = NEW.matched_question_id AND source_topic_code = NEW.source_topic_code
) THEN

    RAISE EXCEPTION USING MESSAGE='candidate question topic mismatch', ERRCODE='23514';

END IF;
RETURN NEW;
END;
$trigger$;
CREATE TRIGGER trg_candidate_topic_insert BEFORE INSERT ON problem_classification_candidates
FOR EACH ROW EXECUTE FUNCTION didgo_app.fn_trg_candidate_topic_insert();

CREATE FUNCTION didgo_app.fn_trg_candidate_topic_update() RETURNS TRIGGER LANGUAGE plpgsql AS $trigger$
BEGIN
IF NEW.matched_question_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM questions WHERE id = NEW.matched_question_id AND source_topic_code = NEW.source_topic_code
) THEN

    RAISE EXCEPTION USING MESSAGE='candidate question topic mismatch', ERRCODE='23514';

END IF;
RETURN NEW;
END;
$trigger$;
CREATE TRIGGER trg_candidate_topic_update BEFORE UPDATE OF matched_question_id, source_topic_code ON problem_classification_candidates
FOR EACH ROW EXECUTE FUNCTION didgo_app.fn_trg_candidate_topic_update();

CREATE FUNCTION didgo_app.fn_trg_input_version_ocr_insert() RETURNS TRIGGER LANGUAGE plpgsql AS $trigger$
BEGIN
IF NEW.source_ocr_result_id IS NOT NULL
AND NOT EXISTS (
    SELECT 1
    FROM problem_submissions s
    JOIN problem_ocr_results o
        ON o.uploaded_problem_id = s.uploaded_problem_id
    WHERE s.id = NEW.submission_id
      AND o.id = NEW.source_ocr_result_id
) THEN

    RAISE EXCEPTION USING MESSAGE='OCR result belongs to another submission', ERRCODE='23514';

END IF;
RETURN NEW;
END;
$trigger$;
CREATE TRIGGER trg_input_version_ocr_insert BEFORE INSERT ON problem_input_versions
FOR EACH ROW EXECUTE FUNCTION didgo_app.fn_trg_input_version_ocr_insert();

CREATE FUNCTION didgo_app.fn_trg_input_version_content_update() RETURNS TRIGGER LANGUAGE plpgsql AS $trigger$
BEGIN

    RAISE EXCEPTION USING MESSAGE='Create a new input version instead of updating', ERRCODE='23514';

RETURN NEW;
END;
$trigger$;
CREATE TRIGGER trg_input_version_content_update BEFORE UPDATE OF
    id, submission_id, version_number, source_ocr_result_id,
    origin, content_text, created_at ON problem_input_versions
FOR EACH ROW EXECUTE FUNCTION didgo_app.fn_trg_input_version_content_update();

CREATE FUNCTION didgo_app.fn_trg_submission_photo_update() RETURNS TRIGGER LANGUAGE plpgsql AS $trigger$
BEGIN
IF NEW.uploaded_problem_id IS DISTINCT FROM OLD.uploaded_problem_id THEN

    RAISE EXCEPTION USING MESSAGE='Create a new submission for another photo', ERRCODE='23514';

END IF;
RETURN NEW;
END;
$trigger$;
CREATE TRIGGER trg_submission_photo_update BEFORE UPDATE OF uploaded_problem_id ON problem_submissions
FOR EACH ROW EXECUTE FUNCTION didgo_app.fn_trg_submission_photo_update();

CREATE FUNCTION didgo_app.fn_trg_referenced_ocr_photo_update() RETURNS TRIGGER LANGUAGE plpgsql AS $trigger$
BEGIN
IF NEW.uploaded_problem_id IS DISTINCT FROM OLD.uploaded_problem_id
AND EXISTS (
    SELECT 1
    FROM problem_input_versions
    WHERE source_ocr_result_id = OLD.id
) THEN

    RAISE EXCEPTION USING MESSAGE='Referenced OCR photo cannot be changed', ERRCODE='23514';

END IF;
RETURN NEW;
END;
$trigger$;
CREATE TRIGGER trg_referenced_ocr_photo_update BEFORE UPDATE OF uploaded_problem_id ON problem_ocr_results
FOR EACH ROW EXECUTE FUNCTION didgo_app.fn_trg_referenced_ocr_photo_update();

CREATE FUNCTION didgo_app.fn_trg_input_version_initial_state() RETURNS TRIGGER LANGUAGE plpgsql AS $trigger$
BEGIN

    IF NEW.version_number <> (
            SELECT COALESCE(MAX(version_number), 0) + 1
            FROM problem_input_versions
            WHERE submission_id = NEW.submission_id
        ) THEN RAISE EXCEPTION USING MESSAGE='Input versions must be added in order', ERRCODE='23514'; END IF;

    IF NEW.confirmed_at IS NOT NULL THEN RAISE EXCEPTION USING MESSAGE='New input versions must start unconfirmed', ERRCODE='23514'; END IF;

RETURN NEW;
END;
$trigger$;
CREATE TRIGGER trg_input_version_initial_state BEFORE INSERT ON problem_input_versions
FOR EACH ROW EXECUTE FUNCTION didgo_app.fn_trg_input_version_initial_state();

CREATE FUNCTION didgo_app.fn_trg_input_version_confirmation_update() RETURNS TRIGGER LANGUAGE plpgsql AS $trigger$
BEGIN
IF OLD.confirmed_at IS NOT NULL
    OR NEW.confirmed_at IS NULL
    OR length(trim(NEW.confirmed_at)) = 0
    OR EXISTS (
        SELECT 1
        FROM problem_input_versions
        WHERE submission_id = OLD.submission_id
          AND version_number > OLD.version_number
    ) THEN

    RAISE EXCEPTION USING MESSAGE='Only the latest unconfirmed version can be confirmed', ERRCODE='23514';

END IF;
RETURN NEW;
END;
$trigger$;
CREATE TRIGGER trg_input_version_confirmation_update BEFORE UPDATE OF confirmed_at ON problem_input_versions
FOR EACH ROW EXECUTE FUNCTION didgo_app.fn_trg_input_version_confirmation_update();

CREATE FUNCTION didgo_app.fn_trg_ocr_job_submission_insert() RETURNS TRIGGER LANGUAGE plpgsql AS $trigger$
BEGIN
IF NEW.status <> 'queued'
    OR NOT EXISTS (
        SELECT 1
        FROM problem_submissions
        WHERE id = NEW.submission_id
          AND input_kind = 'photo'
    )
    OR EXISTS (
        SELECT 1
        FROM problem_input_versions
        WHERE submission_id = NEW.submission_id
    ) THEN

    RAISE EXCEPTION USING MESSAGE='OCR job requires a photo awaiting OCR and queued status', ERRCODE='23514';

END IF;
RETURN NEW;
END;
$trigger$;
CREATE TRIGGER trg_ocr_job_submission_insert BEFORE INSERT ON problem_ocr_jobs
FOR EACH ROW EXECUTE FUNCTION didgo_app.fn_trg_ocr_job_submission_insert();

CREATE FUNCTION didgo_app.fn_trg_ocr_job_result_update() RETURNS TRIGGER LANGUAGE plpgsql AS $trigger$
BEGIN
IF NEW.ocr_result_id IS NOT NULL
AND NOT EXISTS (
    SELECT 1
    FROM problem_submissions s
    JOIN problem_ocr_results o
        ON o.uploaded_problem_id = s.uploaded_problem_id
    WHERE s.id = NEW.submission_id
      AND o.id = NEW.ocr_result_id
) THEN

    RAISE EXCEPTION USING MESSAGE='OCR result belongs to another submission', ERRCODE='23514';

END IF;
RETURN NEW;
END;
$trigger$;
CREATE TRIGGER trg_ocr_job_result_update BEFORE UPDATE OF ocr_result_id ON problem_ocr_jobs
FOR EACH ROW EXECUTE FUNCTION didgo_app.fn_trg_ocr_job_result_update();

CREATE FUNCTION didgo_app.fn_trg_work_version_insert() RETURNS TRIGGER LANGUAGE plpgsql AS $trigger$
BEGIN

    IF NEW.version_number <> (
        SELECT COALESCE(MAX(version_number), 0) + 1 FROM student_work_versions
        WHERE problem_input_version_id = NEW.problem_input_version_id
    ) THEN RAISE EXCEPTION USING MESSAGE='Work versions must be added in order', ERRCODE='23514'; END IF;
    IF NEW.confirmed_at IS NOT NULL THEN RAISE EXCEPTION USING MESSAGE='New work must start unconfirmed', ERRCODE='23514'; END IF;
    IF EXISTS (
        SELECT 1 FROM problem_input_versions newer
        JOIN problem_input_versions original ON original.id = NEW.problem_input_version_id
        WHERE newer.submission_id = original.submission_id
          AND newer.version_number > original.version_number
    ) THEN RAISE EXCEPTION USING MESSAGE='Work requires the latest problem input', ERRCODE='23514'; END IF;

RETURN NEW;
END;
$trigger$;
CREATE TRIGGER trg_work_version_insert BEFORE INSERT ON student_work_versions
FOR EACH ROW EXECUTE FUNCTION didgo_app.fn_trg_work_version_insert();

CREATE FUNCTION didgo_app.fn_trg_work_content_immutable() RETURNS TRIGGER LANGUAGE plpgsql AS $trigger$
BEGIN

    RAISE EXCEPTION USING MESSAGE='Create a new work version instead of updating', ERRCODE='23514';

RETURN NEW;
END;
$trigger$;
CREATE TRIGGER trg_work_content_immutable BEFORE UPDATE OF id, submission_id, problem_input_version_id,
    version_number, steps_json, created_at ON student_work_versions
FOR EACH ROW EXECUTE FUNCTION didgo_app.fn_trg_work_content_immutable();

CREATE FUNCTION didgo_app.fn_trg_work_confirmation_update() RETURNS TRIGGER LANGUAGE plpgsql AS $trigger$
BEGIN
IF OLD.confirmed_at IS NOT NULL OR NEW.confirmed_at IS NULL
    OR length(trim(NEW.confirmed_at)) = 0
    OR EXISTS (
        SELECT 1 FROM student_work_versions newer
        WHERE newer.problem_input_version_id = OLD.problem_input_version_id
          AND newer.version_number > OLD.version_number
    )
    OR NOT EXISTS (
        SELECT 1 FROM problem_input_versions current
        WHERE current.id = OLD.problem_input_version_id
          AND current.confirmed_at IS NOT NULL
          AND NOT EXISTS (
              SELECT 1 FROM problem_input_versions newer
              WHERE newer.submission_id = current.submission_id
                AND newer.version_number > current.version_number
          )
    ) THEN

    RAISE EXCEPTION USING MESSAGE='Confirm only current work for a confirmed problem', ERRCODE='23514';

END IF;
RETURN NEW;
END;
$trigger$;
CREATE TRIGGER trg_work_confirmation_update BEFORE UPDATE OF confirmed_at ON student_work_versions
FOR EACH ROW EXECUTE FUNCTION didgo_app.fn_trg_work_confirmation_update();

CREATE FUNCTION didgo_app.fn_trg_verification_insert() RETURNS TRIGGER LANGUAGE plpgsql AS $trigger$
BEGIN
IF NOT EXISTS (
    SELECT 1 FROM problem_input_versions p
    WHERE p.id = NEW.problem_input_version_id
      AND p.version_number = NEW.problem_version_number
) OR (NEW.work_version_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM student_work_versions w
    WHERE w.id = NEW.work_version_id AND w.version_number = NEW.work_version_number
)) THEN

    RAISE EXCEPTION USING MESSAGE='Verification version references do not match', ERRCODE='23514';

END IF;
RETURN NEW;
END;
$trigger$;
CREATE TRIGGER trg_verification_insert BEFORE INSERT ON solution_verifications
FOR EACH ROW EXECUTE FUNCTION didgo_app.fn_trg_verification_insert();

CREATE FUNCTION didgo_app.fn_trg_verification_immutable() RETURNS TRIGGER LANGUAGE plpgsql AS $trigger$
BEGIN

    RAISE EXCEPTION USING MESSAGE='Verification records are immutable', ERRCODE='23514';

RETURN NEW;
END;
$trigger$;
CREATE TRIGGER trg_verification_immutable BEFORE UPDATE ON solution_verifications
FOR EACH ROW EXECUTE FUNCTION didgo_app.fn_trg_verification_immutable();

CREATE FUNCTION didgo_app.fn_trg_feedback_event_immutable() RETURNS TRIGGER LANGUAGE plpgsql AS $trigger$
BEGIN

    RAISE EXCEPTION USING MESSAGE='Feedback view records are immutable', ERRCODE='23514';

RETURN NEW;
END;
$trigger$;
CREATE TRIGGER trg_feedback_event_immutable BEFORE UPDATE ON feedback_view_events
FOR EACH ROW EXECUTE FUNCTION didgo_app.fn_trg_feedback_event_immutable();

CREATE FUNCTION didgo_app.fn_trg_ocr_job_region_immutable() RETURNS TRIGGER LANGUAGE plpgsql AS $trigger$
BEGIN
IF NEW.selected_region_json IS DISTINCT FROM OLD.selected_region_json THEN

    RAISE EXCEPTION USING MESSAGE='OCR job input region is immutable', ERRCODE='23514';

END IF;
RETURN NEW;
END;
$trigger$;
CREATE TRIGGER trg_ocr_job_region_immutable BEFORE UPDATE OF selected_region_json ON problem_ocr_jobs
FOR EACH ROW EXECUTE FUNCTION didgo_app.fn_trg_ocr_job_region_immutable();

CREATE FUNCTION didgo_app.fn_trg_photo_equation_source_insert() RETURNS TRIGGER LANGUAGE plpgsql AS $trigger$
BEGIN
IF NOT EXISTS (
    SELECT 1
    FROM problem_submissions target
    JOIN problem_submissions source ON source.id = NEW.source_submission_id
    JOIN problem_input_versions version
        ON version.id = NEW.source_input_version_id
        AND version.submission_id = source.id
    WHERE target.id = NEW.submission_id
        AND target.input_kind = 'text'
        AND source.input_kind = 'photo'
        AND target.owner_id = source.owner_id
        AND version.confirmed_at IS NOT NULL
) THEN

    RAISE EXCEPTION USING MESSAGE='Equation source requires a confirmed photo owned by the same student', ERRCODE='23514';

END IF;
RETURN NEW;
END;
$trigger$;
CREATE TRIGGER trg_photo_equation_source_insert BEFORE INSERT ON photo_equation_sources
FOR EACH ROW EXECUTE FUNCTION didgo_app.fn_trg_photo_equation_source_insert();

CREATE FUNCTION didgo_app.fn_trg_photo_equation_source_immutable() RETURNS TRIGGER LANGUAGE plpgsql AS $trigger$
BEGIN

    RAISE EXCEPTION USING MESSAGE='Photo equation sources are immutable', ERRCODE='23514';

RETURN NEW;
END;
$trigger$;
CREATE TRIGGER trg_photo_equation_source_immutable BEFORE UPDATE ON photo_equation_sources
FOR EACH ROW EXECUTE FUNCTION didgo_app.fn_trg_photo_equation_source_immutable();

CREATE FUNCTION didgo_app.fn_trg_tutor_input_submission() RETURNS TRIGGER LANGUAGE plpgsql AS $trigger$
BEGIN
IF NOT EXISTS (SELECT 1 FROM problem_input_versions v
                 WHERE v.id=NEW.input_version_id AND v.submission_id=NEW.submission_id) THEN

    RAISE EXCEPTION USING MESSAGE='Tutor input belongs to another submission', ERRCODE='23514';

END IF;
RETURN NEW;
END;
$trigger$;
CREATE TRIGGER trg_tutor_input_submission BEFORE INSERT ON tutor_sessions
FOR EACH ROW EXECUTE FUNCTION didgo_app.fn_trg_tutor_input_submission();

CREATE FUNCTION didgo_app.fn_trg_tutor_source_immutable() RETURNS TRIGGER LANGUAGE plpgsql AS $trigger$
BEGIN

    RAISE EXCEPTION USING MESSAGE='Create a new tutor session for changed input', ERRCODE='23514';

RETURN NEW;
END;
$trigger$;
CREATE TRIGGER trg_tutor_source_immutable BEFORE UPDATE OF submission_id,input_version_id,subject,target_text,target_sha256,problem_json ON tutor_sessions
FOR EACH ROW EXECUTE FUNCTION didgo_app.fn_trg_tutor_source_immutable();

CREATE FUNCTION didgo_app.fn_trg_learning_current_activity() RETURNS TRIGGER LANGUAGE plpgsql AS $trigger$
BEGIN
IF NEW.current_activity_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM learning_activities a WHERE a.id=NEW.current_activity_id AND a.path_id=NEW.id
) THEN

    RAISE EXCEPTION USING MESSAGE='Learning activity belongs to another path', ERRCODE='23514';

END IF;
RETURN NEW;
END;
$trigger$;
CREATE TRIGGER trg_learning_current_activity BEFORE UPDATE OF current_activity_id ON learning_paths
FOR EACH ROW EXECUTE FUNCTION didgo_app.fn_trg_learning_current_activity();

CREATE FUNCTION didgo_app.fn_trg_learning_activity_owner() RETURNS TRIGGER LANGUAGE plpgsql AS $trigger$
BEGIN
IF NEW.session_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM learning_paths p
    JOIN tutor_sessions original ON original.id=p.source_session_id
    JOIN problem_submissions source ON source.id=original.submission_id
    JOIN tutor_sessions attempt ON attempt.id=NEW.session_id
    JOIN problem_submissions student ON student.id=attempt.submission_id
    WHERE p.id=NEW.path_id AND student.owner_id=source.owner_id
) THEN

    RAISE EXCEPTION USING MESSAGE='Learning session belongs to another student', ERRCODE='23514';

END IF;
RETURN NEW;
END;
$trigger$;
CREATE TRIGGER trg_learning_activity_owner BEFORE UPDATE OF session_id ON learning_activities
FOR EACH ROW EXECUTE FUNCTION didgo_app.fn_trg_learning_activity_owner();

CREATE VIEW didgo_app.sqlite_master AS
SELECT 'table'::text AS type, tablename::text AS name FROM pg_tables WHERE schemaname='didgo_app'
UNION ALL SELECT 'trigger',trigger_name FROM information_schema.triggers WHERE trigger_schema='didgo_app';

CREATE VIEW public.sqlite_master AS
SELECT 'table'::text AS type, tablename::text AS name FROM pg_tables WHERE schemaname='public'
UNION ALL SELECT 'trigger',trigger_name FROM information_schema.triggers WHERE trigger_schema='public';

CREATE VIEW public.problem_topic_catalog AS
SELECT q.grade,q.semester,q.unit_code,q.unit_name,q.source_topic_code,t.source_topic_name,COUNT(*) AS question_count
FROM public.questions q JOIN public.topics t USING(source_topic_code)
GROUP BY q.grade,q.semester,q.unit_code,q.unit_name,q.source_topic_code,t.source_topic_name;
CREATE TABLE public.benchmark_exclusions (question_id TEXT PRIMARY KEY REFERENCES public.questions(id));
CREATE VIEW public.benchmark_items AS SELECT question_id FROM public.benchmark_exclusions;
