CREATE TABLE IF NOT EXISTS ocr_auto_training_runs (
    id TEXT PRIMARY KEY,
    started_epoch REAL NOT NULL,
    status TEXT NOT NULL,
    previous_checkpoint TEXT NOT NULL,
    candidate_checkpoint TEXT,
    work_directory TEXT NOT NULL,
    review_ids_json TEXT NOT NULL,
    batch_sha256 TEXT NOT NULL,
    decision_json TEXT,
    error_message TEXT,
    finished_epoch REAL
);
CREATE TABLE IF NOT EXISTS ocr_auto_training_controller (
    id INTEGER PRIMARY KEY CHECK(id=1),
    threshold INTEGER NOT NULL DEFAULT 10 CHECK(threshold>0),
    enabled INTEGER NOT NULL DEFAULT 0,
    phase TEXT NOT NULL DEFAULT 'disabled',
    message TEXT NOT NULL DEFAULT '',
    heartbeat_epoch REAL NOT NULL DEFAULT 0
);
INSERT OR IGNORE INTO ocr_auto_training_controller(id) VALUES(1);
