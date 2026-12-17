# scix-session-notes — 玻尔对话归档 Skill

从玻尔（Bohrium / SciX）桌面客户端的本地数据库（`brain.db`、`conversations.sqlite3`）只读导出会话，整理成 Markdown 归档 / 实验记录：每个会话一份 `.md`（元信息 + 按顺序的用户/助手消息 + 可选工具调用摘要）外加 `index.md` 索引。只用 Python 标准库。

- 玻尔云端 / 规范名：`scix-session-notes`（避开官方 `bohrium-` 前缀）
- 许可证：MIT（见 `LICENSE`）

## 功能与参数

核心脚本 `scripts/session_notes.py`：

| 参数 | 说明 |
|---|---|
| `--db PATH` | `brain.db` 或其所在目录；省略时自动发现 `~/.bohrium`（也认 `BOHRIUM_HOME` / `BOHRIUM_DATA_DIR` / `BOHRIUM_DIR`） |
| `--out-dir DIR` | 导出目录，默认 `./session-notes`（含真实对话内容，勿提交公开仓库） |
| `--since TIME` | 只导出该时间之后活跃的会话（`YYYY-MM-DD`、`YYYY-MM-DD HH:MM[:SS]`、ISO 8601） |
| `--limit N` | 最多导出 N 个会话（按最近活跃倒序） |
| `--session-id ID` | 只导出指定会话（完整 ID、唯一前缀或会话句柄） |
| `--with-tools` | 输出工具调用摘要（工具名、参数截断 200 字符、成功/失败与输出字符数） |
| `--include-context` | 额外输出注入型上下文消息（runtime-context / skill-catalog / agent-instructions / skill-invocation） |
| `--json` | stdout 打印 JSON 摘要（只含计数、时间、ID、文件名、模型，不含标题与正文） |

退出码：`0` 成功（含 0 匹配）；`2` 参数/数据库路径/找不到会话；`3` 数据库结构不符或无法读取；`1` 其他错误。

## 输出

```
<out-dir>/
├── index.md                    # 索引：时间、标题、用户/助手/工具数、模型、文件链接
└── 2026-12-15_12b28968.md      # 每个会话一份；日期_会话ID前8位
```

会话文件包含：

- YAML frontmatter：`title` / `session_id` / `conversation_id` / `created_at` / `updated_at` / `backend` / `agent_id` / `provider` / `model` / `reasoning_effort` / `workspace` / 消息计数 / `tools_included`
- 元信息表与正文：`## 用户 · 时间`、`## 助手 · 时间`；`--with-tools` 时为 `> 工具调用 \`name\`：参数 \`...\` → 成功/失败，输出 N 字符`
- 没有任何消息的会话会写明“空会话”；只有 `runs` 表有内容时自动回退并注明

## 只读与隐私设计

- **绝不打开原库**：先把 `brain.db` 与 `conversations.sqlite3`（连同 `-wal` / `-shm`）复制到临时目录，只读副本，结束后删除副本。WAL 中未 checkpoint 的新写入也会被读到。
- 终端摘要与 `--json` 不输出标题、正文和工作区路径。
- 测试夹具全部为合成 SQLite 数据（`tests/test_session_notes.py`），不接触真实数据库；仓库 `.gitignore` 排除 `_scratch/` 与 `session-notes/`。
- `reasoning`（思考文本）与 `system` 消息默认不导出。

## 数据库结构摘要

探测 2026-12-18 本机玻尔客户端数据（详见 `references/schema-notes.md`，只记表/列/关系）：

- `brain.db`：`sessions`（会话，`id/kind/agent_id/workspace_path/created_at/updated_at`）、`runs`（回合汇总，`user_text`/`text_answer`/`first_seq`/`folded_seq`）、`events`（事件流，主键 `(session_id, seq)`，`data` 为 JSON 信封 `{type, seq, time, data}`）。
- 消息类事件：`user/message`（`source.kind=user` 是真实输入，其余是注入上下文）、`assistant/message`（`content` 块：`text` / `reasoning` / `tool-call`）、`tool/call`、`tool/result`、`system/message`。
- 元数据事件：`model/selection`、`session/title`、`model/call-*`、`turn/*`、`step/*` 等。
- `conversations.sqlite3`：`conversations.current_session_id` 关联 `sessions.id`，提供 `title`、`backend`、`activity_at`、`conversation_id`；`cloud-brain` 行没有本地消息。
- `projection-cache.db` 只是 UI 投影缓存，不参与导出。

## 安装（本地玻尔 Skill 扫描根）

```bash
mkdir -p ~/.bohrium/skills/scix-session-notes
cp -r SKILL.md scripts references ~/.bohrium/skills/scix-session-notes/
```

只复制 `SKILL.md`、`scripts/`、`references/` 三项即可（`tests/`、`output/`、`_scratch/`、`.git/` 不需要进客户端）。

## 使用示例

```bash
# 自动发现 ~/.bohrium，导出全部会话
py -3 scripts/session_notes.py --out-dir ./session-notes --with-tools --json

# 指定快照副本、按时间筛选
py -3 scripts/session_notes.py --db <snapshot目录> --out-dir <私有目录> --since 2026-12-01

# 只导出某个会话（完整 ID / 唯一前缀 / 句柄）
py -3 scripts/session_notes.py --session-id 12b28968
```

## 测试

```bash
py -3 -B -m unittest discover -s tests -v
```

29 项用例：多会话导出与 index 排序、中文与多块文本、空会话、异常值（坏 JSON、未知事件类型、缺失 content/字段、孤立工具调用/结果、非 dict 载荷）、`--with-tools` / `--include-context`、`--since` / `--limit` / `--session-id`、缺失/不兼容 schema（退出码 2/3）、可选列缺失、`conversations.sqlite3` 缺失、未知时间戳、WAL 未 checkpoint 数据、原库字节与 mtime 不变、`--help` 子进程。

## 限制

- schema 随玻尔客户端版本可能变化；变化时脚本以退出码 3 报出实际表名/缺失列，需对照 `references/schema-notes.md` 更新映射。
- 默认不包含思维链文本、系统提示、注入上下文与工具输出全文（工具只出摘要）。
- `cloud-brain` 会话本地没有消息，不会导出；删除的会话不会被恢复。
- 需要 Python 3.9+ 与 SQLite ≥ 3.37（Python 3.11+ 自带满足）。
