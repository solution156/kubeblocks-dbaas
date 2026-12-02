CREATE TABLE IF NOT EXISTS dbaas_restore_drill (
    run_id text,
    stage text CHECK (stage IN ('before', 'after')),
    written_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (run_id, stage)
);
INSERT INTO dbaas_restore_drill (run_id, stage)
VALUES (:'run_id', :'stage')
RETURNING floor(extract(epoch FROM written_at))::bigint;
