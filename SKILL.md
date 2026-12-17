---
name: scix-session-notes
description: "从玻尔（Bohrium / SciX）本地对话数据库只读导出会话并整理成 Markdown 归档、实验记录或笔记：当用户说「导出玻尔对话」「把玻尔会话整理成 Markdown」「备份玻尔聊天记录」「导出实验记录」「scix 会话归档」时使用。不用于修改或删除玻尔数据库、恢复被删会话、导出其他 Agent 的会话，也不用于联网同步或云端发布。"
---

# 玻尔对话归档（scix-session-notes）

把玻尔（Bohrium / SciX）桌面客户端留在本机的会话导出为可读的 Markdown：每个会话一份文件（标题、时间、模型等元信息 + 按顺序的用户/助手消息 + 可选工具调用摘要），另生成 `index.md` 索引。全程只读原库。

## 何时使用 / 不适用

- **使用**：用户想把玻尔里的对话/实验过程留档、导出成 Markdown 笔记、备份聊天记录、按时间或会话筛选导出一批会话。
- **不适用**：改库、删会话、恢复被删对话；导出 Qoder/Claude/Codex 等其他 Agent 的会话；联网同步、上传云端或发布。

## 工作流

1. **定位数据库**：默认自动发现 `~/.bohrium/brain.db`（同目录 `conversations.sqlite3` 自动作为元数据补充）；可用 `--db` 指定 `brain.db` 或它所在目录。
2. **只读快照导出**：运行 `scripts/session_notes.py`。脚本先把 `brain.db` 与 `conversations.sqlite3`（连同 `-wal` / `-shm`）复制到临时目录再读取，导出完清理临时副本；**不会以任何模式打开原库**。
3. **先看索引**：把 `--out-dir` 指到私有目录（默认 `./session-notes`），打开生成的 `index.md` 确认会话数量与文件名，再按需查看各会话 `.md`。
4. **按需加细节**：需要工具使用记录时加 `--with-tools`；需要把注入的上下文消息（runtime-context / skill-catalog / agent-instructions 等）也纳入时加 `--include-context`。
5. **隐私提醒**：导出文件含真实对话内容，只写到用户私有目录；不要提交到公开仓库、不要放进共享目录，交付前确认位置。

## 常用命令

```bash
# 1) 自动发现数据库，导出全部会话到 ./session-notes
py -3 scripts/session_notes.py

# 2) 指定数据库与输出目录，带工具调用摘要，打印 JSON 摘要（不含标题与正文）
py -3 scripts/session_notes.py --db <数据目录或 brain.db> --out-dir <导出目录> --with-tools --json

# 3) 按时间/数量/会话筛选
py -3 scripts/session_notes.py --since 2026-12-01 --limit 20
py -3 scripts/session_notes.py --session-id <完整ID或唯一前缀或会话句柄>

# 4) 含注入上下文（默认不导出）
py -3 scripts/session_notes.py --include-context --with-tools
```

## 参数

| 参数 | 说明 |
|---|---|
| `--db PATH` | `brain.db` 路径或其所在目录；省略时自动发现 `~/.bohrium`（及环境变量 `BOHRIUM_HOME` / `BOHRIUM_DATA_DIR` / `BOHRIUM_DIR`） |
| `--out-dir DIR` | 导出目录，默认 `./session-notes`；输出 `index.md` + 每个会话一份 `YYYY-MM-DD_<会话ID前8位>.md` |
| `--since TIME` | 只导出该时间之后活跃的会话；支持 `YYYY-MM-DD`、`YYYY-MM-DD HH:MM[:SS]`、ISO 时间（无时区按本机时区） |
| `--limit N` | 最多导出 N 个会话（按最近活跃时间倒序） |
| `--session-id ID` | 只导出指定会话：完整会话 ID、唯一前缀或 `conversations.conversation_id` 句柄；匹配多个会报错 |
| `--with-tools` | 在消息流中加入工具调用摘要：`> 工具调用 \`name\`：参数 \`...\` → 成功/失败，输出 N 字符` |
| `--include-context` | 额外输出注入型用户消息（标注 `## 上下文（kind）`） |
| `--json` | 向标准输出打印 JSON 摘要（只有计数、时间、会话 ID、文件名、模型；**不含标题与正文**） |

退出码：`0` 成功（含无匹配会话）；`2` 参数/数据库路径错误或找不到指定会话；`3` 数据库结构与预期不符（会报出实际表名/缺失列）；`1` 其他内部错误。

## 输出格式

- **会话文件**：YAML frontmatter（`title` / `session_id` / `created_at` / `updated_at` / `backend` / `agent_id` / `provider` / `model` / `workspace` / 消息计数 / `tools_included`）+ 元信息表 + `## 用户 · 时间`、`## 助手 · 时间` 依次排列；空会话写明“空会话”。
- **索引文件** `index.md`：生成时间、数据源、筛选条件与会话表（时间、标题、用户/助手/工具数、模型、文件链接），按最近活跃倒序。
- **JSON 摘要**：`totals`（总会话/匹配/导出、用户/助手/上下文消息数、工具调用数、事件与跳过/异常计数）与 `sessions[]`（会话 ID、文件名、时间、模型、计数、来源 `events` 或 `runs`）。

## 只读与隐私红线

- 原库只复制、不打开；临时副本用完即删。不要在脚本外手动打开原库写入。
- 导出内容是真实对话：默认写到当前目录下的 `./session-notes`，请自行确认是私有位置；本仓库 `.gitignore` 已忽略 `_scratch/` 与 `session-notes/`。
- `--json` 与终端摘要不打印标题、正文与工作区路径；含正文的只有导出目录里的 Markdown。
- 不要把真实导出结果贴进公开 issue、测试夹具或 README；测试只用合成数据。

## 限制（如实说明）

- **schema 随版本变化**：读取的是 `brain.db` 的 `sessions` / `runs` / `events` 与 `conversations.sqlite3` 的 `conversations`，字段映射见 `references/schema-notes.md`；客户端升级后结构可能改变，届时会以退出码 3 提示实际表结构。
- 默认只导出 `source.kind=user` 的真实用户消息和助手 `text` 块；`reasoning`（思维链）、`system` 消息、注入上下文、工具输出全文不导出（工具只出摘要）。
- 云端会话（`backend=cloud-brain` 且无 `current_session_id`）没有本地消息内容，不会出现在导出里。
- SQLite 损坏或加密、`events` 中个别 JSON 无法解析时会跳过异常事件并计入 `malformed_events`，不会伪造内容。
- 只用 Python 3 标准库；需要 SQLite ≥ 3.37 的 STRICT 表支持（Python 3.11+ 自带满足）。

## 参考

- 表结构、事件类型与字段映射：`references/schema-notes.md`
- 测试：`tests/test_session_notes.py`（合成 SQLite fixture，不接触真实库）
