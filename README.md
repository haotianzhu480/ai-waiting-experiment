# AI 等待体验研究

[在线演示（不保存作答）](https://haotianzhu480.github.io/ai-waiting-experiment/demo/) · [正式实验入口](https://haotianzhu480.github.io/ai-waiting-experiment/)

一个用于真实 AI 等待体验研究的项目，包含公开演示、本机预实验和待部署的线上正式实验。GitHub 是唯一的源码版本来源。

## 三种使用方式

| 方式 | 模型 | 数据 | 入口 |
|---|---|---|---|
| 在线演示 | 固定回复 | 不上传、不保存作答 | /demo/ |
| 本机预实验 | 固定回复或 DeepSeek | 本机独立 SQLite | setup.cmd 或 start.cmd |
| 正式实验 | 配置的 AI API | PostgreSQL | 根网页；需配置 HTTPS API |

详见 [本机使用说明](LOCAL.md) 和 [远程部署指南](DEPLOY_GUIDE_中文.md)。

## 源码组织

- study-content.json — 两类任务和十项量表的唯一编辑入口。修改后运行 node scripts/study-content.cjs，并检查后端 SCALES 一致性。
- index.html、demo/index.html — 正式/本机参与者网页以及在线演示网页。
- config.js — 公开的后端 HTTPS 入口，只放地址，不放密钥。
- backend/main.py、schema.sql — 服务端实验规则、流式回复、数据保存和建表逻辑。
- local.py、desktop.pyw、desktop_support.py、admin.html — 本机运行和研究者工具。
- setup.cmd、start.cmd — Windows 启动脚本。
- scripts/build-pages.cjs — 只打包公开网页，排除本机后台、数据库、测试和密钥文件。
- tests/ — 自动化测试。
- .github/workflows/ — GitHub Actions 测试和发布。

## 版本管理

开发分支提交改动，经自动化测试和合并后进入 main。GitHub Pages 从 main 的公开构建产物发布，固定的 /demo/ 地址继续使用。
本机已安装的文件是部署副本。不要直接在本机数据目录内提交 Git。更新程序时要保留 .local-study/、.runtime/、.venv/ 以及现有桌面图标所在目录；本机数据不得提交到公开仓库。

## 技术状态与限制

线上 API 地址尚未配置。本机支持同一标签页刷新后恢复已确认进度和表单，临时进度仅在会话存储内，提交或主动退出时清除。若浏览器清除标签页数据，未提交的内容无法恢复；数据库中已确认保存的对话仍在。未确认请求不会自动重发，手动重试时可能产生额外记录，需要分析时核对。
正式研究仍需核实真实模型和浏览器计时、数据保留期限与伦理安排、预算限流、备份恢复及网络设备兼容性。

保留原 2 × 3 设计（两类任务 × 2/9/20 秒），每次完成三个任务。首文本服务端计时并非用户实际阅读时间，后续分段延迟不等于精确 tokenizer 速度。同一人重新开始可能产生不同会话，完成率需要按版本与条件统计。
