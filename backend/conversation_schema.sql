CREATE TABLE IF NOT EXISTS conversation_sessions (
  id TEXT PRIMARY KEY,
  session_token TEXT UNIQUE NOT NULL,
  start_id TEXT UNIQUE NOT NULL,
  study_version TEXT NOT NULL,
  mode TEXT NOT NULL CHECK (mode IN ('mock','live')),
  model TEXT NOT NULL,
  assigned_delay INTEGER NOT NULL CHECK (assigned_delay IN (5,20,45)),
  status TEXT NOT NULL CHECK (status IN ('started','completed')),
  created_at TEXT NOT NULL,
  completed_at TEXT,
  survey_json TEXT
);
CREATE TABLE IF NOT EXISTS conversation_requests (
  request_id TEXT PRIMARY KEY,
  session_id TEXT NOT NULL REFERENCES conversation_sessions(id) ON DELETE CASCADE,
  turn_index INTEGER NOT NULL CHECK (turn_index BETWEEN 1 AND 5),
  prompt TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('running','completed','failed','expired')),
  created_at TEXT NOT NULL,
  finished_at TEXT,
  assistant_response TEXT,
  provider_first_ms INTEGER,
  server_first_ms INTEGER,
  total_server_ms INTEGER,
  prompt_tokens INTEGER,
  completion_tokens INTEGER,
  finish_reason TEXT,
  telemetry_json TEXT,
  turn_survey_json TEXT
);
CREATE INDEX IF NOT EXISTS conversation_groups ON conversation_sessions(study_version,mode,assigned_delay);
CREATE INDEX IF NOT EXISTS conversation_attempts ON conversation_requests(created_at,status,session_id);
CREATE UNIQUE INDEX IF NOT EXISTS conversation_one_completed_turn ON conversation_requests(session_id,turn_index) WHERE status='completed';

-- 3.1: stable per-round assignments. 3.0 has no plan rows and retains fixed session delay.
CREATE TABLE IF NOT EXISTS conversation_round_plans (
  session_id TEXT NOT NULL REFERENCES conversation_sessions(id) ON DELETE CASCADE,
  turn_index INTEGER NOT NULL CHECK (turn_index BETWEEN 1 AND 5),
  assigned_delay INTEGER NOT NULL CHECK (assigned_delay IN (5,20,45)),
  PRIMARY KEY(session_id,turn_index)
);
