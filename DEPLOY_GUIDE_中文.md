# 公开部署指南（中文）

## A. 先准备账号与密钥
你需要：
- GitHub 账号（用于公开网页托管）
- Supabase 账号（数据库 + 服务器函数）
- OpenAI API 平台账号与 API Key（API 费用与 ChatGPT 订阅分开）

**安全规则：**
- OpenAI API Key 只能放 Supabase Edge Function Secrets。
- `service_role` / secret key 只能放 Supabase 服务端。
- 网页 `index.html` 只允许放 Supabase Project URL 与 publishable/anon public key。
- GitHub 仓库可以公开；不要上传 `.env`、API Key、数据库密码或 service role key。

## B. Supabase 配置
1. 创建 Supabase 项目，记录 Project Reference（项目 ID）。
2. SQL Editor → New query，复制并运行项目中的 `supabase_setup.sql`。
3. 打开 Project Settings → API / Connect，复制 Project URL 和 publishable key（旧项目可用 anon public key）。
4. 编辑 `index.html`，替换：
   - `YOUR_SUPABASE_PROJECT_URL`
   - `YOUR_SUPABASE_PUBLISHABLE_OR_ANON_KEY`
5. 设置 Edge Function Secrets（Dashboard → Edge Functions → Secrets，或 CLI）：
   - `OPENAI_API_KEY`：OpenAI API Key
   - `OPENAI_MODEL`：`gpt-4o`
   - `STUDY_ACCESS_CODE`：你自行设置的一段参与码
   Supabase 运行环境通常会自动注入 `SUPABASE_URL` 与 `SUPABASE_SERVICE_ROLE_KEY`。若项目运行环境没有注入，请仅在服务端 Secrets 中配置。
6. 部署 Edge Function：
   ```bash
   npm install supabase --save-dev
   npx supabase login
   npx supabase link --project-ref 你的项目ID
   npx supabase secrets set OPENAI_API_KEY=你的密钥 OPENAI_MODEL=gpt-4o STUDY_ACCESS_CODE=你的参与码
   npx supabase functions deploy experiment-api --no-verify-jwt
   ```
   若你不熟悉命令行，也可以用 Supabase Dashboard 的 Edge Functions 部署方式，但要确保 `config.toml` 的 `verify_jwt=false` 设置生效。

## C. GitHub Pages 发布
1. 仓库 Settings → Pages。
2. Build and deployment 选择 `Deploy from a branch`。
3. Branch 选择 `main`，文件夹选择 `/(root)`，点击 Save。
4. 等待 GitHub Pages 显示绿色部署状态，打开生成的网址。
5. 使用无痕窗口测试；参与者不需要登录 GitHub。

## D. 上线验收
用你自己作为测试参与者，输入参与码并走完整流程：
1. 能成功开始，并显示某个实验条件。
2. 发送提示词后，AI 返回的是实时生成内容，而非预设文本。
3. 对话可以多轮继续。
4. 三个任务均可完成，问卷可以提交。
5. Supabase 的 `experiment_sessions` 有 completed 记录。
6. Supabase 的 `experiment_chat_turns` 有 prompt 和真实回复。
7. 通过数据库时间戳检查实际首 Token 延迟。
8. 删除测试数据前先导出备份，并在正式样本开始前清理测试记录或标记测试批次。

## E. 常见问题
- **显示“AI 服务暂时不可用”**：检查 OpenAI API Key、API 余额/额度、模型名称和 Edge Function Logs。
- **无法开始实验**：检查网页中的 Supabase URL/key、参与码是否一致、Edge Function 是否部署成功。
- **浏览器 CORS 错误**：确认请求访问的是正确 Supabase 项目，并检查 Edge Function CORS 头。
- **数据库没有记录**：检查 `experiment_sessions` 和 `experiment_chat_turns` 是否建表成功，以及 Edge Function 是否有服务端写入权限。
- **模型不支持 gpt-4o**：确认 OpenAI API 项目模型访问权限；如改模型，请先重新 pilot，并记录模型版本。

**模型时间提醒：** OpenAI 当前模型目录已将 GPT-4o 标记为 Deprecated，并公布 2027-01-14 的关闭日期。如果正式收集在该日期之后，需换成当时仍可用的模型并重新 pilot。
