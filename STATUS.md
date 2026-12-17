# STATUS — scix-session-notes

## 目标

开发并发布「玻尔对话归档」Skill（云端/规范名 `scix-session-notes`）：从玻尔（Bohrium / SciX）本地对话数据库只读导出会话，整理成 Markdown 归档 / 实验记录或笔记；本地安装到玻尔 Skill 扫描根、开源到 GitHub、并发布到玻尔云端 Skill 平台。

## 当前状态（2026-12-18）

- **数据探测**：只读复制 `~/.bohrium` 下 `brain.db`、`conversations.sqlite3`（含 `-wal`/`-shm`）到项目 `_scratch/db-snapshot/` 后探测；结构笔记见 `references/schema-notes.md`（只记表/列/关系，无真实内容）。
- **核心 CLI**：`scripts/session_notes.py`（仅标准库）。支持 `--db`（自动发现 `~/.bohrium`）、`--out-dir`、`--since`、`--limit`、`--session-id`、`--with-tools`、`--include-context`、`--json`；导出每个会话一份 Markdown + `index.md`；原库只复制快照不打开；空会话/缺表/缺列/异常 JSON/未知事件/孤立工具调用有兜底；退出码 0/1/2/3。
- **测试**：`tests/test_session_notes.py` 29 项 unittest 全绿（合成 SQLite fixture，多会话、中文、空会话、坏 JSON、缺列/minimal schema、WAL 未 checkpoint、原库字节与 mtime 不变、筛选参数、退出码与子进程 `--help`）。
- **真实只读冒烟**（结果统计在 `output/real-smoke.json`，真实导出只在 `_scratch/`）：
  - 从快照导出退出码 0：会话 6、用户消息 15、助手消息 24、工具调用 155、事件 1165、跳过 797、异常 0；6 个会话均有 provider/model；输出 6 个会话文件 + `index.md`，frontmatter 完整，155 条工具行齐全。
  - 自动发现路径（不传 `--db`）退出码 0；`--limit 1/2`、`--with-tools` 冒烟退出码 0。
  - 原库 `brain.db` / `conversations.sqlite3` / `-wal` 指纹（大小 + mtime_ns）运行前后一致（`original_untouched: true`）。
- **体检**（scix-skill-lint）：项目目录 error 0 / warn 3（`.git/`、`_scratch/`、`output/` 目录本身属于 CLOUD003，本地项目结构必需；干净暂存目录单独体检为 error 0 / warn 0 / info 1）/ info 1（发现 tests）；报告 `output/lint-project/` 与 `output/lint-staging/`。
- **本地安装**：`~/.bohrium/skills/scix-session-notes/`，仅 `SKILL.md`、`scripts/session_notes.py`、`scripts/README.md`、`references/schema-notes.md`，逐文件 sha256 与工作副本一致；`.bohrium/skills` 下其他目录未动。
- **GitHub**：公开仓库 `https://github.com/shen1950/scix-session-notes`（`main` 分支，MIT）。用系统凭据管理器里的 GitHub 凭据经 API 创建仓库（`shen1950` 身份，返回 201），走 SSH（`git@github.com:shen1950/scix-session-notes.git`）推送；token 未打印、未落盘。
- **玻尔云发布**（ZIP 链路，回执在 `output/publish-logs/`，汇总 `output/publish-summary.json`）：
  - 查重：`bohr skills list` 765 项无同名/近似；`search session-notes` 结果 0。
  - `preflight` 无冲突 → `commit --action create --yes` → **skillId 2579**（draftRevision 1）。
  - `publish-check`：`publishable=true`，fileCount 6，totalSizeBytes 98009。
  - `draft publish --expected-revision 1 --yes` → **versionId `skillver_aBlHs0eM6VLGbsajJzxhFc1d`**，label `1.0.0`，publishedAt `2026-12-17T18:20:59.762Z`。
  - `visibility private` 回执 ok → `visibility public` 回执 ok；`detail`：`currentPublishedVersionId` 一致、`certified=false`、`scixVisible=false`；`versions list` 1 条。
  - 上云暂存包含 `SKILL.md`、`README.md`、`LICENSE`、`scripts/`（2 文件）、`references/schema-notes.md`、`tests/test_session_notes.py`；ZIP 31,963 字节。未运行任何浏览器。

## 验证记录

- 单元测试：`py -3 -B -m unittest discover -s tests` → 29 tests OK。
- 真实只读冒烟：`output/real-smoke.json`（`exit_code: 0`；6 会话 / 15 用户 / 24 助手 / 155 工具调用 / 1165 事件 / 0 异常；frontmatter 完整；155 条工具行；`original_untouched: true`；自动发现与 `--limit`/`--with-tools` 冒烟均 exit 0）。
- 体检：项目目录 `output/lint-project/` → error 0 / warn 3（`.git/`、`_scratch/`、`output/`）/ info 1；上云暂存 `output/lint-staging/` → error 0 / warn 0 / info 1。
- 本机安装：`~/.bohrium/skills/scix-session-notes/` 仅 4 个文件，sha256 全部 MATCH。

## 待用户事项

- 云端 `certified=false`、`scixVisible=false`：CLI 未发现单独的送审/认证/科学空间展示子命令；`visibility public` 已生效，如需在 agent.bohrium.com/skills 公开列表展示或认证，请登录网页端确认或手动开启。
- 真实导出目录 `_scratch/real-export/`（以及 `_scratch/db-snapshot/`）含真实会话内容，仅本机保留、已被 `.gitignore` 排除；不要提交或外发，不想要时可整目录删除。
- 本轮未改动 `~/.bohrium/skills/` 下其他 Skill 目录，也未触碰 `~/.bohrium` 其他文件。

## 已知坑

- `brain.db.events.data` 存的是 JSON **信封** `{type, seq, time, data, ...}`，载荷在 `data` 字段内，需拆两层。
- `conversations.sqlite3` 的 WAL 里可能有尚未 checkpoint 的标题/行；只读 URI 打开 WAL 库可能读不到或失败，必须先连同 `-wal` 复制快照再开副本。
- 真实用户消息在 `user/message`（`source.kind=user`）与 `agent/inbox/spliced` 中各有一份（同 id），只读前者避免重复；注入型 `user/message`（runtime-context / skill-catalog / agent-instructions / skill-invocation）默认不导出。
- 助手消息里 `reasoning` / `tool-call` 块不带用户可见正文；默认只导出 `text` 块，工具调用由 `tool/call` + `tool/result`（按 `callId`/`toolCallId` 配对）在 `--with-tools` 时输出摘要。
- 5 条 `cloud-brain` 会话没有 `current_session_id`，本地无消息内容，不会出现在导出中。
- `conversations` 表没有 `updated_at`，更新时间用 `activity_at`；时间均为毫秒 epoch。
- `scix-skill-lint` 对项目根存在 `.git`/`_scratch`/`output` 会报 CLOUD003 warn；上云 ZIP 只从干净暂存目录（SKILL.md + scripts + references）打包即可避开。
