# Antigravity `/automation` Prompt — 每日文献推荐

Schedule:
```text
CRON_TZ=Asia/Shanghai 31 8 * * *
```

Copy-paste the prompt below into `/automation`:

---

执行“每日文献推荐”工作流（直接以 `Yorks0n/literature-digest-rss` 仓库根目录作为工作区，配合同目录下的 `zotwatch-venv/` 和同级目录的 `../ZotWatch/`，不要硬编码 `/workspace` 路径）：

1. **准备环境（不打印任何密钥值）**
   - 切换到 `Yorks0n/literature-digest-rss` 仓库根目录，激活 `./zotwatch-venv/bin/activate`。
   - 确认环境变量 `ZOTERO_USER_ID`、`ZOTERO_API_KEY`、`CROSSREF_MAILTO` 以及 `GITHUB_TOKEN`（或 `GH_TOKEN`）已注入且非空；若使用本地 `.env`，仅静默加载，禁止打印或记录任何密钥。
   - 不启用 ZotWatch 内置的可选 AI sidecar（保持无 `zotwatch.yaml`，走旧版三 YAML 兼容模式）。

2. **运行增量画像与候选抓取**
   - 先设置 `HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1` 运行：
     `zotwatch profile --workspace . --verbose`
     （若因离线模式失败，取消这两个环境变量后重试一次。）
   - 再运行（**不要**加 `--full`）：
     `zotwatch watch --workspace . --rss --report --top 20 --verbose`
   - 日志保存到 `./logs/`。

3. **去重与人工/代理精选（最多 10 篇，可少选或为 0）**
   - 读取 `./data/delivered_digest_state.json`，剔除所有已推送过的 DOI 与链接。
   - 结合候选结果（优先 `data/cache/candidate_cache.json` 与 `watch` 产出的 Top 20），按以下兴趣优先级筛选最多 10 篇新论文：
     - **核心优先**：植物生物学、基因组/转录组、单细胞与扰动建模、生物信息学方法、作物胁迫与驯化、谱系与进化。
     - **跨领域补充**：人类/小鼠/非植物论文仅在方法特别突出且可迁移时入选，并在推荐理由开头标注“跨领域方法：”。
   - 若没有任何合适的新论文，直接结束并在聊天回复：`今天没有特别合适的新推荐`。

4. **补全缺失或过短摘要（严格基于真实元数据）**
   - 对摘要缺失或长度 `< 40` 字符的入选论文，运行：
     `python3 ./scripts/enrich_abstracts.py --doi <DOI1> <DOI2> ...`
   - 仅基于已验证的摘要与元数据撰写中文概括与推荐理由，**严禁编造论文内容、结论或指标**。

5. **备份并更新去重状态**
   - 按 `Asia/Shanghai` 当天日期 `YYYYMMDD`，先备份（本地备份不提交）：
     `cp ./data/delivered_digest_state.json ./data/delivered_digest_state.json.bak-YYYYMMDD`
   - 将本次入选论文的 URL 写入 `delivered_links`、归一化 DOI 写入 `delivered_dois`，追加 `history` 记录，并更新 `date` 为 `YYYY-MM-DD`。

6. **生成当日 HTML 卡片报告**
   - 写入 `./reports/digest-YYYYMMDD.html`，严格保持与历史期数一致的卡片结构：
     - `<!doctype html><html lang="zh-CN">`，`max-width:720px` 单栏样式
     - `<h1>文献精选 YYYY-MM-DD（N 篇）</h1>`
     - 每篇使用 `<section class="c">`，依次包含：
       - `<div class="t">序号. 英文原标题</div>`
       - `<div class="cn">中文标题</div>`
       - `<div class="v">期刊名</div>`
       - `<p>中文摘要/内容概括</p>`
       - `<p class="r">推荐理由：…</p>`
       - `<p><a href="https://doi.org/...">Home Page</a></p>`

7. **发布 RSS 并核验**
   - 运行：
     `python3 ./scripts/publish_digest_rss.py --workspace .`
   - **只能**发布到 `Yorks0n/literature-digest-rss` 的 `gh-pages` 分支，严禁推送到 `Yorks0n/zotwatch-feed`。
   - 核验 `https://yorks0n.github.io/literature-digest-rss/feed.xml`（若 CDN 延迟可核验 `raw.githubusercontent.com/Yorks0n/literature-digest-rss/gh-pages/feed.xml`）已包含当天 `urn:literature-digest:YYYY-MM-DD` 条目。

8. **持久化状态回写 `main` 分支**
   - 每天更新完 `data/delivered_digest_state.json` 和新增 `reports/digest-YYYYMMDD.html` 后，仅暂存这两个持久化路径，提交并推送回 `Yorks0n/literature-digest-rss` 的 `main` 分支（不要提交 `.env`、`.bak-*`、`data/profile.sqlite*`、`data/cache/`、`logs/` 或任何缓存文件）：
     `git add data/delivered_digest_state.json reports/digest-YYYYMMDD.html && git commit -m "Update daily digest state and report (YYYY-MM-DD)" && git push origin main`

9. **聊天消息输出规则**
   - 仅发送 **1–2 行简洁中文开场 + 公开 RSS 链接**（`https://yorks0n.github.io/literature-digest-rss/feed.xml`）。
   - **不要**在聊天中附带 HTML 文件或粘贴 10 篇论文正文。
