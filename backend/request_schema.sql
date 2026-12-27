CREATE TABLE IF NOT EXISTS experiment_chat_requests (
  request_id UUID PRIMARY KEY,
  session_id UUID NOT NULL REFERENCES experiment_sessions(id) ON DELETE CASCADE,
  fingerprint TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('running','completed','failed','expired')),
  created_at TIMESTAMPTZ NOT NULL,
  finished_at TIMESTAMPTZ,
  turn_id BIGINT UNIQUE REFERENCES experiment_chat_turns(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_chat_requests_created ON experiment_chat_requests(created_at);
CREATE INDEX IF NOT EXISTS idx_chat_requests_session ON experiment_chat_requests(session_id, status);
CREATE TABLE IF NOT EXISTS experiment_start_requests (
  request_id UUID PRIMARY KEY,
  session_id UUID NOT NULL UNIQUE REFERENCES experiment_sessions(id) ON DELETE CASCADE
);
