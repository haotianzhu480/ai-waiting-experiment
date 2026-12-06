# 部署指南（Cloudflare Workers + D1）

本项目网页仍在 GitHub Pages，后端改用 Cloudflare。无需 Supabase。

## 1. 创建 Cloudflare 账号
打开 https://dash.cloudflare.com/ 并注册 / 登录。进入 Dashboard。

## 2. 创建 D1 数据库
1. 左侧进入 **Workers & Pages**，找到 **D1 SQL Database**（也可能位于 Storage & databases → D1）。
2. 点击 Create database，名称填写 `ai-waiting-experiment`。
3. 打开新数据库的 Console / Query 页面。
4. 将仓库文件 `cloudflare/schema.sql` 的全部内容复制进去并执行。
5. 确认出现两张表：`experiment_sessions` 和 `experiment_chat_turns`。

## 3. 创建 Worker
1. 进入 **Workers & Pages** → **Create** → **Worker**。
2. 名称可填写 `ai-waiting-experiment-api`，创建并部署。
3. 打开 Worker，进入 **Edit code**。
4. 将仓库中的 `cloudflare/worker.js` 全部内容复制，替换编辑器里的示例代码。
5. 点击 Deploy。
6. 记下 Worker URL，通常形如 `https://ai-waiting-experiment-api.<你的子域>.workers.dev`。

## 4. 绑定 D1 数据库
1. 打开 Worker → **Settings** → **Bindings**。
2. Add binding，选择 **D1 database**。
3. Variable name 必须填写 `DB`。
4. Database 选择刚才创建的 `ai-waiting-experiment`。
5. 保存，并重新 Deploy（如果页面要求）。

## 5. 配置 Worker 变量和密钥
在 Worker → **Settings** → **Variables and Secrets** 添加：

| 名称 | 类型 | 内容 |
|---|---|---|
| `OPENAI_API_KEY` | Secret | 你自己的 OpenAI API Key |
| `OPENAI_MODEL` | Text | 你的 OpenAI API 项目当前可用的模型名称 |
| `STUDY_ACCESS_CODE` | Secret | 你自行设置的实验参与码 |
| `ALLOWED_ORIGIN` | Text | `https://haotianzhu480.github.io` |

保存后重新 Deploy。不要把 OpenAI API Key 或参与码发给 ChatGPT、写进 GitHub 或放进网页代码。

## 6. 连接 GitHub Pages 网页
1. 在 GitHub 打开仓库 `haotianzhu480/ai-waiting-experiment`。
2. 打开 `index.html`，找到：
   `const API_BASE="YOUR_CLOUDFLARE_WORKER_URL";`
3. 将占位内容替换为完整 Worker URL，例如 `https://你的Worker地址.workers.dev`（不要在末尾加路径）。
4. 保存并提交修改。GitHub Pages 会自动重新部署。
5. 网页地址仍是：https://haotianzhu480.github.io/ai-waiting-experiment/

## 7. 上线前验收（必须完成）
使用研究者自己的测试参与码完成一轮完整测试：
1. 网页能开始实验并分配六个条件之一。
2. AI 返回真实生成内容，且首 Token 延迟接近分配的 2 / 9 / 20 秒条件（注意服务端计时口径）。
3. 同一任务可以多轮对话。
4. 三个任务都能完成，问卷能提交。
5. D1 的 `experiment_sessions` 出现 `completed` 记录。
6. D1 的 `experiment_chat_turns` 保存每轮 prompt 和回复。
7. 导出并检查测试数据，再按预先制定的规则标记或清理测试记录。
8. 检查模型可用性、API 预算、速率限制和错误日志。

## 安全与研究注意事项
- 不要把 API Key、Cloudflare API Token 或数据库凭据发到聊天或提交到 GitHub。
- 参与者对话会发送到 OpenAI API；知情同意应明确说明。
- 不要收集姓名、电话、地址等直接身份信息。
- 正式招募前完成导师 / 机构伦理审批和小规模 pilot。
- 当前分组是按最少人数条件随机分配的近似均衡方案，不是严格区组随机化。
- 首 Token 计时从 Worker 收到请求开始，不等于参与者点击到屏幕显示的端到端时间。
- 当前 delta 节流不是 tokenizer 级的严格 25 tokens/s 控制。
