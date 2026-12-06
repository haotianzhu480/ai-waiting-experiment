const CONDITIONS = [
  { condition: "creation-2", task_type: "creation", delay_seconds: 2 },
  { condition: "creation-9", task_type: "creation", delay_seconds: 9 },
  { condition: "creation-20", task_type: "creation", delay_seconds: 20 },
  { condition: "advice-2", task_type: "advice", delay_seconds: 2 },
  { condition: "advice-9", task_type: "advice", delay_seconds: 9 },
  { condition: "advice-20", task_type: "advice", delay_seconds: 20 }
];

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const uuid = () => crypto.randomUUID();
const validUuid = (value) => typeof value === "string" &&
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(value);
const json = (data, status = 200, headers = {}) =>
  new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json; charset=utf-8", ...headers }
  });

function corsHeaders(request, env) {
  const origin = request.headers.get("Origin") || "";
  const allowed = env.ALLOWED_ORIGIN || "https://haotianzhu480.github.io";
  const allowOrigin = origin === allowed ? origin : allowed;
  return {
    "Access-Control-Allow-Origin": allowOrigin,
    "Access-Control-Allow-Methods": "POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type",
    "Access-Control-Max-Age": "86400",
    "Vary": "Origin"
  };
}

async function getSession(env, body) {
  if (!validUuid(body.session_id) || !validUuid(body.session_token)) return null;
  return await env.DB.prepare(
    "SELECT * FROM experiment_sessions WHERE id = ? AND session_token = ?"
  ).bind(body.session_id, body.session_token).first();
}

export default {
  async fetch(request, env) {
    const headers = corsHeaders(request, env);
    if (request.method === "OPTIONS") return new Response(null, { status: 204, headers });
    if (request.method !== "POST") return json({ error: "Method not allowed" }, 405, headers);
    if (!env.DB || !env.OPENAI_API_KEY || !env.OPENAI_MODEL) {
      return json({ error: "服务器尚未完成数据库或 AI 密钥配置。" }, 503, headers);
    }

    let body;
    try { body = await request.json(); }
    catch { return json({ error: "Invalid JSON" }, 400, headers); }

    const route = new URL(request.url).pathname.split("/").filter(Boolean).pop();

    if (route === "start") {
      if (body.consent !== true || body.age_confirmed !== true) {
        return json({ error: "Consent and age confirmation are required." }, 400, headers);
      }
      if (env.STUDY_ACCESS_CODE && body.access_code !== env.STUDY_ACCESS_CODE) {
        return json({ error: "参与码不正确。" }, 403, headers);
      }

      const result = await env.DB.prepare(
        "SELECT condition, COUNT(*) AS n FROM experiment_sessions GROUP BY condition"
      ).all();
      const counts = Object.fromEntries(CONDITIONS.map((item) => [item.condition, 0]));
      for (const row of (result.results || [])) {
        if (Object.prototype.hasOwnProperty.call(counts, row.condition)) counts[row.condition] = Number(row.n);
      }
      const minCount = Math.min(...Object.values(counts));
      const choices = CONDITIONS.filter((item) => counts[item.condition] === minCount);
      const chosen = choices[Math.floor(Math.random() * choices.length)];
      const sessionId = uuid();
      const token = uuid();
      const now = new Date().toISOString();

      await env.DB.prepare(
        `INSERT INTO experiment_sessions
         (id, session_token, condition, task_type, delay_seconds, experiment_version, consented_at, status, created_at)
         VALUES (?, ?, ?, ?, ?, ?, ?, 'started', ?)`
      ).bind(sessionId, token, chosen.condition, chosen.task_type, chosen.delay_seconds,
        String(body.experiment_version || "unknown"), now, now).run();

      return json({
        session_id: sessionId,
        session_token: token,
        condition: chosen.condition,
        task_type: chosen.task_type,
        delay_seconds: chosen.delay_seconds
      }, 200, headers);
    }

    if (route === "chat") {
      const session = await getSession(env, body);
      if (!session || session.status !== "started") {
        return json({ error: "实验会话无效或已结束。" }, 403, headers);
      }
      const prompt = typeof body.prompt === "string" ? body.prompt.trim() : "";
      if (!prompt || prompt.length > 4000) {
        return json({ error: "提示词不能为空且不能超过4000字符。" }, 400, headers);
      }
      const taskIndex = Number(body.task_index);
      if (![1, 2, 3].includes(taskIndex)) return json({ error: "Invalid task index" }, 400, headers);

      const count = await env.DB.prepare(
        "SELECT COUNT(*) AS n FROM experiment_chat_turns WHERE session_id = ?"
      ).bind(session.id).first();
      if (Number(count?.n || 0) >= 30) {
        return json({ error: "本次实验已达到30轮上限。" }, 429, headers);
      }

      const history = Array.isArray(body.history) ? body.history.slice(-12) : [];
      const safeHistory = history
        .filter((item) => ["user", "assistant"].includes(item?.role) && typeof item?.content === "string")
        .map((item) => ({ role: item.role, content: item.content.slice(0, 4000) }));
      const instructions = session.task_type === "creation"
        ? "你是一名友好、认真、富有创造力的中文 AI 助手。请帮助参与者完成创作类任务，回答具体、清晰、自然。"
        : "你是一名审慎、友好、实用的中文 AI 助手。请帮助参与者分析问题并提出可执行建议，必要时说明权衡因素。";

      const started = Date.now();
      let upstream;
      try {
        upstream = await fetch("https://api.openai.com/v1/responses", {
          method: "POST",
          headers: {
            "Authorization": "Bearer " + env.OPENAI_API_KEY,
            "Content-Type": "application/json"
          },
          body: JSON.stringify({
            model: env.OPENAI_MODEL,
            instructions,
            input: [...safeHistory, { role: "user", content: prompt }],
            stream: true,
            max_output_tokens: 1200
          })
        });
      } catch {
        return json({ error: "无法连接 AI 服务。" }, 502, headers);
      }
      if (!upstream.ok || !upstream.body) {
        const detail = await upstream.text().catch(() => "");
        console.error("OpenAI API error", upstream.status, detail.slice(0, 500));
        return json({ error: "AI 服务暂时不可用，请稍后重试。" }, 502, headers);
      }

      const encoder = new TextEncoder();
      const stream = new ReadableStream({
        async start(controller) {
          const reader = upstream.body.getReader();
          const decoder = new TextDecoder();
          let buffer = "";
          let answer = "";
          let firstMs = null;
          let firstSent = false;
          let failed = false;
          const send = (value) => controller.enqueue(encoder.encode(JSON.stringify(value) + "\n"));

          async function handleEvent(raw) {
            const dataLines = raw.split(/\r?\n/)
              .filter((line) => line.startsWith("data:"))
              .map((line) => line.slice(5).trim());
            if (!dataLines.length) return;
            const data = dataLines.join("\n");
            if (data === "[DONE]") return;
            let event;
            try { event = JSON.parse(data); } catch { return; }

            if (event.type === "response.output_text.delta" && typeof event.delta === "string") {
              if (!firstSent) {
                const remaining = Math.max(0, session.delay_seconds * 1000 - (Date.now() - started));
                if (remaining) await sleep(remaining);
                firstMs = Date.now() - started;
                firstSent = true;
                send({ type: "first_token", server_ms: firstMs, assigned_delay_seconds: session.delay_seconds });
              } else {
                await sleep(40);
              }
              answer += event.delta;
              send({ type: "delta", delta: event.delta });
            } else if (event.type === "error" || event.type === "response.failed") {
              failed = true;
              send({ type: "error", message: "AI 生成过程中出现错误。" });
            }
          }

          try {
            while (true) {
              const { value, done } = await reader.read();
              if (done) break;
              buffer += decoder.decode(value, { stream: true });
              const events = buffer.split(/\r?\n\r?\n/);
              buffer = events.pop() || "";
              for (const event of events) await handleEvent(event);
            }
            if (buffer.trim()) await handleEvent(buffer);
            const totalMs = Date.now() - started;
            if (!answer.trim() || failed) {
              if (!answer.trim() && !failed) send({ type: "error", message: "模型未返回可显示文本，请重试。" });
            } else {
              await env.DB.prepare(
                `INSERT INTO experiment_chat_turns
                 (session_id, task_index, user_prompt, assistant_response, first_token_server_ms, total_server_ms, created_at)
                 VALUES (?, ?, ?, ?, ?, ?, ?)`
              ).bind(session.id, taskIndex, prompt, answer, firstMs, totalMs, new Date().toISOString()).run();
              send({ type: "done", server_total_ms: totalMs, first_token_server_ms: firstMs });
            }
            controller.close();
          } catch (error) {
            console.error("Streaming error", error);
            try { send({ type: "error", message: "连接中断，请重试。" }); controller.close(); } catch {}
          } finally {
            try { reader.releaseLock(); } catch {}
          }
        }
      });

      return new Response(stream, {
        headers: {
          ...headers,
          "Content-Type": "application/x-ndjson; charset=utf-8",
          "Cache-Control": "no-cache, no-transform"
        }
      });
    }

    if (route === "complete") {
      const session = await getSession(env, body);
      if (!session || session.status !== "started") {
        return json({ error: "实验会话无效或已提交。" }, 403, headers);
      }
      if (!body.survey || !Array.isArray(body.task_records) || body.task_records.length !== 3) {
        return json({ error: "问卷或任务记录不完整。" }, 400, headers);
      }
      const result = await env.DB.prepare(
        `UPDATE experiment_sessions
         SET survey_json = ?, task_records_json = ?, event_log_json = ?,
             completed_at = ?, status = 'completed'
         WHERE id = ? AND session_token = ? AND status = 'started'`
      ).bind(
        JSON.stringify(body.survey),
        JSON.stringify(body.task_records),
        JSON.stringify(Array.isArray(body.event_log) ? body.event_log : []),
        body.completed_at || new Date().toISOString(),
        session.id,
        session.session_token
      ).run();
      if (!result.meta || result.meta.changes !== 1) {
        return json({ error: "提交失败，请刷新后联系研究者。" }, 409, headers);
      }
      return json({ ok: true, session_id: session.id }, 200, headers);
    }

    return json({ error: "Unknown route" }, 404, headers);
  }
};
