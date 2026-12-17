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
- **体检**（scix-skill-lint）：项目目录 error 0 / warn 2（`_scratch/`、`output/` 目录本身属于 CLOUD003，本地项目结构必需）/ info 1（发现 tests）；报告 `output/lint-project/`。上云暂存包体检见 `output/lint-staging/`。
- **本地安装**：`~/.bohrium/skills/scix-session-notes/`，仅 `SKILL.md`、`scripts/session_notes.py`、`scripts/README.md`、`references/schema-notes.md`，逐文件 sha256 与工作副本一致；`.bohrium/skills` 下其他目录未动。
- **GitHub**：待推送/完成后更新。
- **玻尔云发布**：待执行/完成后更新。

## 待用户事项

- 玻尔云端发布可见性/审核结果待执行后补充；若需用户本人在网页端操作（如科学空间展示开关），记录在此。
- 真实导出目录 `_scratch/real-export/` 含真实会话内容，仅本机保留，勿提交或外发；不想要时可整目录删除。

## 已知坑

- `brain.db.events.data` 存的是 JSON **信封** `{type, seq, time, data, ...}`，载荷在 `data` 字段内，需拆两层。
- `conversations.sqlite3` 的 WAL 里可能有尚未 checkpoint 的标题/行；只读 URI 打开 WAL 库可能读不到或失败，必须先连同 `-wal` 复制快照再开副本。
- 真实用户消息在 `user/message`（`source.kind=user`）与 `agent/inbox/spliced` 中各有一份（同 id），只读前者避免重复；注入型 `user/message`（runtime-context / skill-catalog / agent-instructions / skill-invocation）默认不导出。
- 助手消息里 `reasoning` / `tool-call` 块不带用户可见正文；默认只导出 `text` 块，工具调用由 `tool/call` + `tool/result`（按 `callId`/`toolCallId` 配对）在 `--with-tools` 时输出摘要。
- 5 条 `cloud-brain` 会话没有 `current_session_id`，本地无消息内容，不会出现在导出中。
- `conversations` 表没有 `updated_at`，更新时间用 `activity_at`；时间均为毫秒 epoch。
- `scix-skill-lint` 对项目根存在 `.git`/`_scratch`/`output` 会报 CLOUD003 warn；上云 ZIP 只从干净暂存目录（SKILL.md + scripts + references）打包即可避开。
