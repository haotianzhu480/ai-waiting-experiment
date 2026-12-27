-- Exactly one row per session. Timing summaries include follow-ups.
COPY (
  WITH turns AS (
    SELECT session_id, count(*) AS saved_turns, count(DISTINCT task_index) AS tasks_with_replies,
           max(first_token_server_ms) AS slowest_server_ms
    FROM experiment_chat_turns GROUP BY session_id
  ), observed AS (
    SELECT s.id,
           count(*) FILTER (WHERE e->>'type'='turn_unconfirmed') AS unconfirmed,
           count(*) FILTER (WHERE e->>'type'='first_text_dom' AND e->>'hidden'='true') AS hidden,
           avg(CASE WHEN e->>'type'='first_text_dom' AND e->>'hidden'='false'
                    AND e->>'client_ms' ~ '^[0-9]{1,9}$'
                    THEN (e->>'client_ms')::integer END) AS mean_foreground_dom_ms
    FROM experiment_sessions s
    LEFT JOIN LATERAL jsonb_array_elements(
      CASE WHEN jsonb_typeof(s.event_log_json)='array' THEN s.event_log_json ELSE '[]'::jsonb END
    ) e ON true GROUP BY s.id
  )
  SELECT s.id, s.condition, s.task_type, s.delay_seconds, s.status, s.created_at, s.completed_at,
         CASE WHEN s.experiment_version ~ '^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$'
              THEN s.experiment_version END AS experiment_version,
         coalesce(t.saved_turns,0) AS saved_turns, coalesce(t.tasks_with_replies,0) AS tasks_with_replies,
         t.slowest_server_ms, o.unconfirmed, o.hidden, round(o.mean_foreground_dom_ms,1) AS mean_foreground_dom_ms,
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
  JOIN observed o ON o.id=s.id
  LEFT JOIN turns t ON t.session_id=s.id
  ORDER BY s.created_at, s.id
) TO STDOUT WITH (FORMAT CSV, HEADER TRUE, ENCODING 'UTF8');
