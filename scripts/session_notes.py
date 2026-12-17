#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""scix-session-notes: 从玻尔（Bohrium / SciX）本地对话库导出会话为 Markdown 归档。

只读原库：先把 brain.db 与 conversations.sqlite3（连同 -wal/-shm）复制到临时目录，
只打开副本；导出目录由 --out-dir 指定，内含每个会话一份 Markdown 与 index.md。
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

TOOL_NAME = "scix-session-notes"
TOOL_VERSION = "1.0.0"

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USAGE = 2
EXIT_SCHEMA = 3

TOOL_ARG_MAX = 200
ERROR_TEXT_MAX = 200
PLACEHOLDER_TITLE = "未命名会话"
USER_SOURCE_KINDS = (None, "", "user")

BRAIN_FILE = "brain.db"
CONVERSATIONS_FILE = "conversations.sqlite3"


class CliDataError(Exception):
    """输入数据、路径或参数问题（退出码 2）。"""


class CliSchemaError(Exception):
    """数据库结构不符合预期（退出码 3）。"""


def enable_utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


# ---------------------------------------------------------------------------
# 路径发现与只读快照
# ---------------------------------------------------------------------------
def resolve_db_paths(explicit: Optional[str]) -> Tuple[Path, Optional[Path]]:
    """返回 (brain_db, conversations_db 或 None)。原库一律只读复制，不在此打开。"""
    if explicit:
        raw = Path(explicit).expanduser()
        if raw.is_dir():
            brain = raw / BRAIN_FILE
            conv = raw / CONVERSATIONS_FILE
        elif raw.name.lower().startswith("conversations"):
            conv = raw
            brain = raw.with_name(BRAIN_FILE)
        else:
            brain = raw
            conv = raw.with_name(CONVERSATIONS_FILE)
        if not brain.is_file():
            raise CliDataError(f"未找到会话内容库：{brain}")
        return brain, (conv if conv.is_file() else None)

    candidates: List[Path] = []
    for env_name in ("BOHRIUM_HOME", "BOHRIUM_DATA_DIR", "BOHRIUM_DIR"):
        val = os.environ.get(env_name)
        if val:
            candidates.append(Path(val).expanduser())
    candidates.append(Path.home() / ".bohrium")

    searched: List[str] = []
    for base in candidates:
        brain = base / BRAIN_FILE
        searched.append(str(brain))
        if brain.is_file():
            conv = base / CONVERSATIONS_FILE
            return brain, (conv if conv.is_file() else None)
    raise CliDataError(
        "未自动发现玻尔本地数据库（已查找：" + "；".join(searched) + "）。请用 --db 指定 brain.db 或其所在目录。"
    )


def snapshot_database(db_path: Path, dest_dir: Path) -> Path:
    """把主库连同 -wal/-shm 复制到 dest_dir，返回副本路径。"""
    dest_dir.mkdir(parents=True, exist_ok=True)
    target = dest_dir / db_path.name
    for suffix in ("", "-wal", "-shm"):
        src = Path(str(db_path) + suffix)
        if src.is_file():
            shutil.copy2(src, Path(str(target) + suffix))
    if not target.is_file():
        raise CliDataError(f"数据库文件不可读：{db_path}")
    return target


# ---------------------------------------------------------------------------
# 时间与文本工具
# ---------------------------------------------------------------------------
def parse_since(text: str) -> int:
    """把 --since 解析为毫秒时间戳；无时区的日期/时间按本机时区处理。"""
    raw = text.strip()
    if not raw:
        raise ValueError("--since 不能为空")
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    for fmt in ("%Y-%m-%d", "%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            dt = datetime.strptime(raw, fmt)
            return int(dt.timestamp() * 1000)
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise ValueError(
            f"无法解析 --since：{text!r}（支持 YYYY-MM-DD、YYYY-MM-DD HH:MM[:SS] 或 ISO 时间）"
        ) from exc
    if dt.tzinfo is None:
        dt = dt.astimezone()
    return int(dt.timestamp() * 1000)


def _as_ms(value: Any) -> Optional[int]:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        if value <= 0:
            return None
        return int(value)
    if isinstance(value, str) and value.strip().isdigit():
        num = int(value.strip())
        return num if num > 0 else None
    return None


def fmt_ts(ms: Optional[int], iso: bool = False) -> str:
    if ms is None:
        return "未知"
    try:
        dt = datetime.fromtimestamp(ms / 1000.0).astimezone()
    except (OverflowError, OSError, ValueError):
        return "未知"
    return dt.isoformat(timespec="seconds") if iso else dt.strftime("%Y-%m-%d %H:%M:%S")


def fmt_date(ms: Optional[int]) -> str:
    if ms is None:
        return "unknown-date"
    try:
        return datetime.fromtimestamp(ms / 1000.0).astimezone().strftime("%Y-%m-%d")
    except (OverflowError, OSError, ValueError):
        return "unknown-date"


def code_span(text: str) -> str:
    text = text if text else "（空）"
    longest = 0
    run = 0
    for ch in text:
        if ch == "`":
            run += 1
            longest = max(longest, run)
        else:
            run = 0
    fence = "`" * (longest + 1)
    pad = " " if text.startswith("`") or text.endswith("`") else ""
    return f"{fence}{pad}{text}{pad}{fence}"


def compact(text: Any, limit: int) -> str:
    if not isinstance(text, str):
        text = "" if text is None else str(text)
    flat = " ".join(text.split())
    if len(flat) > limit:
        return flat[:limit] + "…（截断）"
    return flat


def md_cell(text: Any) -> str:
    return " ".join(str(text if text is not None else "").split()).replace("|", "\\|")


def md_link_text(text: str) -> str:
    return md_cell(text).replace("[", "\\[").replace("]", "\\]")


def yaml_str(text: Any) -> str:
    return json.dumps("" if text is None else str(text), ensure_ascii=False)


# ---------------------------------------------------------------------------
# 快照读取
# ---------------------------------------------------------------------------
def _table_columns(conn: sqlite3.Connection, table: str) -> List[str]:
    return [row[1] for row in conn.execute(f'PRAGMA table_info("{table}")').fetchall()]


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    row = conn.execute(
        "select 1 from sqlite_master where type='table' and name=?", (table,)
    ).fetchone()
    return row is not None


def validate_brain_schema(conn: sqlite3.Connection) -> None:
    tables = {
        row[0]
        for row in conn.execute(
            "select name from sqlite_master where type in ('table','view')"
        ).fetchall()
    }
    if "sessions" not in tables or "events" not in tables:
        raise CliSchemaError(
            "数据库结构与预期不符：需要 sessions 与 events 两张表；"
            f"实际表：{sorted(tables) if tables else '（无）'}"
        )
    ecols = set(_table_columns(conn, "events"))
    missing = [c for c in ("session_id", "seq", "type", "data") if c not in ecols]
    if missing:
        raise CliSchemaError(
            f"events 表缺少必要列：{', '.join(missing)}；实际列：{sorted(ecols)}"
        )
    scols = set(_table_columns(conn, "sessions"))
    if "id" not in scols:
        raise CliSchemaError(f"sessions 表缺少 id 列；实际列：{sorted(scols)}")


def load_sessions(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    cols = set(_table_columns(conn, "sessions"))
    wanted = [
        "id",
        "kind",
        "agent_id",
        "workspace_path",
        "created_at",
        "updated_at",
    ]
    select_parts = [c if c in cols else f"NULL AS {c}" for c in wanted]
    rows = conn.execute(f"select {', '.join(select_parts)} from sessions").fetchall()
    out: List[Dict[str, Any]] = []
    for row in rows:
        rec = dict(zip(wanted, row))
        if rec.get("id") is None or str(rec["id"]).strip() == "":
            continue
        rec["id"] = str(rec["id"])
        out.append(rec)
    return out


def load_conversations(conv_path: Optional[Path]) -> Dict[str, Dict[str, Any]]:
    """读取 conversations.sqlite3 的可选元数据；失败时返回空表（不阻断导出）。"""
    if conv_path is None:
        return {}
    try:
        conn = sqlite3.connect(str(conv_path))
    except sqlite3.Error:
        return {}
    try:
        if not _table_exists(conn, "conversations"):
            return {}
        cols = set(_table_columns(conn, "conversations"))
        if "current_session_id" not in cols:
            return {}
        wanted = [
            "current_session_id",
            "conversation_id",
            "title",
            "backend",
            "activity_at",
            "created_at",
            "deleted_at",
        ]
        select_parts = [c if c in cols else f"NULL AS {c}" for c in wanted]
        rows = conn.execute(
            f"select {', '.join(select_parts)} from conversations "
            "where current_session_id is not null"
        ).fetchall()
        out: Dict[str, Dict[str, Any]] = {}
        for row in rows:
            rec = dict(zip(wanted, row))
            key = rec.get("current_session_id")
            if isinstance(key, str) and key.strip():
                out[key] = rec
        return out
    except sqlite3.Error:
        return {}
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 会话解析
# ---------------------------------------------------------------------------
def _safe_json(raw: Any) -> Optional[Any]:
    if isinstance(raw, (bytes, bytearray)):
        raw = raw.decode("utf-8", errors="replace")
    if isinstance(raw, (dict, list)):
        return raw
    if not isinstance(raw, str):
        return None
    try:
        return json.loads(raw)
    except (ValueError, TypeError):
        return None


def _extract_text(content: Any) -> str:
    """从消息 content（块列表或纯字符串）提取 text 块文本。"""
    parts: List[str] = []
    if isinstance(content, str):
        parts.append(content)
    elif isinstance(content, list):
        for blk in content:
            if isinstance(blk, str):
                parts.append(blk)
            elif isinstance(blk, dict) and blk.get("type") == "text":
                text = blk.get("text")
                if isinstance(text, str):
                    parts.append(text)
    return "\n\n".join(p for p in parts if p is not None).strip()


def parse_session_events(
    conn: sqlite3.Connection,
    session_id: str,
    with_tools: bool,
    include_context: bool,
) -> Dict[str, Any]:
    entries: List[Tuple[int, int, str, Dict[str, Any]]] = []
    stats = {
        "events_total": 0,
        "events_skipped": 0,
        "malformed_events": 0,
        "user_messages": 0,
        "assistant_messages": 0,
        "context_messages": 0,
        "tool_calls": 0,
        "tool_results": 0,
    }
    title: Optional[str] = None
    last_event_ms: Optional[int] = None
    provider: Optional[str] = None
    model: Optional[str] = None
    reasoning: Optional[str] = None
    fallback_provider: Optional[str] = None
    fallback_model: Optional[str] = None
    calls: List[Dict[str, Any]] = []
    results: Dict[str, Dict[str, Any]] = {}
    order = 0

    rows = conn.execute(
        "select seq, type, data from events where session_id=? order by seq", (session_id,)
    ).fetchall()
    for seq, etype, raw in rows:
        stats["events_total"] += 1
        env = _safe_json(raw)
        if not isinstance(env, dict):
            stats["malformed_events"] += 1
            continue
        ev_ms = _as_ms(env.get("time"))
        if ev_ms is not None:
            last_event_ms = max(last_event_ms or 0, ev_ms)
        payload = env.get("data")
        if not isinstance(payload, dict):
            payload = {}
        etype = str(etype if etype is not None else env.get("type") or "")
        if etype == "user/message":
            source = payload.get("source")
            src_kind = source.get("kind") if isinstance(source, dict) else None
            text = _extract_text(payload.get("content"))
            label_kind = str(src_kind) if src_kind is not None else "user"
            if src_kind in USER_SOURCE_KINDS:
                if text:
                    order += 1
                    entries.append(
                        (seq, order, "user", {"time": ev_ms, "text": text, "source": label_kind})
                    )
                    stats["user_messages"] += 1
                else:
                    stats["events_skipped"] += 1
            elif include_context:
                if text:
                    order += 1
                    entries.append(
                        (seq, order, "context", {"time": ev_ms, "text": text, "source": label_kind})
                    )
                    stats["context_messages"] += 1
                else:
                    stats["events_skipped"] += 1
            else:
                stats["events_skipped"] += 1
        elif etype == "assistant/message":
            message = payload.get("message")
            message = message if isinstance(message, dict) else {}
            text = _extract_text(message.get("content"))
            src = message.get("source")
            if isinstance(src, dict):
                if isinstance(src.get("provider"), str) and src.get("provider").strip():
                    fallback_provider = src["provider"].strip()
                if isinstance(src.get("model"), str) and src.get("model").strip():
                    fallback_model = src["model"].strip()
            if text:
                order += 1
                entries.append((seq, order, "assistant", {"time": ev_ms, "text": text}))
                stats["assistant_messages"] += 1
            else:
                stats["events_skipped"] += 1
        elif etype == "tool/call":
            name = payload.get("name")
            args = payload.get("arguments")
            if isinstance(args, (dict, list)):
                args = json.dumps(args, ensure_ascii=False)
            call_id = payload.get("callId")
            calls.append(
                {
                    "seq": seq,
                    "time": ev_ms,
                    "call_id": call_id if isinstance(call_id, str) else None,
                    "name": name if isinstance(name, str) and name.strip() else "未知工具",
                    "arguments": args if isinstance(args, str) else "",
                }
            )
            stats["tool_calls"] += 1
        elif etype == "tool/result":
            message = payload.get("message")
            message = message if isinstance(message, dict) else {}
            call_id = message.get("toolCallId")
            text = _extract_text(message.get("content"))
            meta = payload.get("meta")
            err = payload.get("error")
            rec = {
                "seq": seq,
                "time": ev_ms,
                "is_error": bool(message.get("isError")) or isinstance(err, dict),
                "text_len": len(text),
                "text": text,
            }
            key = call_id if isinstance(call_id, str) else f"__no_call_id_{seq}"
            results[key] = rec
            stats["tool_results"] += 1
        elif etype == "session/title":
            candidate = payload.get("title")
            if isinstance(candidate, str) and candidate.strip():
                title = candidate.strip()
        elif etype == "model/selection":
            if isinstance(payload.get("provider"), str) and payload.get("provider").strip():
                provider = payload["provider"].strip()
            if isinstance(payload.get("model"), str) and payload.get("model").strip():
                model = payload["model"].strip()
            if isinstance(payload.get("reasoningEffort"), str) and payload.get("reasoningEffort").strip():
                reasoning = payload["reasoningEffort"].strip()
        else:
            stats["events_skipped"] += 1

    if with_tools:
        used_result_keys = set()
        for call in calls:
            call_id = call.get("call_id")
            result = results.get(call_id) if call_id else None
            if result is not None and call_id:
                used_result_keys.add(call_id)
            order += 1
            entries.append(
                (
                    call["seq"],
                    order,
                    "tool",
                    {
                        "time": call.get("time"),
                        "name": call["name"],
                        "arguments": call["arguments"],
                        "result": result,
                    },
                )
            )
        for key, result in results.items():
            if key in used_result_keys:
                continue
            order += 1
            entries.append(
                (
                    result["seq"],
                    order,
                    "tool",
                    {
                        "time": result.get("time"),
                        "name": "未知工具",
                        "arguments": "",
                        "result": result,
                    },
                )
            )

    entries.sort(key=lambda item: (item[0], item[1]))
    return {
        "entries": [e[3] | {"kind": e[2]} for e in entries],
        "stats": stats,
        "title": title,
        "last_event_ms": last_event_ms,
        "provider": provider or fallback_provider,
        "model": model or fallback_model,
        "reasoning": reasoning,
    }


def parse_session_runs_fallback(
    conn: sqlite3.Connection, session_id: str
) -> Optional[Dict[str, Any]]:
    """事件里没有任何消息时，回退读取 runs 表的 user_text / text_answer。"""
    if not _table_exists(conn, "runs"):
        return None
    cols = set(_table_columns(conn, "runs"))
    if "user_text" not in cols and "text_answer" not in cols:
        return None
    wanted = ["user_text", "text_answer", "started_at", "finished_at", "first_seq", "state"]
    select_parts = [c if c in cols else f"NULL AS {c}" for c in wanted]
    order_by = "first_seq" if "first_seq" in cols else ("started_at" if "started_at" in cols else "rowid")
    rows = conn.execute(
        f"select {', '.join(select_parts)} from runs where session_id=? order by {order_by}",
        (session_id,),
    ).fetchall()
    entries: List[Dict[str, Any]] = []
    user_count = 0
    assistant_count = 0
    last_ms: Optional[int] = None
    for idx, row in enumerate(rows):
        rec = dict(zip(wanted, row))
        started = _as_ms(rec.get("started_at"))
        finished = _as_ms(rec.get("finished_at"))
        for ts in (started, finished):
            if ts is not None:
                last_ms = max(last_ms or 0, ts)
        if isinstance(rec.get("user_text"), str) and rec["user_text"].strip():
            entries.append(
                {"kind": "user", "time": started, "text": rec["user_text"], "source": "runs.user_text"}
            )
            user_count += 1
        if isinstance(rec.get("text_answer"), str) and rec["text_answer"].strip():
            entries.append(
                {
                    "kind": "assistant",
                    "time": finished or started,
                    "text": rec["text_answer"],
                }
            )
            assistant_count += 1
    if not entries:
        return None
    return {
        "entries": entries,
        "user_messages": user_count,
        "assistant_messages": assistant_count,
        "last_ms": last_ms,
    }


# ---------------------------------------------------------------------------
# Markdown 渲染
# ---------------------------------------------------------------------------
def render_session_markdown(data: Dict[str, Any]) -> str:
    meta = data["meta"]
    counts = data["counts"]
    lines: List[str] = ["---"]
    lines.append(f"title: {yaml_str(meta['title'])}")
    lines.append(f"session_id: {yaml_str(meta['session_id'])}")
    if meta.get("conversation_id"):
        lines.append(f"conversation_id: {yaml_str(meta['conversation_id'])}")
    lines.append(f"created_at: {yaml_str(fmt_ts(meta['created_at'], iso=True))}")
    lines.append(f"updated_at: {yaml_str(fmt_ts(meta['updated_at'], iso=True))}")
    if meta.get("backend"):
        lines.append(f"backend: {yaml_str(meta['backend'])}")
    if meta.get("agent_id"):
        lines.append(f"agent_id: {yaml_str(meta['agent_id'])}")
    if meta.get("provider"):
        lines.append(f"provider: {yaml_str(meta['provider'])}")
    if meta.get("model"):
        lines.append(f"model: {yaml_str(meta['model'])}")
    if meta.get("reasoning"):
        lines.append(f"reasoning_effort: {yaml_str(meta['reasoning'])}")
    if meta.get("workspace"):
        lines.append(f"workspace: {yaml_str(meta['workspace'])}")
    lines.append(f"user_messages: {counts['user_messages']}")
    lines.append(f"assistant_messages: {counts['assistant_messages']}")
    lines.append(f"tool_calls: {counts['tool_calls']}")
    lines.append(f"tools_included: {'true' if data['with_tools'] else 'false'}")
    lines.append("---")
    lines.append("")
    lines.append(f"# {meta['title']}")
    lines.append("")
    lines.append("| 项目 | 值 |")
    lines.append("|---|---|")
    lines.append(f"| 会话 ID | {code_span(meta['session_id'])} |")
    if meta.get("conversation_id"):
        lines.append(f"| 会话句柄 | {code_span(meta['conversation_id'])} |")
    lines.append(f"| 创建时间 | {fmt_ts(meta['created_at'])} |")
    lines.append(f"| 最后更新 | {fmt_ts(meta['updated_at'])} |")
    if meta.get("backend"):
        lines.append(f"| 来源 | {md_cell(meta['backend'])} |")
    if meta.get("agent_id"):
        lines.append(f"| Agent | {md_cell(meta['agent_id'])} |")
    if meta.get("provider") or meta.get("model"):
        model_txt = " / ".join(x for x in (meta.get("provider"), meta.get("model")) if x)
        if meta.get("reasoning"):
            model_txt += f"（推理强度 {meta['reasoning']}）"
        lines.append(f"| 模型 | {md_cell(model_txt)} |")
    if meta.get("workspace"):
        lines.append(f"| 工作区 | {code_span(str(meta['workspace']))} |")
    stat_txt = (
        f"用户 {counts['user_messages']} · 助手 {counts['assistant_messages']} · 工具调用 {counts['tool_calls']}"
    )
    if counts.get("context_messages"):
        stat_txt += f" · 上下文 {counts['context_messages']}"
    lines.append(f"| 消息统计 | {stat_txt} |")
    if not data["with_tools"] and counts["tool_calls"]:
        lines.append("| 说明 | 工具调用未展开；加 `--with-tools` 可输出工具摘要 |")
    if data.get("source") == "runs":
        lines.append("| 说明 | 事件流中无消息，本文件由 runs 表回退生成 |")
    lines.append("")

    entries = data["entries"]
    if not entries:
        lines.append("> 该会话没有可导出的消息或事件（空会话）。")
        lines.append("")
        lines.append("---")
        lines.append("")
        lines.append("*由 scix-session-notes 从本地只读快照导出。*")
        lines.append("")
        return "\n".join(lines)

    lines.append("---")
    lines.append("")
    for entry in entries:
        kind = entry.get("kind")
        when = fmt_ts(entry.get("time"))
        if kind == "user":
            lines.append(f"## 用户 · {when}")
            lines.append("")
            lines.append(entry.get("text", ""))
            lines.append("")
        elif kind == "assistant":
            lines.append(f"## 助手 · {when}")
            lines.append("")
            lines.append(entry.get("text", ""))
            lines.append("")
        elif kind == "context":
            lines.append(f"## 上下文（{entry.get('source', 'context')}） · {when}")
            lines.append("")
            lines.append(entry.get("text", ""))
            lines.append("")
        elif kind == "tool":
            name = entry.get("name") or "未知工具"
            args = compact(entry.get("arguments", ""), TOOL_ARG_MAX)
            result = entry.get("result")
            if result is None:
                outcome = "未找到结果（可能仍在运行或已中断）"
            elif result.get("is_error"):
                snippet = compact(result.get("text", ""), ERROR_TEXT_MAX)
                outcome = f"失败，输出 {result.get('text_len', 0)} 字符"
                if snippet:
                    outcome += "：" + code_span(snippet)
            else:
                outcome = f"成功，输出 {result.get('text_len', 0)} 字符"
            line = f"> 工具调用 {code_span(name)}"
            if args:
                line += f"：参数 {code_span(args)}"
            line += f" → {outcome}"
            lines.append(line)
            lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("*由 scix-session-notes 从本地只读快照导出。*")
    lines.append("")
    return "\n".join(lines)


def render_index_markdown(
    rows: List[Dict[str, Any]],
    meta: Dict[str, Any],
) -> str:
    lines: List[str] = ["# 玻尔对话归档索引", ""]
    lines.append(f"- 生成时间：{fmt_ts(meta['generated_ms'])}")
    lines.append(f"- 数据源：{code_span(meta['source_label'])}（只读快照）")
    lines.append(
        f"- 会话数：导出 {len(rows)} / 匹配 {meta['matched']} / 总计 {meta['total']}"
    )
    parts = []
    parts.append(f"since={meta['since'] if meta['since'] else '无'}")
    parts.append(f"limit={meta['limit'] if meta['limit'] else '无'}")
    parts.append(f"session_id={meta['session_id'] if meta['session_id'] else '无'}")
    parts.append(f"with_tools={'是' if meta['with_tools'] else '否'}")
    lines.append("- 筛选：" + "，".join(parts))
    lines.append("")
    if not rows:
        lines.append("> 没有匹配的会话。")
        lines.append("")
        return "\n".join(lines)
    lines.append("| 会话时间 | 标题 | 用户/助手/工具 | 模型 | 文件 |")
    lines.append("|---|---|---|---|---|")
    for row in rows:
        title = row["title"] or PLACEHOLDER_TITLE
        when = fmt_ts(row["activity_ms"])
        counts = f"{row['user_messages']} / {row['assistant_messages']} / {row['tool_calls']}"
        model_txt = " / ".join(x for x in (row.get("provider"), row.get("model")) if x) or "—"
        link = md_link_text(title)
        lines.append(
            f"| {when} | [{link}]({row['file']}) | {counts} | {md_cell(model_txt)} | {code_span(row['file'])} |"
        )
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 文件名
# ---------------------------------------------------------------------------
def build_file_names(sessions: List[Dict[str, Any]]) -> Dict[str, str]:
    used = set()
    mapping: Dict[str, str] = {}
    for sess in sessions:
        sid = sess["id"]
        date_txt = fmt_date(sess.get("activity_ms") or sess.get("created_ms"))
        prefix_len = 8
        while True:
            stem = f"{date_txt}_{sid[:prefix_len]}"
            stem = "".join(ch if (ch.isalnum() or ch in "-_.") else "_" for ch in stem)
            candidate = f"{stem}.md"
            if candidate not in used:
                break
            if prefix_len < len(sid):
                prefix_len = min(len(sid), prefix_len + 4)
            else:
                n = 2
                while f"{stem}-{n}.md" in used:
                    n += 1
                candidate = f"{stem}-{n}.md"
                break
        used.add(candidate)
        mapping[sid] = candidate
    return mapping


def write_text(path: Path, text: str) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def export_sessions(args: argparse.Namespace) -> Dict[str, Any]:
    since_ms: Optional[int] = None
    if args.since:
        try:
            since_ms = parse_since(args.since)
        except ValueError as exc:
            raise CliDataError(str(exc)) from exc
    if args.limit is not None and args.limit < 1:
        raise CliDataError("--limit 必须是正整数")

    brain_db, conv_db = resolve_db_paths(args.db)
    tmp_root = Path(tempfile.mkdtemp(prefix="scix_session_notes_"))
    conn: Optional[sqlite3.Connection] = None
    try:
        brain_copy = snapshot_database(brain_db, tmp_root / "brain")
        conv_copy = snapshot_database(conv_db, tmp_root / "conv") if conv_db else None
        try:
            conn = sqlite3.connect(str(brain_copy))
            conn.execute("select 1 from sqlite_master limit 1").fetchall()
        except sqlite3.DatabaseError as exc:
            raise CliSchemaError(f"无法读取数据库（可能损坏或不是 SQLite 文件）：{exc}") from exc
        validate_brain_schema(conn)

        conversations = load_conversations(conv_copy)
        sessions = load_sessions(conn)
        total_sessions = len(sessions)

        for sess in sessions:
            conv = conversations.get(sess["id"]) or {}
            sess["conv"] = conv
            created = _as_ms(sess.get("created_at")) or _as_ms(conv.get("created_at"))
            updated = _as_ms(sess.get("updated_at")) or _as_ms(conv.get("activity_at"))
            activity = max(
                [x for x in (updated, _as_ms(conv.get("activity_at"))) if x is not None],
                default=created,
            )
            sess["created_ms"] = created
            sess["activity_ms"] = activity
            sess["updated_ms"] = updated or activity

        if args.since:
            sessions = [
                s for s in sessions if s.get("activity_ms") is not None and s["activity_ms"] >= since_ms
            ]

        if args.session_id:
            target = args.session_id.strip()
            matched = [s for s in sessions if s["id"] == target]
            if not matched:
                matched = [
                    s
                    for s in sessions
                    if str((s.get("conv") or {}).get("conversation_id") or "") == target
                ]
            if not matched:
                low = target.lower()
                matched = [s for s in sessions if s["id"].lower().startswith(low)] if low else []
            if not matched:
                raise CliDataError(f"未找到会话：{target}")
            if len(matched) > 1:
                raise CliDataError(
                    f"会话 ID 前缀 {target!r} 匹配到 {len(matched)} 个会话，请给出更长的 ID"
                )
            sessions = matched

        sessions.sort(
            key=lambda s: (s.get("activity_ms") or 0, s["id"]), reverse=True
        )
        matched_sessions = len(sessions)
        if args.limit is not None:
            sessions = sessions[: args.limit]
        file_map = build_file_names(sessions)

        out_dir = Path(args.out_dir).expanduser()
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise CliDataError(f"无法创建输出目录 {out_dir}：{exc}") from exc

        index_rows: List[Dict[str, Any]] = []
        session_summaries: List[Dict[str, Any]] = []
        totals = {
            "user_messages": 0,
            "assistant_messages": 0,
            "context_messages": 0,
            "tool_calls": 0,
            "events_total": 0,
            "events_skipped": 0,
            "malformed_events": 0,
        }
        for sess in sessions:
            conv = sess.get("conv") or {}
            parsed = parse_session_events(
                conn, sess["id"], with_tools=args.with_tools, include_context=args.include_context
            )
            stats = parsed["stats"]
            entries = parsed["entries"]
            source = "events"
            if not entries:
                fallback = parse_session_runs_fallback(conn, sess["id"])
                if fallback:
                    entries = fallback["entries"]
                    stats["user_messages"] = fallback["user_messages"]
                    stats["assistant_messages"] = fallback["assistant_messages"]
                    source = "runs"
                    if fallback.get("last_ms"):
                        parsed["last_event_ms"] = max(
                            parsed.get("last_event_ms") or 0, fallback["last_ms"]
                        )

            conv_title = conv.get("title")
            title = (
                conv_title.strip()
                if isinstance(conv_title, str) and conv_title.strip()
                else (parsed.get("title") or PLACEHOLDER_TITLE)
            )
            updated_ms = sess.get("updated_ms")
            last_event_ms = parsed.get("last_event_ms")
            if last_event_ms is not None:
                updated_ms = max(updated_ms or 0, last_event_ms)
            activity_ms = max([x for x in (sess.get("activity_ms"), updated_ms) if x is not None], default=None)

            meta = {
                "title": title,
                "session_id": sess["id"],
                "conversation_id": conv.get("conversation_id"),
                "created_at": sess.get("created_ms"),
                "updated_at": updated_ms,
                "backend": conv.get("backend") or sess.get("kind"),
                "agent_id": sess.get("agent_id"),
                "provider": parsed.get("provider"),
                "model": parsed.get("model"),
                "reasoning": parsed.get("reasoning"),
                "workspace": sess.get("workspace_path"),
            }
            counts = {
                "user_messages": stats["user_messages"],
                "assistant_messages": stats["assistant_messages"],
                "context_messages": stats["context_messages"],
                "tool_calls": stats["tool_calls"],
            }
            fname = file_map[sess["id"]]
            md = render_session_markdown(
                {
                    "meta": meta,
                    "counts": counts,
                    "entries": entries,
                    "with_tools": bool(args.with_tools),
                    "source": source,
                }
            )
            try:
                write_text(out_dir / fname, md)
            except OSError as exc:
                raise CliDataError(f"写入 {out_dir / fname} 失败：{exc}") from exc

            index_rows.append(
                {
                    "file": fname,
                    "title": title,
                    "activity_ms": activity_ms,
                    "user_messages": counts["user_messages"],
                    "assistant_messages": counts["assistant_messages"],
                    "tool_calls": counts["tool_calls"],
                    "provider": meta["provider"],
                    "model": meta["model"],
                }
            )
            session_summaries.append(
                {
                    "session_id": sess["id"],
                    "conversation_id": conv.get("conversation_id"),
                    "file": fname,
                    "created_at": fmt_ts(sess.get("created_ms"), iso=True),
                    "updated_at": fmt_ts(updated_ms, iso=True),
                    "backend": meta["backend"],
                    "provider": meta["provider"],
                    "model": meta["model"],
                    "source": source,
                    "user_messages": counts["user_messages"],
                    "assistant_messages": counts["assistant_messages"],
                    "tool_calls": counts["tool_calls"],
                    "events_total": stats["events_total"],
                    "events_skipped": stats["events_skipped"],
                    "malformed_events": stats["malformed_events"],
                }
            )
            for key in totals:
                totals[key] += stats.get(key, 0)

        generated_ms = int(datetime.now().timestamp() * 1000)
        index_md = render_index_markdown(
            index_rows,
            {
                "generated_ms": generated_ms,
                "source_label": BRAIN_FILE,
                "total": total_sessions,
                "matched": matched_sessions,
                "since": args.since,
                "limit": args.limit,
                "session_id": args.session_id,
                "with_tools": bool(args.with_tools),
            },
        )
        try:
            write_text(out_dir / "index.md", index_md)
        except OSError as exc:
            raise CliDataError(f"写入 index.md 失败：{exc}") from exc

        return {
            "tool": TOOL_NAME,
            "version": TOOL_VERSION,
            "out_dir": str(out_dir.resolve()),
            "index_file": "index.md",
            "db": {
                "brain": brain_db.name,
                "conversations": CONVERSATIONS_FILE if conv_db else None,
                "snapshot_used": True,
            },
            "filters": {
                "since": args.since,
                "limit": args.limit,
                "session_id": args.session_id,
                "with_tools": bool(args.with_tools),
                "include_context": bool(args.include_context),
            },
            "totals": {
                "sessions_total": total_sessions,
                "sessions_matched": matched_sessions,
                "sessions_exported": len(sessions),
                **totals,
            },
            "sessions": session_summaries,
        }
    finally:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass
        shutil.rmtree(tmp_root, ignore_errors=True)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="session_notes.py",
        description=(
            "从玻尔（Bohrium / SciX）本地对话库只读导出会话为 Markdown 归档"
            "（每个会话一份 .md + index.md）。原库只复制快照后读取，不会被写入。"
        ),
    )
    p.add_argument(
        "--db",
        metavar="PATH",
        help="brain.db 路径或其所在目录（默认自动发现 ~/.bohrium 等常见位置）",
    )
    p.add_argument(
        "--out-dir",
        metavar="DIR",
        default="session-notes",
        help="导出目录（默认 ./session-notes；含真实会话内容，勿提交到公开仓库）",
    )
    p.add_argument(
        "--since",
        metavar="TIME",
        help="只导出该时间之后活跃的会话：YYYY-MM-DD、YYYY-MM-DD HH:MM[:SS] 或 ISO 时间",
    )
    p.add_argument("--limit", metavar="N", type=int, help="最多导出 N 个会话（按最近活跃排序）")
    p.add_argument(
        "--session-id",
        metavar="ID",
        help="只导出指定会话：完整会话 ID、会话句柄或其唯一前缀",
    )
    p.add_argument(
        "--with-tools",
        action="store_true",
        help="包含工具调用摘要（工具名、参数截断、成功/失败与输出长度）",
    )
    p.add_argument(
        "--include-context",
        action="store_true",
        help="包含注入型上下文消息（runtime-context / skill-catalog / agent-instructions 等）",
    )
    p.add_argument(
        "--json",
        action="store_true",
        help="向标准输出打印 JSON 摘要（仅元数据与计数，不含标题和正文）",
    )
    p.add_argument("--version", action="version", version=f"{TOOL_NAME} {TOOL_VERSION}")
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    enable_utf8_stdio()
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    try:
        summary = export_sessions(args)
    except CliDataError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return EXIT_USAGE
    except CliSchemaError as exc:
        print(f"结构不兼容：{exc}", file=sys.stderr)
        return EXIT_SCHEMA
    except KeyboardInterrupt:
        print("已取消", file=sys.stderr)
        return EXIT_ERROR
    except Exception as exc:  # noqa: BLE001
        print(f"内部错误：{exc.__class__.__name__}: {exc}", file=sys.stderr)
        return EXIT_ERROR
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        t = summary["totals"]
        print(
            f"已导出 {t['sessions_exported']} 个会话（匹配 {t['sessions_matched']} / 总计 {t['sessions_total']}）"
            f"到 {summary['out_dir']}"
        )
        print(
            f"用户消息 {t['user_messages']} · 助手消息 {t['assistant_messages']} · "
            f"工具调用 {t['tool_calls']} · 跳过事件 {t['events_skipped']} · "
            f"异常事件 {t['malformed_events']}"
        )
        print(f"索引：{Path(summary['out_dir']) / summary['index_file']}")
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
