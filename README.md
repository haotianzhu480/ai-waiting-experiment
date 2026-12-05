# AI 等待体验研究｜真实 AI 在线实验版（v2.0）

## 版本说明
此版本把预设回复升级为真实 OpenAI API 流式回复，并将实验分组和数据保存放到 Supabase 服务器端。

### 研究设计
- 2 × 3 被试间设计：Creation / Advice × 首 Token 延迟 2 / 9 / 20 秒。
- 每名参与者由服务器分配到六个条件之一，在同一任务类型下完成三个情境任务。
- 首 Token 延迟：从 Edge Function 收到聊天请求开始计时；若模型首个文本增量提前到达，则缓冲至目标时间再发送；若模型更慢，则按实际到达时间发送。
- 每次对话轮次写入 `experiment_chat_turns`；完成实验后将任务最终答案、问卷、客户端事件日志写入 `experiment_sessions`。
- API Key 仅保存在 Supabase Edge Function Secrets 中，不放在浏览器代码里。

### 目录
- `index.html`：参与者网页
- `supabase_setup.sql`：数据库表与权限
- `supabase/config.toml`：Edge Function 配置
- `supabase/functions/experiment-api/index.ts`：开始实验、真实 AI 流式对话、完成提交
- `DEPLOY_GUIDE_中文.md`：部署步骤
- `RESEARCH_CHECKLIST.md`：正式研究前核对事项

## 部署概览
1. 创建 Supabase 项目并在 SQL Editor 执行 `supabase_setup.sql`。
2. 将网页中的 Supabase URL 与 publishable/anon key 替换为项目值。
3. 在 Supabase Edge Function Secrets 中设置 `OPENAI_API_KEY`、`OPENAI_MODEL` 和 `STUDY_ACCESS_CODE`。
4. 部署 `experiment-api` Edge Function。
5. 在 GitHub 仓库 Settings → Pages 中选择 main 分支和根目录发布网页。

## 研究方法与限制
- 延迟口径是服务端收到请求到首个文本增量发送，不等于点击到浏览器显示的端到端时间；网络和浏览器渲染会增加少量延迟。
- OpenAI Responses API 的文本 delta 不保证对应单个 tokenizer token；当前实现不等同于严格 tokenizer 级的 25 tokens/s 限速。
- 当前模型默认配置需在正式收数前确认仍可调用；模型变更需重新 pilot 并记录。
- 随机化采用从当前样本量最少的条件中随机选择，属于近似均衡分配，不是严格区组随机化。
- 正式使用前应完成导师/伦理审批、知情同意、数据保留计划、预算与速率限制；告知参与者对话内容会传给 OpenAI API 处理。
- 公开参与者网页不得包含 Supabase service role key 或 OpenAI API Key。

## 数据导出
Supabase Dashboard → Table Editor：
- `experiment_sessions`：条件、任务最终答案、问卷、事件日志
- `experiment_chat_turns`：每轮 prompt、AI 回复、首 Token 与总耗时
