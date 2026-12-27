CREATE TABLE IF NOT EXISTS waiting_pilot_sessions (
  id TEXT PRIMARY KEY,
  session_token TEXT UNIQUE NOT NULL,
  start_id TEXT UNIQUE NOT NULL,
  study_version TEXT NOT NULL,
  assigned_delay INTEGER NOT NULL CHECK (assigned_delay IN (5,20,45)),
  sequence_index INTEGER NOT NULL CHECK (sequence_index BETWEEN 0 AND 3),
  status TEXT NOT NULL CHECK (status IN ('started','completed')),
  created_at TEXT NOT NULL,
  completed_at TEXT,
  background_json TEXT
);
CREATE TABLE IF NOT EXISTS waiting_pilot_trials (
  session_id TEXT NOT NULL REFERENCES waiting_pilot_sessions(id) ON DELETE CASCADE,
  trial_index INTEGER NOT NULL CHECK (trial_index IN (1,2)),
  material_id TEXT NOT NULL,
  request_id TEXT UNIQUE NOT NULL,
  requested_at TEXT NOT NULL,
  eligible_at TEXT NOT NULL,
  released_at TEXT,
  server_ms INTEGER,
  response_json TEXT,
  recorded_at TEXT,
  survey_json TEXT,
  PRIMARY KEY(session_id, trial_index)
);
CREATE INDEX IF NOT EXISTS waiting_pilot_group_idx ON waiting_pilot_sessions(study_version, assigned_delay, sequence_index);
