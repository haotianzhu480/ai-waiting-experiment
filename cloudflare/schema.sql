-- Cloudflare D1 schema for AI waiting experience study
-- Run this in the D1 Console or with: wrangler d1 execute ai-waiting-experiment --remote --file=cloudflare/schema.sql

CREATE TABLE IF NOT EXISTS experiment_sessions (
  id TEXT PRIMARY KEY,
  session_token TEXT NOT NULL UNIQUE,
  condition TEXT NOT NULL CHECK (condition IN (
    'creation-2','creation-9','creation-20',
    'advice-2','advice-9','advice-20'
  )),
  task_type TEXT NOT NULL CHECK (task_type IN ('creation','advice')),
  delay_seconds INTEGER NOT NULL CHECK (delay_seconds IN (2,9,20)),
  experiment_version TEXT NOT NULL,
  consented_at TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'started' CHECK (status IN ('started','completed')),
  survey_json TEXT NOT NULL DEFAULT '{}',
  task_records_json TEXT NOT NULL DEFAULT '[]',
  event_log_json TEXT NOT NULL DEFAULT '[]',
  created_at TEXT NOT NULL,
  completed_at TEXT
);

CREATE TABLE IF NOT EXISTS experiment_chat_turns (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id TEXT NOT NULL REFERENCES experiment_sessions(id) ON DELETE CASCADE,
  task_index INTEGER NOT NULL CHECK (task_index BETWEEN 1 AND 3),
  user_prompt TEXT NOT NULL,
  assistant_response TEXT NOT NULL,
  first_token_server_ms INTEGER,
  total_server_ms INTEGER,
  created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_sessions_condition ON experiment_sessions(condition);
CREATE INDEX IF NOT EXISTS idx_chat_session ON experiment_chat_turns(session_id);
