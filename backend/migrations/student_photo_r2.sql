-- Additive migration: old database photos remain readable without R2.
ALTER TABLE didgo_app.uploaded_problems
    ADD COLUMN r2_bucket TEXT,
    ADD COLUMN r2_key TEXT,
    ADD COLUMN r2_byte_count BIGINT,
    ALTER COLUMN image_content DROP NOT NULL,
    ADD CONSTRAINT photo_storage_location CHECK (
        (image_content IS NOT NULL AND r2_bucket IS NULL AND r2_key IS NULL AND r2_byte_count IS NULL)
        OR (image_content IS NULL AND r2_bucket IS NOT NULL AND length(r2_bucket)>0
            AND r2_key IS NOT NULL AND length(r2_key)>0
            AND r2_byte_count IS NOT NULL AND r2_byte_count>0)
    ),
    ADD CONSTRAINT photo_r2_object_unique UNIQUE (r2_bucket, r2_key);
