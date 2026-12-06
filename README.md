# AI 等待体验研究｜Cloudflare D1 版

当前网页继续由 GitHub Pages 托管，后端改为 Cloudflare Workers + D1，不再依赖 Supabase。

## 实验设计
- 2 × 3 被试间设计：Creation / Advice × 首 Token 延迟 2 / 9 / 20 秒。
- 每位参与者由服务端按六个条件的当前人数最少原则分配，在同一任务类型下完成三个任务。
- 首 Token 延迟从 Worker 收到请求时开始计时；模型提前生成时缓冲至目标延迟，模型更慢时按实际到达时间发送。
- 每轮 prompt、AI 回复及服务端首 Token / 总耗时写入 D1；完成后保存任务答案、问卷与事件日志。
- OpenAI API Key 仅存于 Worker Secret，不进入网页或 GitHub。

## 文件
- `index.html`：参与者网页
- `cloudflare/worker.js`：Cloudflare Worker API
- `cloudflare/schema.sql`：D1 数据库结构
- `DEPLOY_GUIDE_中文.md`：Cloudflare 部署步骤
- `RESEARCH_CHECKLIST.md`：正式研究前检查清单

## 部署概览
1. 在 Cloudflare 创建一个 D1 数据库，并执行 `cloudflare/schema.sql`。
2. 创建 Worker，将 `cloudflare/worker.js` 内容部署为 Worker。
3. 在 Worker 中添加 D1 binding：变量名必须为 `DB`，指向刚创建的数据库。
4. 添加变量 / Secrets：`OPENAI_API_KEY`、`OPENAI_MODEL`、`STUDY_ACCESS_CODE`、`ALLOWED_ORIGIN`。
5. 复制 Worker 的 `workers.dev` URL，将其填入 `index.html` 的 `YOUR_CLOUDFLARE_WORKER_URL`。
6. 提交 GitHub，等待 GitHub Pages 自动更新。

## 研究方法与限制
- 服务端延迟是 Worker 收到聊天请求到首个文本增量发出的时间，不等于点击到浏览器显示的端到端时间；网络和渲染会增加少量延迟。
- OpenAI Responses API 的文本 delta 不保证对应单个 tokenizer token；当前约 40ms 的 delta 间隔不等同于严格 tokenizer 级速率控制。
- 随机化采用从当前样本量最少的条件中随机选择，属于近似均衡分配，不是严格区组随机化。
- 正式收数前必须完成导师 / 伦理审批、知情同意、数据保留计划、预算与速率限制；告知参与者对话文本会发送给 OpenAI API 处理。
- 正式使用前须核对 OpenAI 当前可用模型，并用小规模 pilot 验证完整流程。模型变更后重新 pilot 并记录。
- 目前 Worker 端未提供研究者登录后台；研究者可在 Cloudflare D1 Console 查询和导出数据。不要公开数据库管理凭据。

## 数据表
- `experiment_sessions`：实验条件、最终答案、问卷、事件日志及完成状态
- `experiment_chat_turns`：每轮 prompt、AI 回复、首 Token 与总耗时
