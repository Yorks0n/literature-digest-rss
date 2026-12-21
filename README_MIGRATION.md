# 迁移指南：Google Antigravity Remote Agents

本压缩包已移除所有密钥，可直接用于 [Google Antigravity Remote Agents](https://antigravity.google/docs/remote-agents/)。

## 压缩包内容
- `zotwatch-workspace/config/{zotero.yaml,sources.yaml,scoring.yaml}`：默认三 YAML 兼容配置（无 `zotwatch.yaml`，可选 AI 关闭）
- `zotwatch-workspace/scripts/{enrich_abstracts.py,publish_digest_rss.py}`：摘要补全与 RSS 发布脚本（已锁定只允许推送 `Yorks0n/literature-digest-rss` 的 `gh-pages`）
- `zotwatch-workspace/data/delivered_digest_state.json`：已重建的 571 条唯一 DOI/链接去重状态
- `zotwatch-workspace/reports/digest-*.html`：已恢复的 60 期历史报告（`2026-10-19` ～ `2026-12-18`）
- `zotwatch-workspace/.env.example`：仅含占位变量名
- `setup.sh`：自动建 venv、可编辑安装 `ZotWatch`、预下载 `all-MiniLM-L6-v2` 并校验配置
- `AUTOMATION_PROMPT.md`：可直接粘贴到 `/automation` 的每日执行提示词

## 部署步骤
1. **轮换旧密钥（重要）**：在 Zotero 与 GitHub 后台吊销之前在对话中出现过的旧 API Key / Token，重新生成新凭据（GitHub Fine-grained PAT 仅需授予 `Yorks0n/literature-digest-rss` 的 `Contents: Read and write`）。
2. **连接仓库**：在 Antigravity 中通过 GitHub OAuth 关联 `Yorks0n/ZotWatch`（引擎）和 `Yorks0n/literature-digest-rss`（公开 RSS 目标仓库）。
3. **持久化工作区**：解压本包，建议将 `zotwatch-workspace/`（务必加入 `.gitignore` 排除 `.env`、`logs/`、`*.bak-*`）推送到你的一个**私有 Git 仓库**并挂载到 Remote Agent，避免定时任务每次丢失新增的去重状态和历史报告。
4. **运行初始化**：执行 `bash setup.sh` 安装依赖并缓存 `all-MiniLM-L6-v2`。
5. **配置环境变量**：在 Remote Agent 的 **Project Settings → Environment / Network secrets** 中填入新轮换的 4 个变量：
   - `ZOTERO_USER_ID`
   - `ZOTERO_API_KEY`
   - `CROSSREF_MAILTO`
   - `GITHUB_TOKEN`
6. **配置定时任务并先试跑一次**：
   - 在 `/automation` 中设置：`CRON_TZ=Asia/Shanghai 31 8 * * *`
   - 粘贴 `AUTOMATION_PROMPT.md` 正文。
   - **首次先手动触发一次测试运行**，确认 `profile`、`watch`、网络/仓库写入权限均已授予，且 `https://yorks0n.github.io/literature-digest-rss/feed.xml` 正常更新。

## 常见问题
- 若 `setup.sh` 提示缺少 `python3-venv`，先执行 `sudo apt-get update && sudo apt-get install -y python3-venv`。
- `publish_digest_rss.py` 已内置防误推保护，若目标仓库不是 `Yorks0n/literature-digest-rss` 会直接报错退出。
