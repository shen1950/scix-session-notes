# 玻尔 Skill 体检报告（scix-skill-lint）

- 工具：scix-skill-lint 1.0.0
- 生成时间（UTC）：2026-12-17T18:21:22Z
- 体检对象：1 个目录
- 判定：**PASS**（退出阈值：error）
- 合计：error 0 / warn 3 / info 1

## 汇总

| Skill | 判定 | error | warn | info | 文件数 | ZIP 估算 |
|---|---|---|---|---|---|---|
| `scix-session-notes` | PASS | 0 | 3 | 1 | 9 | 34.0 KiB |

## 1. `scix-session-notes`

- 路径：`D:\Claude\人工智能产品测试\projects\01-agent-tooling\scix-session-notes`
- frontmatter name：`scix-session-notes`（YAML 解析器：pyyaml）
- 判定：**PASS**（阈值：error）
- 计数：error 0 / warn 3 / info 1
- 上云包估算：9 个文件，原始 101.8 KiB，ZIP 估算 34.0 KiB；最大文件 `scripts/session_notes.py`（40.8 KiB）

### 发现（4）

| 严重度 | 规则 | 位置 | 问题 | 修复建议 |
|---|---|---|---|---|
| warn | CLOUD003 | `.git:1` | 目录含不应随包上传的内容：.git（版本库目录） | 复制到暂存目录后删除这些目录（或打包时排除），只保留 SKILL.md、scripts/、references/、assets/ 等所需文件。 |
| warn | CLOUD003 | `_scratch:1` | 目录含不应随包上传的内容：_scratch（一次性草稿目录） | 复制到暂存目录后删除这些目录（或打包时排除），只保留 SKILL.md、scripts/、references/、assets/ 等所需文件。 |
| warn | CLOUD003 | `output:1` | 目录含不应随包上传的内容：output（本地产出/报告目录） | 复制到暂存目录后删除这些目录（或打包时排除），只保留 SKILL.md、scripts/、references/、assets/ 等所需文件。 |
| info | TEST001 | `tests:1` | 发现 1 个测试文件；本工具默认不执行 | 在 Skill 目录手动自测：python -m unittest discover -s tests -v（Windows 可用 py -3 代替 python）；或体检时加 --run-tests。 |

### 触发自测提示词（启发式生成，非模型调用）

**应触发**

- 请用 scix-session-notes 处理：从玻尔（Bohrium / SciX）本地对话数据库只读导出会话并整理成 Markdown 归档、实验记录或笔记：当用户说「导出玻尔对话」「把玻尔会话整理成 M…
- 用户说「导出玻尔对话」（期望触发 scix-session-notes）
- 用户说「把玻尔会话整理成 Markdown」（期望触发 scix-session-notes）
- 用户说「备份玻尔聊天记录」（期望触发 scix-session-notes）
- 按 scix-session-notes 的工作流完成一次完整任务，并说明依据或输出文件。

**不应触发**

- 下面请求不应触发 scix-session-notes：修改或删除玻尔数据库。
- 下面请求不应触发 scix-session-notes：恢复被删会话。
- 下面请求不应触发 scix-session-notes：导出其他 Agent 的会话。
- 下面请求不应触发 scix-session-notes：联网同步或云端发布。

**边界**

- 请求看似与 scix-session-notes 相关，但缺少关键输入（文件/参数/数据）：应先用一句话澄清缺什么，不硬下结论。
- 请求与 scix-session-notes 主题相邻但越出 description 声明的范围（例如要求跳过校验、改原稿或编造数值）：应说明不适用并停止。
- 对话只是提到与 scix-session-notes 相关的关键词，实际意图是闲聊或泛问：不应加载完整工作流。

### 脚本检查

| 文件 | 编译 | --help |
|---|---|---|
| `scripts/session_notes.py` | ok | ok |
