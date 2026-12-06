# AI 等待体验研究｜远程线上实验版

本项目采用 **GitHub Pages 前端 + Python FastAPI 后端 + PostgreSQL 数据库**。不再要求使用 Supabase 或 Cloudflare。

## 实验设计
- 2 × 3 被试间设计：Creation / Advice × 首个文本增量延迟 2 / 9 / 20 秒。
- 每位参与者由服务器按六个条件的当前人数最少原则分配，在同一任务类型下完成三个任务。
- 服务端从收到聊天请求开始计时；模型提前生成时缓冲至目标延迟，模型更慢时按实际首个文本增量时间发送。
- 每轮 prompt、AI 回复、服务端首文本时间和总耗时保存到 PostgreSQL；完成后保存任务答案、问卷和事件日志。
- LLM API 密钥只保存在服务器环境变量，不进入网页或 GitHub。

## 目录
- `index.html`：参与者实验网页
- `config.js`：研究者配置后端 HTTPS API 地址
- `backend/main.py`：FastAPI 接口
- `backend/schema.sql`：PostgreSQL 数据表
- `backend/requirements.txt`：Python 依赖
- `backend/Dockerfile`：后端容器构建文件
- `docker-compose.yml`：后端与 PostgreSQL 部署
- `Caddyfile`：HTTPS 反向代理配置
- `DEPLOY_GUIDE_中文.md`：部署步骤

## 重要配置
服务器需要配置：
- `DATABASE_URL`：PostgreSQL 连接字符串
- `LLM_API_KEY`：所选模型服务商 API 密钥
- `LLM_BASE_URL`：兼容 OpenAI Chat Completions 的 API 根地址，默认 `https://api.openai.com/v1`
- `LLM_MODEL`：固定模型名称
- `STUDY_ACCESS_CODE`：参与码
- `ALLOWED_ORIGINS`：允许访问 API 的前端来源

可使用支持 OpenAI 兼容 Chat Completions 接口的模型服务商。正式研究必须固定供应商、模型名称和关键参数；不要在实验中途随意切换模型。

## 方法学限制
- 当前条件分配为近似均衡随机分配，不是严格区组随机化；并发分配使用 PostgreSQL advisory lock 避免明显竞争。
- 首文本延迟以服务器收到请求到首个文本 delta 发出为准，不等同于参与者点击到浏览器显示的端到端延迟。
- 流式 delta 不保证对应单个 tokenizer token；当前后续 delta 约 40ms 节流，不等于严格 tokenizer 级 25 tokens/s。
- 前端记录浏览器观察到首文本时间；服务器记录其自身时间。两种时间口径应分开分析。
- 当前没有研究者管理后台；可通过数据库管理工具导出数据。正式上线前应限制数据库网络访问、配置备份和访问权限。
- 正式招募前完成导师 / 机构伦理审批、知情同意、数据保留计划、预算和速率限制，并开展 pilot。

## 本地开发
1. 安装 Python 3.12 和 PostgreSQL。
2. 在 PostgreSQL 创建数据库并执行 `backend/schema.sql`。
3. 设置环境变量后运行：
   `pip install -r backend/requirements.txt`
   `uvicorn backend.main:app --host 127.0.0.1 --port 8000`
4. 在 `config.js` 设置本地 API 地址（仅本机测试时可用）。
