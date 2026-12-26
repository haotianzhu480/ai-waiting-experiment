-- Run with psql -X -q -v ON_ERROR_STOP=1. No session tokens or free text.
COPY (
  SELECT s.id, CASE WHEN s.experiment_version ~ '^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63} s.condition, s.task_type, s.delay_seconds,
         s.status, s.created_at, s.completed_at, t.task_index, t.id AS turn_id,
         t.first_token_server_ms, t.total_server_ms,
         t.first_token_server_ms - 1000 * s.delay_seconds AS excess_ms,
         (SELECT count(*) FROM jsonb_array_elements(CASE WHEN jsonb_typeof(s.event_log_json)='array' THEN s.event_log_json ELSE '[]'::jsonb END) e
          WHERE e->>'type'='turn_unconfirmed') AS unconfirmed_session_turns,
         CASE WHEN s.survey_json->>'perceived_wait' ~ '^[1-7]$' THEN s.survey_json->>'perceived_wait' END AS perceived_wait,
         CASE WHEN s.survey_json->>'time_passed' ~ '^[1-7]$' THEN s.survey_json->>'time_passed' END AS time_passed,
         CASE WHEN s.survey_json->>'uncertainty' ~ '^[1-7]$' THEN s.survey_json->>'uncertainty' END AS uncertainty,
         CASE WHEN s.survey_json->>'boredom' ~ '^[1-7]$' THEN s.survey_json->>'boredom' END AS boredom,
         CASE WHEN s.survey_json->>'anxiety' ~ '^[1-7]$' THEN s.survey_json->>'anxiety' END AS anxiety,
         CASE WHEN s.survey_json->>'annoyance' ~ '^[1-7]$' THEN s.survey_json->>'annoyance' END AS annoyance,
         CASE WHEN s.survey_json->>'pleasantness' ~ '^[1-7]$' THEN s.survey_json->>'pleasantness' END AS pleasantness,
         CASE WHEN s.survey_json->>'thoughtful' ~ '^[1-7]$' THEN s.survey_json->>'thoughtful' END AS thoughtful,
         CASE WHEN s.survey_json->>'useful' ~ '^[1-7]$' THEN s.survey_json->>'useful' END AS useful,
         CASE WHEN s.survey_json->>'satisfaction' ~ '^[1-7]$' THEN s.survey_json->>'satisfaction' END AS satisfaction
  FROM experiment_sessions s
  LEFT JOIN experiment_chat_turns t ON t.session_id=s.id
  ORDER BY s.created_at, s.id, t.id
) TO STDOUT WITH (FORMAT CSV, HEADER TRUE, ENCODING 'UTF8');
 THEN s.experiment_version END AS experiment_version, s.condition, s.task_type, s.delay_seconds,
         s.status, s.created_at, s.completed_at, t.task_index, t.id AS turn_id,
         t.first_token_server_ms, t.total_server_ms,
         t.first_token_server_ms - 1000 * s.delay_seconds AS excess_ms,
         (SELECT count(*) FROM jsonb_array_elements(s.event_log_json) e
          WHERE e->>'type'='turn_unconfirmed') AS unconfirmed_session_turns,
         CASE WHEN s.survey_json->>'perceived_wait' ~ '^[1-7]$' THEN s.survey_json->>'perceived_wait' END AS perceived_wait,
         CASE WHEN s.survey_json->>'time_passed' ~ '^[1-7]$' THEN s.survey_json->>'time_passed' END AS time_passed,
         CASE WHEN s.survey_json->>'uncertainty' ~ '^[1-7]$' THEN s.survey_json->>'uncertainty' END AS uncertainty,
         CASE WHEN s.survey_json->>'boredom' ~ '^[1-7]$' THEN s.survey_json->>'boredom' END AS boredom,
         CASE WHEN s.survey_json->>'anxiety' ~ '^[1-7]$' THEN s.survey_json->>'anxiety' END AS anxiety,
         CASE WHEN s.survey_json->>'annoyance' ~ '^[1-7]$' THEN s.survey_json->>'annoyance' END AS annoyance,
         CASE WHEN s.survey_json->>'pleasantness' ~ '^[1-7]$' THEN s.survey_json->>'pleasantness' END AS pleasantness,
         CASE WHEN s.survey_json->>'thoughtful' ~ '^[1-7]$' THEN s.survey_json->>'thoughtful' END AS thoughtful,
         CASE WHEN s.survey_json->>'useful' ~ '^[1-7]$' THEN s.survey_json->>'useful' END AS useful,
         CASE WHEN s.survey_json->>'satisfaction' ~ '^[1-7]$' THEN s.survey_json->>'satisfaction' END AS satisfaction
  FROM experiment_sessions s
  LEFT JOIN experiment_chat_turns t ON t.session_id=s.id
  ORDER BY s.created_at, s.id, t.id
) TO STDOUT WITH (FORMAT CSV, HEADER TRUE, ENCODING 'UTF8');
