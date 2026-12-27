# 远程线上实验部署指南（Python + PostgreSQL）

## 最终架构

参与者浏览器 → GitHub Pages 静态网页 → HTTPS API（FastAPI）→ AI 模型服务商 API；实验数据保存到服务器 PostgreSQL。

你的 Windows 电脑不需要一直开机。服务器上线后，参与者只需访问实验网址。

## 一、准备一台云服务器

建议先选一台你能稳定管理、参与者能稳定访问的 Linux 云服务器（Ubuntu 22.04/24.04，建议至少 2 核 CPU、2–4 GB 内存）。数据库先与 API 放在同一台服务器的 Docker Compose 网络中，数据库端口不对公网开放。

如果参与者主要在中国大陆，优先评估中国大陆云厂商的合规部署要求（通常涉及域名备案、公安/网络安全要求及云厂商规定）；也可以比较香港等区域的访问质量，但大陆访问速度和稳定性需实测。不要在没有确认备案和服务商要求前直接公开招募。

## 二、准备域名和 HTTPS

1. 准备一个你可管理的域名，例如 `api.example.com`。
2. 将该域名的 DNS A 记录指向云服务器公网 IP。
3. 如果服务器位于中国大陆，按云厂商和监管要求完成 ICP 备案等手续后再对外提供服务。
4. 确保云服务器安全组开放 TCP 80、443；SSH 仅允许你自己的管理 IP。
5. HTTPS 由项目中的 Caddy 自动申请和续期证书。域名 DNS 必须正确指向服务器。

## 三、上传项目到服务器

在服务器安装 Docker Engine 和 Docker Compose Plugin。将 GitHub 仓库克隆到服务器：

```bash
git clone https://github.com/haotianzhu480/ai-waiting-experiment.git
cd ai-waiting-experiment
```

更新代码时进入目录执行 `git pull`。

## 四、配置服务器密钥

复制环境变量模板：

```bash
cp .env.example .env
```

编辑 `.env`，填写（数据库密码建议使用足够长的随机字母和数字组合，避免特殊字符导致连接字符串转义问题）：
- `API_DOMAIN`：你的 API 域名，例如 `api.example.com`
- `POSTGRES_PASSWORD`：自行生成的强随机数据库密码
- `LLM_API_KEY`：所选 AI 服务商的 API Key
- `LLM_BASE_URL`：服务商 OpenAI 兼容 API 根地址，默认 OpenAI 地址
- `LLM_MODEL`：固定模型名称
- `STUDY_ACCESS_CODE`：你自行设置的参与码
- `ALLOWED_ORIGINS`：`https://haotianzhu480.github.io`

API 服务使用支持 OpenAI Chat Completions 流式接口的服务商。若你选择国内模型服务商，按其官方文档填写 API 根地址和模型 ID；先做小规模验证，确认支持 `/chat/completions` 流式响应。不要把任何密钥提交到 GitHub 或发给 ChatGPT。

## 五、启动 API 和数据库

```bash
docker compose up -d --build
docker compose ps
docker compose logs -f api
```

Caddy 会在域名 DNS 正确、80/443 端口可访问时自动配置 HTTPS。检查：

```
https://你的API域名/health
```

正常应返回 `{"ok":true,"service":"ai-waiting-experiment"}`。

## 六、创建数据表

项目的 Docker Compose 已将 `backend/schema.sql` 挂载为 PostgreSQL 初始化脚本。**第一次启动、数据库卷为空时会自动建表**，无需手动执行。

如果数据库已经初始化过，而你后来修改了 schema，可手动执行：

```bash
docker compose exec -T db psql -U study -d ai_waiting < backend/schema.sql
```

注意：不要为了重新建表而随意删除 PostgreSQL 数据卷，否则会丢失实验数据。

## 七、连接 GitHub Pages 前端

1. 在 GitHub 仓库打开 `config.js`。
2. 将 `window.API_BASE = ""; ` 修改为你的 API 根地址，例如 `window.API_BASE = "https://api.example.com";`。
3. 提交修改，等待 GitHub Pages 自动部署。
4. 参与者网页仍为：`https://haotianzhu480.github.io/ai-waiting-experiment/`。

前端与 API 必须使用 HTTPS；CORS 的 `ALLOWED_ORIGINS` 必须与实际网页来源完全一致。

## 八、正式招募前必须做 pilot

至少使用研究者自己的测试参与码完成多轮完整测试：
1. 能成功开始并获得六种实验条件之一。
2. 分别测试 2、9、20 秒条件，记录服务器端首文本延迟和浏览器观察延迟。
3. 每个任务能多轮聊天；聊天记录写入数据库。
4. 三个任务完成后问卷提交成功。
5. 检查数据库中 sessions 状态为 completed，且 chat_turns 保存了所有轮次。
6. 测试手机浏览器、网络中断、重复提交和 AI 服务异常。
7. 备份数据库并验证能够恢复；设置 API 预算告警与速率限制。
8. 固定供应商、模型 ID、参数和实验版本，变更后重新 pilot。

## 预实验放行检查（python-postgres-1.1）

1. 使用独立预实验数据库。不要把测试会话和正式样本混用，现有分组算法会把已开始但未完成的会话也计入人数。切换数据库前先备份，在独立环境验证恢复。
2. 先发布后端。确认 /health 返回 ok，参与码留空时禁止启动。该检查不调用 AI。再配置前端 config.js 的 HTTPS 地址，核对线上返回值，验证错误参与码被拒绝。不要把参与码或模型密钥写入网页。
3. 用真实模型验证流式协议返回非空正文和 [DONE]。用电脑和手机从实际网络完成三项任务，检查 2、9、20 秒组的实际分布。若短延迟组频繁超时，先调整模型或研究方案。网页上不显示分组，分组仍可从网络响应中读取。
4. 测试中断、重试、后台标签页和重复提交。模型断流不算成功；如服务端已保存而浏览器未收到确认，重试可能额外产生一轮。刷新页面暂不能恢复会话。对照导出数据排查缺失、重复与脱落。
5. 正式招募前明确服务商、保存期限、退出和删除流程、研究者联系方式以及项目审批情况。确认预算、限流与并发容量。参与码不能替代限流。
6. 先按研究方案确定主要因变量、每组样本量、排除标准与停止规则，再收集正式样本。自动化测试只使用模拟模型，不能替代真实网络预实验。

## 导出分析数据

在服务器仓库根目录使用 bash。仅在数据库管理环境执行，网页没有公开下载入口。使用独立目录防止覆盖旧导出。

```bash
set -eu
umask 077
mkdir -p exports
out=$(mktemp -d exports/run.XXXXXXXX)
docker compose exec -T db psql -X -q -v ON_ERROR_STOP=1 -U study -d ai_waiting < backend/export_sessions.sql > "$out/sessions.csv"
docker compose exec -T db psql -X -q -v ON_ERROR_STOP=1 -U study -d ai_waiting < backend/export.sql > "$out/turns.csv"
wc -l "$out"/*.csv
```

- sessions.csv 每次会话一行，同一人重复开始会产生多个编号。先按版本、组别及 status 核对完成率。十道量表按原始 1–7 分保留，方向不同，避免直接加总。
- turns.csv 每条保存的回复一行，未产生回复的会话保留一行空白轮次。按 id 关联，turn_id 标识服务器记录。不能把重复出现的问卷当作独立样本。
- first_token_server_ms 是服务器开始处理到首文本发出的毫秒数。excess_ms 为实际值减目标值。mean_foreground_dom_ms 是前台首段正文写入页面的平均耗时，包含追问及可能未确认保存的尝试，不表示参与者看到或读完的时间。
- hidden 为写入首段正文时页面被隐藏的次数，unconfirmed 为未收到成功确认的次数。事件日志随问卷提交，未提交会话或旧版本的零值不能解释为未发生。
- 两种导出均省略会话令牌、对话正文和开放题原文。导出仍有研究编号和时间戳，须限制访问。两次查询的时间点不同，优先在暂停收集后导出。

## 数据查看与备份

进入 PostgreSQL 容器查询：
```bash
docker compose exec db psql -U study -d ai_waiting
```
常用查询：
```sql
SELECT condition, status, COUNT(*) FROM experiment_sessions GROUP BY condition, status;
SELECT * FROM experiment_sessions ORDER BY created_at DESC;
SELECT * FROM experiment_chat_turns ORDER BY created_at;
```
备份：
```bash
docker compose exec -T db pg_dump -U study ai_waiting > backup.sql
```
备份文件含研究数据，必须妥善保护，不要上传公开仓库。

## 重要研究与合规提醒

- 参与者对话会发送给你配置的 AI 服务商处理；知情同意中必须明确说明服务商、数据类别、处理目的和保存期限。
- 不收集姓名、电话、地址等不必要的身份信息。对话可能包含参与者主动输入的个人信息，需明确提醒不要输入。
- 正式招募前取得导师 / 学校 / 机构要求的伦理审批。
- 依据模型服务商政策确认研究用途、数据处理区域、日志保留和跨境传输要求。
- 服务器首文本延迟是服务器接收请求到发送首个文本增量的时间，不是严格的端到端用户感知延迟。
- 当前 delta 节流不是 tokenizer 级精确 25 tokens/s 控制。
- 当前分配策略为近似均衡随机，不是严格区组随机化。


### 请求保障与上线前的额度设置（1.4）

- 同一标签页进入实验时的重复请求不会重复分组。对话断线后使用「查回回复」检查同一个请求编号，已保存回复直接读回，正在生成则等待，失败后由参与者手动开启新尝试。不会后台自动重试模型。
- 默认每会话最多 30 次尝试、UTC 每日 1800 次、同时处理 12 次、每日开始 600 个会话。失败和超时仍占用尝试额度；这些是可调整的初始保护值，不代表 DeepSeek 的实际金额上限。正式招募前按预算和预测并发调整 `MAX_CHAT_ATTEMPTS_PER_SESSION`、`MAX_CHAT_ATTEMPTS_PER_DAY`、`MAX_CONCURRENT_CHATS`、`MAX_SESSIONS_PER_DAY`（本机可使用进程环境变量，线上使用 .env）。
- 新版本启动时会创建请求登记表，不覆盖旧记录。建议在升级前完成当前实验、从研究者后台下载数据库备份，并关闭服务后更新，再使用原快捷方式启动。旧版本未提交的标签页暂存不能跨版本继续。
- 本地研究者后台的调用额度是全局统计，质量 CSV 和 Excel 质量检查页遵循筛选。延迟偏差、页面隐藏和恢复记录是复核提示，不自动判定无效。客户端事件要到完成提交后才会写入正式数据库。
- 发布到 GitHub Pages 的静态演示仍不调用真实 AI，也不集中保存答卷。正式链接需要部署后端和数据库，并在真实招募前做中国大陆手机访问、弱网及并发预实验。

## 2.0 预实验部署

同一后端自动创建 waiting_pilot_sessions 和 waiting_pilot_trials。正式参与入口 /pilot/ 使用同一 config.js 和参与码。演示入口 /pilot/?demo=1 不连接后端。2.0 预设材料不调用外部模型，保留原版真实模型功能和数据库。正式招募之前必须先完成伦理说明、任务与时长预试、数据处理及功效分析。

## 3.0 真实多轮对话

模型与1.4共用后台环境变量、限流及密钥。新版路由 /conversation/*，公开页面 /conversation/，不配置正式 API 地址时仅可用 /conversation/?demo=1 不联网模拟演示。真实模型的首段时间可能超过设定时长，须进行大陆网络真实设备预试并在分析中标记。
