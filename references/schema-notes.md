# 玻尔本地对话库结构笔记（schema-notes）

> 探测方式：只读复制 `~/.bohrium/brain.db`、`conversations.sqlite3`（连同 `-wal` / `-shm`）到临时目录，打开副本用 `sqlite_master` / `PRAGMA table_info` 与事件 JSON 键名统计。
> 探测日期：2026-12-18。本文档**只记录表、列、关系与约定**，不含任何真实会话标题、正文、ID 或路径。
> 表均为 SQLite `STRICT` 表（需要 SQLite ≥ 3.37），时间戳为**毫秒级 Unix epoch**（`INTEGER`）。

## 1. 三个数据库文件的分工

| 文件 | 角色 | 本 Skill 是否使用 |
|---|---|---|
| `~/.bohrium/brain.db` | 执行会话与事件流（消息本体的来源） | 必需 |
| `~/.bohrium/conversations.sqlite3`（+ `-wal` / `-shm`） | 会话句柄、标题、后端与投递/同步状态 | 可选（补充标题等元数据） |
| `~/.bohrium/projection-cache.db` | UI 投影缓存（`projection_rows` 按 `session_id` 存各 `unit_key` 的视图投影） | 不使用 |

只读要求：`-wal` 里可能有尚未 checkpoint 的最新写入；直接以只读 URI 打开 WAL 库可能失败或读不到新数据，所以应先复制主库 + `-wal`（+ `-shm`）再打开副本。`projection-cache.db` 只是缓存（`cache_owner`、`projection_rows(session_id, created_at, unit_key, ver, seq, val)`），不保证完整。

## 2. `brain.db`

### 2.1 `sessions`（会话主表）

| 列 | 类型 | 说明 |
|---|---|---|
| `id` | TEXT PK | 会话 ID（UUID 形式，36 字符） |
| `kind` | TEXT NOT NULL | `user` \| `maintenance`（CHECK 约束） |
| `agent_id` | TEXT NOT NULL | Agent 标识（实测值为 `default` 这类短名） |
| `workspace_path` | TEXT NOT NULL | 会话绑定的工作区路径 |
| `created_at` / `updated_at` | INTEGER NOT NULL | 毫秒时间戳 |
| `parent_session_id` / `parent_run_id` / `dispatch_call_id` | TEXT | 子会话/派工关系（可空） |
| `fork_session_id` / `fork_boundary` | TEXT / INTEGER | 分叉关系（可空） |

### 2.2 `runs`（一次用户请求到最终回答的回合汇总）

| 列 | 类型 | 说明 |
|---|---|---|
| `id` | TEXT PK | run ID |
| `session_id` | TEXT NOT NULL → `sessions(id)` | 所属会话 |
| `agent_id` | TEXT NOT NULL | Agent 标识 |
| `user_text` | TEXT NOT NULL | 本轮用户输入文本（与 `user/message` 的 `source.kind=user` 对应） |
| `state` | TEXT NOT NULL | `running` \| `waiting_input` \| `completed` \| `failed` \| `cancelled` |
| `error` | TEXT | 失败信息（可空） |
| `text_answer` | TEXT | 最终助手文本回答（可空） |
| `attachments` / `quote` | TEXT NOT NULL DEFAULT `'[]'` | JSON 数组 |
| `started_at` / `finished_at` | INTEGER | 毫秒时间戳 |
| `first_seq` / `folded_seq` | INTEGER / INTEGER NOT NULL | 该 run 在 `events` 中的序号范围 |
| `state_version` | INTEGER NOT NULL | 状态版本号 |

### 2.3 `events`（消息与运行事件流，PK `(session_id, seq)`）

| 列 | 类型 | 说明 |
|---|---|---|
| `session_id` | TEXT NOT NULL → `sessions(id)` | 所属会话 |
| `seq` | INTEGER NOT NULL | 会话内单调递增序号，从 0 开始 |
| `run_id` | TEXT NOT NULL | 所属 run |
| `type` | TEXT NOT NULL | 事件类型（见 2.4） |
| `data` | TEXT NOT NULL | JSON **信封**：`{type, seq, time(ms), data: {...}, surfaceOp?, sourceEventSeqs?}` |

注意：外层表的 `type` 与信封内 `type` 重复；真正载荷在信封的 `data` 字段里（本 Skill 解析时拆两层）。

### 2.4 事件类型与内层 `data` 载荷

核心消息类：

| 事件 `type` | 内层 `data` 关键字段 | 备注 |
|---|---|---|
| `user/message` | `role`、`content: [{type:"text", text}]`、`source: {kind, ...}`、`attachments`、`quote`、`id` | `source.kind` 实测取值：`user`（真实用户输入）、`runtime-context`、`skill-catalog`、`agent-instructions`、`skill-invocation`（注入/桥接消息）。真实用户消息同时会以同一 `id` 出现在 `agent/inbox/spliced` 的 `inserted[]` 中，按事件流读 `user/message` 即可，不要重复计 |
| `assistant/message` | `turn`、`step`、`message: {role:"assistant", content:[...], source:{kind:"model", provider, model, replayState}}`、`usage`、`stream` | `content` 块类型：`text`（用户可见文本）、`reasoning`（思维链文本）、`tool-call`（`id` / `name` / `arguments`） |
| `tool/call` | `turn`、`step`、`callId`、`name`、`arguments`（JSON 字符串） | 与 `assistant/message` 中的 `tool-call` 块 `id` 一一对应 |
| `tool/result` | `turn`、`step`、`message: {role:"tool", toolCallId, content:[{type:"text", text}], isError}`、`meta`、`sourceEventSeqs` | `toolCallId` 对应 `tool/call.callId`；`meta` 因工具而异（如路径、行号范围等） |
| `system/message` | `turn`、`step`、`message: {role:"system", content:[{type:"text", text}]}` | 系统提示，通常每个会话一条 |

元数据/控制类（不直接产生对话消息）：

- `model/selection`：`provider`、`model`、`reasoningEffort`（每个会话开头一条；本 Skill 用来填“模型”元信息）
- `session/title`：`title`、`messageSeqs`、`source.kind`（实测 `fallback` / `provider` / `user`；同一会话可能多次出现，取最后一次非空值）
- `turn/start`、`turn/end`（`turn`、`reason`）、`step/start`、`step/end`（`turn`、`step`）
- `model/call-start`（`callId`、`provider`、`model`、`purpose`、`requestCapture`）、`model/call-end`（`status`、`finishReason`、`usage: {inputTokens, outputTokens, totalTokens, cacheReadTokens?}`、`firstTokenAt`）
- `session/end-seed`、`request/header`（含可用工具清单）、`request/context`、`sandbox/mode`、`approval/asked`、`approval/decided`
- `session/title-llm-request`、`session/tool-batch-summary-request`、`session/tool-batch-summary`、`agent/inbox/spliced`
- `web/*`（`web/bohrium-request|response`、`web/serper-request|response`、`web/glm-request|response`，检索/文献工具的外部调用记录）

未知事件类型应直接跳过，不要因新版本新增类型而报错。

其他表：`scix_completions`（`run_id`、`state`、`reason`）、`workspaces`、`workspace_sessions`、`persistence_state`、`run_admissions`（请求去重/准入），与导出无关。

## 3. `conversations.sqlite3`

主要表 `conversations`（列较多，仅列与本 Skill 相关的）：

| 列 | 说明 |
|---|---|
| `id` | INTEGER PK（自增键） |
| `conversation_id` | TEXT NOT NULL，对话句柄（实测长度 21 或 36） |
| `scope_key` | TEXT NOT NULL，作用域键 |
| `backend` | TEXT NOT NULL：`local-brain` \| `cloud-brain` \| `shrimp` |
| `handle_origin` | TEXT NOT NULL：`brain` \| `legacy` |
| `current_session_id` | TEXT，**指向 `brain.db.sessions.id`**；`cloud-brain` 行该列为空（本地无内容） |
| `lifecycle` | `draft` \| `committed` |
| `deleted_at` / `delete_id` / `delete_digest` | 删除标记（可空） |
| `title` / `title_source` / `title_root` / `title_seq` | 会话标题；`title` 可为空，此时以 `brain.db` 的 `session/title` 事件兜底 |
| `created_at` / `activity_at` | 毫秒时间戳（**注意：不是 `updated_at`**） |
| `draft` / `binding` / `projection` | JSON 文本（草稿、执行绑定、投影快照） |
| `workspace_id`、`mirror_*`、`remote_session_id`、`product_version` 等 | 同步/镜像/版本信息 |

同一库还有 `state`、`submissions`（`frozen` 里保存待提交请求的完整载荷）、`conversation_actions`、`confirmations`、`operations`、`import_items`、`execution_sessions`、`checkpoints`、`workspaces`、`workspace_stores`、`views`、`admission_proofs`、`historical_admissions`、`legacy_routes`、`local_identity_links` 等；本 Skill 不读它们（`submissions` 与事件流内容重复且是临时载荷）。

## 4. 表间关系与导出映射

```
conversations.current_session_id  ──1:1（实测 local-brain 行）──▶  sessions.id
sessions.id  ──1:N──▶  runs.session_id
sessions.id  ──1:N──▶  events.session_id （按 seq 排序）
events(tool/call).callId  ◀──▶  events(tool/result).toolCallId
runs.first_seq .. runs.folded_seq = 该 run 占用的事件序号范围
```

本 Skill（`scripts/session_notes.py`）的读取与兜底规则：

| 输出字段 | 来源 | 缺失/异常时 |
|---|---|---|
| 会话列表 | `sessions`（必需） | 缺 `sessions`/`events` 或必要列 → 退出码 3 |
| 标题 | `conversations.title`（非空）→ 最后一条 `session/title` | 都没有 → `未命名会话` |
| 时间 | `sessions.created_at/updated_at` + `conversations.activity_at` + 最后事件 `time` | 非数字/0 → `未知`，文件名日期用 `unknown-date` |
| 模型 | 最后一条 `model/selection` → 助手消息 `message.source` | 无 → 留空 |
| 用户消息 | `events` 中 `type='user/message'` 且 `source.kind in (user, 空)` | 注入型消息默认跳过，`--include-context` 才输出 |
| 助手消息 | `events` 中 `type='assistant/message'` 的 `content[type=text]` 块 | `reasoning` 块不导出；仅含 `reasoning`/`tool-call` 的消息不产生正文 |
| 工具摘要 | `tool/call` + 配对的 `tool/result`（`--with-tools`） | 参数压平截断 200 字符；结果只记成功/失败、输出字符数、失败片段 200 字符；无结果调用标“未找到结果”，无调用的孤立结果也会列出 |
| 事件流无消息时 | 回退读 `runs`（`user_text` / `text_answer`，按 `first_seq`/`started_at` 排序） | 也没有 → 输出“空会话” |

`events.data` 非法 JSON、非 dict 信封、非 dict 的 `data` 载荷：计入 `malformed_events` 并跳过，不中断导出。`sessions` 表缺少 `kind`/`agent_id`/`workspace_path`/`created_at`/`updated_at` 等可选列时按空值处理。

## 5. 版本差异与限制提示

- 以上结构来自 2026-12-18 的本机 Bohrium / SciMax 客户端数据；应用升级后表名、列名、事件类型都可能变化。
- 若新版把消息移到别的表，当前校验会以退出码 3 报出“实际表名”，按报错和本文件更新映射即可。
- `events` 是完整历史（含 `reasoning`、系统提示、注入上下文、工具结果），其中可能含敏感内容；导出前请确认归档目录是私有位置。
