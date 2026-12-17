# -*- coding: utf-8 -*-
"""scix-session-notes 测试：合成 SQLite fixture 复刻真实 schema，不接触真实数据库。"""
from __future__ import annotations

import contextlib
import io
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "session_notes.py"
sys.path.insert(0, str(ROOT / "scripts"))

import session_notes as sn  # noqa: E402


BRAIN_DDL = """
CREATE TABLE sessions (
  id TEXT PRIMARY KEY,
  kind TEXT NOT NULL,
  agent_id TEXT NOT NULL,
  workspace_path TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL,
  parent_session_id TEXT,
  parent_run_id TEXT,
  dispatch_call_id TEXT,
  fork_session_id TEXT,
  fork_boundary INTEGER
);
CREATE TABLE runs (
  id TEXT PRIMARY KEY,
  session_id TEXT NOT NULL REFERENCES sessions(id),
  agent_id TEXT NOT NULL,
  user_text TEXT NOT NULL,
  state TEXT NOT NULL CHECK (state IN ('running','waiting_input','completed','failed','cancelled')),
  error TEXT,
  text_answer TEXT,
  attachments TEXT NOT NULL DEFAULT '[]',
  quote TEXT NOT NULL DEFAULT '[]',
  started_at INTEGER NOT NULL,
  finished_at INTEGER,
  first_seq INTEGER,
  folded_seq INTEGER NOT NULL,
  state_version INTEGER NOT NULL
);
CREATE TABLE events (
  session_id TEXT NOT NULL REFERENCES sessions(id),
  seq INTEGER NOT NULL,
  run_id TEXT NOT NULL,
  type TEXT NOT NULL,
  data TEXT NOT NULL,
  PRIMARY KEY (session_id, seq)
);
"""

CONVERSATIONS_DDL = """
CREATE TABLE conversations (
  id INTEGER PRIMARY KEY,
  scope_key TEXT NOT NULL,
  conversation_id TEXT NOT NULL,
  backend TEXT NOT NULL,
  handle_origin TEXT NOT NULL,
  current_session_id TEXT,
  revision INTEGER NOT NULL DEFAULT 0,
  lifecycle TEXT NOT NULL,
  deleted_at INTEGER,
  created_at INTEGER NOT NULL,
  activity_at INTEGER NOT NULL,
  title TEXT,
  title_source TEXT,
  draft TEXT,
  binding TEXT,
  projection TEXT
);
"""


def ms_of(y: int, m: int, d: int, h: int = 10, mi: int = 0) -> int:
    return int(datetime(y, m, d, h, mi, 0).timestamp() * 1000)


def env(etype: str, seq: int, time_ms, payload) -> str:
    return json.dumps(
        {"type": etype, "seq": seq, "time": time_ms, "data": payload},
        ensure_ascii=False,
    )


def user_payload(text: str, kind: str = "user", blocks=None) -> dict:
    if blocks is None:
        blocks = [{"type": "text", "text": text}]
    return {
        "role": "user",
        "content": blocks,
        "source": {"kind": kind},
        "attachments": [],
        "quote": [],
        "id": "msg-" + str(abs(hash((text, kind))) % 100000),
    }


class Fixture:
    """在临时目录构建 brain.db + conversations.sqlite3。"""

    def __init__(self, base: Path):
        self.base = base
        self.base.mkdir(parents=True, exist_ok=True)
        self.brain_path = base / "brain.db"
        self.conv_path = base / "conversations.sqlite3"
        self.brain = sqlite3.connect(str(self.brain_path))
        self.brain.executescript(BRAIN_DDL)
        self.conv = sqlite3.connect(str(self.conv_path))
        self.conv.executescript(CONVERSATIONS_DDL)

        self.t_a = ms_of(2026, 12, 15)
        self.t_b = ms_of(2026, 12, 16)
        self.t_c = ms_of(2026, 12, 17)
        self.t_d = ms_of(2026, 12, 18)
        self.t_e = ms_of(2026, 12, 19)

        self.sid_a = "11111111-aaaa-4aaa-8aaa-111111111111"
        self.sid_b = "22222222-bbbb-4bbb-8bbb-222222222222"
        self.sid_c = "33333333-cccc-4ccc-8ccc-333333333333"
        self.sid_d = "44444444-dddd-4ddd-8ddd-444444444444"
        self.sid_e = "44444444-eeee-4eee-8eee-555555555555"

        self._add_sessions()
        self._add_conversations()
        self._add_session_a()
        self._add_session_b()
        self._add_session_c()
        self._add_session_d()
        self._add_session_e()
        self.brain.commit()
        self.conv.commit()

    def close(self):
        self.brain.close()
        self.conv.close()

    def add_session(self, sid, created, updated, workspace="D:/demo-workspace"):
        self.brain.execute(
            "insert into sessions(id, kind, agent_id, workspace_path, created_at, updated_at) "
            "values (?, 'user', 'default', ?, ?, ?)",
            (sid, workspace, created, updated),
        )

    def add_run(self, rid, sid, user_text, answer, started, finished):
        self.brain.execute(
            "insert into runs(id, session_id, agent_id, user_text, state, text_answer, "
            "started_at, finished_at, first_seq, folded_seq, state_version) "
            "values (?, ?, 'default', ?, 'completed', ?, ?, ?, 0, 10, 1)",
            (rid, sid, user_text, answer, started, finished),
        )

    def add_conv(self, cid, handle, session_id, title, created, activity, backend="local-brain"):
        self.conv.execute(
            "insert into conversations(id, scope_key, conversation_id, backend, handle_origin, "
            "current_session_id, lifecycle, created_at, activity_at, title) "
            "values (?, 'scope', ?, ?, 'brain', ?, 'committed', ?, ?, ?)",
            (cid, handle, backend, session_id, created, activity, title),
        )

    def add_event(self, sid, seq, etype, payload, time_ms, run_id="run-1"):
        self.brain.execute(
            "insert into events(session_id, seq, run_id, type, data) values (?, ?, ?, ?, ?)",
            (sid, seq, run_id, etype, env(etype, seq, time_ms, payload)),
        )

    def add_raw_event(self, sid, seq, etype, raw_data, run_id="run-1"):
        self.brain.execute(
            "insert into events(session_id, seq, run_id, type, data) values (?, ?, ?, ?, ?)",
            (sid, seq, run_id, etype, raw_data),
        )

    def _add_sessions(self):
        self.add_session(self.sid_a, self.t_a, self.t_a + 120000)
        self.add_session(self.sid_b, self.t_b, self.t_b + 60000)
        self.add_session(self.sid_c, self.t_c, self.t_c + 1000)
        self.add_session(self.sid_d, self.t_d, self.t_d + 30000)
        self.add_session(self.sid_e, self.t_e, self.t_e + 5000)

    def _add_conversations(self):
        self.add_conv(1, "conv-handle-a", self.sid_a, "实验数据整理", self.t_a, self.t_a + 120000)
        self.add_conv(2, "conv-handle-b", self.sid_b, None, self.t_b, self.t_b + 60000)
        self.add_conv(3, "conv-handle-c", self.sid_c, None, self.t_c, self.t_c + 1000)
        self.add_conv(4, "conv-handle-d", self.sid_d, "异常事件：样例 \"引号\"", self.t_d, self.t_d + 30000)
        # 云端会话：没有本地 session_id，不应被导出
        self.add_conv(9, "conv-handle-cloud", None, "云端会话不应导出", self.t_e, self.t_e, backend="cloud-brain")

    def _add_session_a(self):
        sid = self.sid_a
        t = self.t_a
        self.add_run("run-a", sid, "你好，帮我整理实验数据", "已完成。\n\n结论：共 3 组样本。", t, t + 120000)
        self.add_event(sid, 0, "session/end-seed", {}, t)
        self.add_event(sid, 1, "model/selection", {"provider": "scix", "model": "dsflash-high", "reasoningEffort": "high"}, t)
        self.add_event(sid, 2, "turn/start", {"turn": 1}, t)
        self.add_event(sid, 3, "system/message", {"turn": 1, "step": 1, "message": {"role": "system", "content": [{"type": "text", "text": "SYSTEM-PROMPT-TEXT"}]}}, t)
        self.add_event(sid, 4, "user/message", user_payload("CONTEXT-INJECTED-TEXT", kind="runtime-context"), t + 1)
        self.add_event(sid, 5, "user/message", user_payload("你好，帮我整理实验数据"), t + 2)
        self.add_event(sid, 6, "step/start", {"turn": 1, "step": 1}, t + 3)
        self.add_event(sid, 7, "assistant/message", {"turn": 1, "step": 1, "message": {"role": "assistant", "content": [
            {"type": "reasoning", "text": "推理中间内容不得出现"},
            {"type": "text", "text": "好的，先读取文件。"},
            {"type": "tool-call", "id": "call-1", "name": "read", "arguments": "{\"path\": \"data.csv\"}"},
        ], "source": {"kind": "model", "provider": "scix", "model": "dsflash-high"}}}, t + 10)
        self.add_event(sid, 8, "tool/call", {"turn": 1, "step": 1, "callId": "call-1", "name": "read", "arguments": "{\"path\": \"data.csv\"}"}, t + 11)
        self.add_event(sid, 9, "tool/result", {"turn": 1, "step": 1, "message": {"role": "tool", "toolCallId": "call-1", "content": [{"type": "text", "text": "x" * 1200}], "isError": False}}, t + 12)
        self.add_event(sid, 10, "tool/call", {"turn": 1, "step": 1, "callId": "call-2", "name": "pwsh", "arguments": "{\"cmd\": \"ls\"}"}, t + 13)
        self.add_event(sid, 11, "tool/result", {"turn": 1, "step": 1, "message": {"role": "tool", "toolCallId": "call-2", "content": [{"type": "text", "text": "权限不足"}], "isError": True}}, t + 14)
        self.add_event(sid, 12, "assistant/message", {"turn": 1, "step": 2, "message": {"role": "assistant", "content": [
            {"type": "text", "text": "已完成。\n\n结论：共 3 组样本。"},
        ], "source": {"kind": "model", "provider": "scix", "model": "dsflash-high"}}}, t + 20)
        self.add_event(sid, 13, "session/title", {"title": "实验数据整理", "source": {"kind": "user"}}, t + 21)
        self.add_event(sid, 14, "turn/end", {"turn": 1, "reason": {"kind": "completed"}}, t + 22)

    def _add_session_b(self):
        sid = self.sid_b
        t = self.t_b
        self.add_run("run-b", sid, "第一段问题\n\n补充说明", "回答内容：\n- 要点一\n- 要点二", t, t + 60000)
        self.add_event(sid, 0, "model/selection", {"provider": "scix", "model": "kimi-k3.1-pro", "reasoningEffort": None}, t)
        self.add_event(sid, 1, "session/title", {"title": "第二个会话：标题 \"带引号\"", "source": {"kind": "provider"}}, t + 1)
        self.add_event(sid, 2, "user/message", user_payload("", kind="skill-invocation", blocks=[
            {"type": "text", "text": "SKILL-INVOCATION-TEXT"},
        ]), t + 2)
        self.add_event(sid, 3, "user/message", user_payload("", blocks=[
            {"type": "text", "text": "第一段问题"},
            {"type": "text", "text": "补充说明"},
        ]), t + 3)
        self.add_event(sid, 4, "assistant/message", {"turn": 1, "step": 1, "message": {"role": "assistant", "content": [
            {"type": "text", "text": "回答内容：\n- 要点一\n- 要点二"},
        ], "source": {"kind": "model", "provider": "scix", "model": "kimi-k3.1-pro"}}}, t + 10)

    def _add_session_c(self):
        # 空会话：没有 runs，没有 events
        pass

    def _add_session_d(self):
        sid = self.sid_d
        t = self.t_d
        self.add_event(sid, 0, "user/message", user_payload("异常样例消息"), t)
        self.add_event(sid, 1, "assistant/message", {"turn": 1, "step": 1, "message": {"role": "assistant", "content": [
            {"type": "text", "text": "异常样例回答"},
        ], "source": {"kind": "model", "provider": "scix", "model": "dsflash-high"}}}, t + 1)
        self.add_event(sid, 2, "tool/call", {"callId": "orphan-call", "name": "grep", "arguments": {"pattern": "abc"}}, t + 2)
        self.add_event(sid, 3, "tool/result", {"message": {"role": "tool", "toolCallId": "missing-call", "content": [{"type": "text", "text": "孤立结果"}], "isError": False}}, t + 3)
        self.add_event(sid, 4, "user/message", {"role": "user", "source": {"kind": "user"}}, t + 4)
        self.add_event(sid, 5, "assistant/message", {"turn": 1, "step": 1}, t + 5)
        self.add_event(sid, 6, "unknown/event-type", {"foo": "bar"}, t + 6)
        self.add_event(sid, 7, "session/title", {"title": ""}, t + 7)
        self.add_event(sid, 8, "user/message", {"role": "user", "source": {"kind": "user"}, "content": ["裸字符串块", 123, None]}, t + 8)
        self.add_raw_event(sid, 9, "user/message", "not-json-at-all")
        self.add_raw_event(sid, 10, "assistant/message", "[1, 2, 3]")
        self.add_raw_event(sid, 11, "assistant/message", "{\"type\":\"assistant/message\",\"seq\":11,\"time\":1,\"data\":\"not-a-dict\"}")

    def _add_session_e(self):
        sid = self.sid_e
        t = self.t_e
        self.add_run("run-e", sid, "仅存在于 runs 的用户消息", "仅存在于 runs 的回答", t, t + 5000)
        self.add_event(sid, 0, "session/end-seed", {}, t)
        self.add_event(sid, 1, "session/title", {"title": "回退样例", "source": {"kind": "fallback"}}, t + 1)


class SessionNotesTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="scix_notes_test_"))
        self.fx = Fixture(self.tmp / "db")
        self.out = self.tmp / "out"

    def tearDown(self):
        try:
            self.fx.close()
        except Exception:
            pass
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_cli(self, argv):
        buf_out, buf_err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):
            code = sn.main(argv)
        return code, buf_out.getvalue(), buf_err.getvalue()

    def run_json(self, extra=None):
        argv = ["--db", str(self.fx.brain_path), "--out-dir", str(self.out), "--json"]
        if extra:
            argv = argv[:-1] + list(extra) + ["--json"]
        code, out, err = self.run_cli(argv)
        self.assertEqual(code, 0, f"stderr={err}")
        return json.loads(out), err


class TestBasicExport(SessionNotesTestBase):
    def test_export_all_sessions_and_summary(self):
        summary, _ = self.run_json()
        t = summary["totals"]
        self.assertEqual(t["sessions_total"], 5)
        self.assertEqual(t["sessions_matched"], 5)
        self.assertEqual(t["sessions_exported"], 5)
        self.assertEqual(t["user_messages"], 5)
        self.assertEqual(t["assistant_messages"], 5)
        self.assertEqual(t["tool_calls"], 3)  # A:2 + D:1 orphan
        self.assertEqual(t["malformed_events"], 2)
        self.assertTrue(summary["db"]["snapshot_used"])
        self.assertEqual(summary["index_file"], "index.md")
        self.assertTrue((self.out / "index.md").is_file())
        by_id = {s["session_id"]: s for s in summary["sessions"]}
        self.assertEqual(by_id[self.fx.sid_a]["source"], "events")
        self.assertEqual(by_id[self.fx.sid_e]["source"], "runs")
        self.assertEqual(by_id[self.fx.sid_c]["user_messages"], 0)
        for s in summary["sessions"]:
            self.assertTrue((self.out / s["file"]).is_file())

    def test_json_summary_contains_no_titles_or_content(self):
        summary, _ = self.run_json()
        raw = json.dumps(summary, ensure_ascii=False)
        for forbidden in (
            "实验数据整理",
            "你好，帮我整理实验数据",
            "异常样例",
            "回指样例",
            "回退样例",
            "推理中间内容",
            "CONTEXT-INJECTED-TEXT",
            "SKILL-INVOCATION-TEXT",
            "D:/demo-workspace",
        ):
            self.assertNotIn(forbidden, raw)

    def test_index_lists_sessions_desc(self):
        self.run_json()
        index = (self.out / "index.md").read_text(encoding="utf-8")
        self.assertIn("玻尔对话归档索引", index)
        self.assertIn("导出 5 / 匹配 5 / 总计 5", index)
        # 最近活跃的 E 应排在 D 前；云端占位会话不出现
        self.assertNotIn("云端会话不应导出", index)
        pos_e = index.index("回退样例")
        pos_d = index.index("异常事件：样例")
        self.assertLess(pos_e, pos_d)

    def test_session_a_markdown(self):
        summary, _ = self.run_json()
        f = next(s["file"] for s in summary["sessions"] if s["session_id"] == self.fx.sid_a)
        md = (self.out / f).read_text(encoding="utf-8")
        self.assertTrue(md.startswith("---\n"))
        self.assertIn('title: "实验数据整理"', md)
        self.assertIn(f'session_id: "{self.fx.sid_a}"', md)
        self.assertIn('provider: "scix"', md)
        self.assertIn('model: "dsflash-high"', md)
        self.assertIn('reasoning_effort: "high"', md)
        self.assertIn("tools_included: false", md)
        self.assertIn("## 用户 · ", md)
        self.assertIn("你好，帮我整理实验数据", md)
        self.assertIn("好的，先读取文件。", md)
        self.assertEqual(md.count("## 助手 · "), 2)
        self.assertIn("## 助手 · ", md)
        self.assertIn("已完成。\n\n结论：共 3 组样本。", md)
        # 默认不包含推理、系统提示、注入上下文、工具调用
        self.assertNotIn("推理中间内容不得出现", md)
        self.assertNotIn("SYSTEM-PROMPT-TEXT", md)
        self.assertNotIn("CONTEXT-INJECTED-TEXT", md)
        self.assertNotIn("> 工具调用", md)

    def test_session_b_chinese_and_title_from_event(self):
        summary, _ = self.run_json()
        f = next(s["file"] for s in summary["sessions"] if s["session_id"] == self.fx.sid_b)
        md = (self.out / f).read_text(encoding="utf-8")
        self.assertIn('# 第二个会话：标题 "带引号"', md)
        self.assertIn("第一段问题\n\n补充说明", md)
        self.assertIn("回答内容：\n- 要点一\n- 要点二", md)
        self.assertNotIn("SKILL-INVOCATION-TEXT", md)
        self.assertIn('model: "kimi-k3.1-pro"', md)
        self.assertNotIn("reasoning_effort:", md)

    def test_session_c_empty(self):
        summary, _ = self.run_json()
        f = next(s["file"] for s in summary["sessions"] if s["session_id"] == self.fx.sid_c)
        md = (self.out / f).read_text(encoding="utf-8")
        self.assertIn("# 未命名会话", md)
        self.assertIn("空会话", md)
        self.assertIn("user_messages: 0", md)

    def test_session_d_anomalies_do_not_crash(self):
        summary, _ = self.run_json(["--with-tools"])
        s = next(x for x in summary["sessions"] if x["session_id"] == self.fx.sid_d)
        self.assertEqual(s["malformed_events"], 2)
        md = (self.out / s["file"]).read_text(encoding="utf-8")
        self.assertIn("异常样例消息", md)
        self.assertIn("裸字符串块", md)
        self.assertIn("未找到结果", md)
        self.assertIn("未知工具", md)
        self.assertIn("输出 4 字符", md)
        self.assertEqual(s["user_messages"], 2)
        # 标题来自 conversations，冒号与引号正确转义
        self.assertIn('异常事件：样例 \\"引号\\"', md)

    def test_session_e_runs_fallback(self):
        summary, _ = self.run_json()
        s = next(x for x in summary["sessions"] if x["session_id"] == self.fx.sid_e)
        self.assertEqual(s["source"], "runs")
        md = (self.out / s["file"]).read_text(encoding="utf-8")
        self.assertIn("仅存在于 runs 的用户消息", md)
        self.assertIn("仅存在于 runs 的回答", md)
        self.assertIn("回退样例", md)
        self.assertIn("runs 表回退生成", md)


class TestOptions(SessionNotesTestBase):
    def test_with_tools_and_include_context(self):
        summary, _ = self.run_json(["--with-tools", "--include-context"])
        f = next(s["file"] for s in summary["sessions"] if s["session_id"] == self.fx.sid_a)
        md = (self.out / f).read_text(encoding="utf-8")
        self.assertIn("tools_included: true", md)
        self.assertIn("工具调用 `read`", md)
        self.assertIn("成功，输出 1200 字符", md)
        self.assertIn("工具调用 `pwsh`", md)
        self.assertIn("失败，输出 4 字符", md)
        self.assertIn("权限不足", md)
        self.assertIn("## 上下文（runtime-context）", md)
        self.assertIn("CONTEXT-INJECTED-TEXT", md)
        self.assertNotIn("推理中间内容不得出现", md)
        self.assertNotIn("SYSTEM-PROMPT-TEXT", md)

    def test_include_context_shows_skill_invocation(self):
        summary, _ = self.run_json(["--include-context"])
        s = next(x for x in summary["sessions"] if x["session_id"] == self.fx.sid_b)
        md = (self.out / s["file"]).read_text(encoding="utf-8")
        self.assertIn("## 上下文（skill-invocation）", md)
        self.assertIn("SKILL-INVOCATION-TEXT", md)
        self.assertEqual(
            next(x for x in summary["sessions"] if x["session_id"] == self.fx.sid_b)["user_messages"], 1
        )

    def test_since_filter(self):
        summary, _ = self.run_json(["--since", "2026-12-18"])
        self.assertEqual(summary["totals"]["sessions_matched"], 2)
        self.assertEqual(summary["totals"]["sessions_exported"], 2)
        ids = {s["session_id"] for s in summary["sessions"]}
        self.assertEqual(ids, {self.fx.sid_d, self.fx.sid_e})
        summary, _ = self.run_json(["--since", "2030-01-01"])
        self.assertEqual(summary["totals"]["sessions_exported"], 0)
        index = (self.out / "index.md").read_text(encoding="utf-8")
        self.assertIn("没有匹配的会话", index)

    def test_limit_and_since_combo(self):
        summary, _ = self.run_json(["--limit", "1"])
        self.assertEqual(summary["totals"]["sessions_exported"], 1)
        self.assertEqual(summary["totals"]["sessions_matched"], 5)
        self.assertEqual(summary["sessions"][0]["session_id"], self.fx.sid_e)
        summary, _ = self.run_json(["--since", "2026-12-16", "--limit", "2"])
        self.assertEqual(summary["totals"]["sessions_exported"], 2)
        ids = {s["session_id"] for s in summary["sessions"]}
        self.assertEqual(ids, {self.fx.sid_d, self.fx.sid_e})

    def test_session_id_full_prefix_and_handle(self):
        summary, _ = self.run_json(["--session-id", self.fx.sid_a])
        self.assertEqual(summary["totals"]["sessions_exported"], 1)
        self.assertEqual(summary["sessions"][0]["session_id"], self.fx.sid_a)
        summary, _ = self.run_json(["--session-id", "11111111"])
        self.assertEqual(summary["sessions"][0]["session_id"], self.fx.sid_a)
        summary, _ = self.run_json(["--session-id", "conv-handle-a"])
        self.assertEqual(summary["sessions"][0]["session_id"], self.fx.sid_a)

    def test_session_id_errors(self):
        code, _, err = self.run_cli(["--db", str(self.fx.brain_path), "--out-dir", str(self.out), "--session-id", "44444444"])
        self.assertEqual(code, 2)
        self.assertIn("匹配到", err)
        code, _, err = self.run_cli(["--db", str(self.fx.brain_path), "--out-dir", str(self.out), "--session-id", "deadbeef"])
        self.assertEqual(code, 2)
        self.assertIn("未找到会话", err)

    def test_bad_arguments(self):
        code, _, err = self.run_cli(["--db", str(self.fx.brain_path), "--out-dir", str(self.out), "--since", "not-a-date"])
        self.assertEqual(code, 2)
        self.assertIn("--since", err)
        code, _, err = self.run_cli(["--db", str(self.fx.brain_path), "--out-dir", str(self.out), "--limit", "0"])
        self.assertEqual(code, 2)
        self.assertIn("--limit", err)

    def test_human_output_has_no_content(self):
        code, out, err = self.run_cli(["--db", str(self.fx.brain_path), "--out-dir", str(self.out)])
        self.assertEqual(code, 0, err)
        self.assertIn("已导出 5 个会话", out)
        self.assertNotIn("实验数据整理", out)
        self.assertNotIn("你好，帮我整理实验数据", out)

    def test_auto_discovered_db_dir_argument(self):
        code, out, err = self.run_cli(["--db", str(self.fx.brain_path.parent), "--out-dir", str(self.out), "--json"])
        self.assertEqual(code, 0, err)
        summary = json.loads(out)
        self.assertEqual(summary["totals"]["sessions_exported"], 5)
        self.assertEqual(summary["db"]["conversations"], "conversations.sqlite3")


class TestErrorsAndVariants(SessionNotesTestBase):
    def test_missing_db_returns_2(self):
        code, _, err = self.run_cli(["--db", str(self.tmp / "nope" / "brain.db"), "--out-dir", str(self.out)])
        self.assertEqual(code, 2)
        self.assertIn("未找到会话内容库", err)

    def test_not_a_sqlite_file_returns_3(self):
        bad = self.tmp / "bad.db"
        bad.write_text("this is not sqlite", encoding="utf-8")
        code, _, err = self.run_cli(["--db", str(bad), "--out-dir", str(self.out)])
        self.assertEqual(code, 3)
        self.assertIn("结构不兼容", err)

    def test_missing_tables_returns_3(self):
        empty = self.tmp / "empty.db"
        con = sqlite3.connect(str(empty))
        con.execute("create table foo(a int)")
        con.commit()
        con.close()
        code, _, err = self.run_cli(["--db", str(empty), "--out-dir", str(self.out)])
        self.assertEqual(code, 3)
        self.assertIn("sessions", err)

    def test_events_missing_columns_returns_3(self):
        db = self.tmp / "broken_events.db"
        con = sqlite3.connect(str(db))
        con.executescript(
            "create table sessions(id text primary key);"
            "create table events(session_id text, seq integer, type text);"
        )
        con.commit()
        con.close()
        code, _, err = self.run_cli(["--db", str(db), "--out-dir", str(self.out)])
        self.assertEqual(code, 3)
        self.assertIn("data", err)

    def test_sessions_missing_optional_columns(self):
        db = self.tmp / "minimal.db"
        con = sqlite3.connect(str(db))
        con.executescript(
            "create table sessions(id text primary key, created_at integer);"
            "create table events(session_id text, seq integer, type text, data text);"
        )
        t = ms_of(2026, 12, 15)
        con.execute("insert into sessions(id, created_at) values ('min-1', ?)", (t,))
        con.execute(
            "insert into events(session_id, seq, type, data) values ('min-1', 1, 'user/message', ?)",
            (env("user/message", 1, t, user_payload("最小 schema 消息")),),
        )
        con.commit()
        con.close()
        code, out, err = self.run_cli(["--db", str(db), "--out-dir", str(self.out), "--json"])
        self.assertEqual(code, 0, err)
        summary = json.loads(out)
        self.assertEqual(summary["totals"]["sessions_exported"], 1)
        md = (self.out / summary["sessions"][0]["file"]).read_text(encoding="utf-8")
        self.assertIn("最小 schema 消息", md)
        self.assertIn("# 未命名会话", md)

    def test_missing_conversations_db_still_works(self):
        alt = self.tmp / "brain_only"
        alt.mkdir()
        shutil.copy2(self.fx.brain_path, alt / "brain.db")
        code, out, err = self.run_cli(["--db", str(alt / "brain.db"), "--out-dir", str(self.out), "--json"])
        self.assertEqual(code, 0, err)
        summary = json.loads(out)
        self.assertEqual(summary["totals"]["sessions_exported"], 5)
        self.assertIsNone(summary["db"]["conversations"])
        md = next(
            (self.out / s["file"]).read_text(encoding="utf-8")
            for s in summary["sessions"]
            if s["session_id"] == self.fx.sid_b
        )
        self.assertIn('第二个会话：标题 "带引号"', md)

    def test_unknown_timestamp_is_graceful(self):
        db = self.tmp / "weird_ts.db"
        con = sqlite3.connect(str(db))
        con.executescript(
            "create table sessions(id text primary key, created_at, updated_at);"
            "create table events(session_id text, seq integer, type text, data text);"
        )
        con.execute("insert into sessions(id, created_at, updated_at) values ('w-1', 'oops', 0)")
        con.execute(
            "insert into events(session_id, seq, type, data) values ('w-1', 1, 'user/message', ?)",
            (json.dumps({"type": "user/message", "data": user_payload("坏时间样例")}, ensure_ascii=False),),
        )
        con.commit()
        con.close()
        code, out, err = self.run_cli(["--db", str(db), "--out-dir", str(self.out), "--json"])
        self.assertEqual(code, 0, err)
        summary = json.loads(out)
        self.assertTrue(summary["sessions"][0]["file"].startswith("unknown-date_"))
        md = (self.out / summary["sessions"][0]["file"]).read_text(encoding="utf-8")
        self.assertIn("未知", md)
        self.assertIn("坏时间样例", md)

    def test_original_database_not_modified(self):
        before = {
            p.name: (p.read_bytes(), p.stat().st_mtime_ns)
            for p in self.fx.brain_path.parent.iterdir()
            if p.is_file()
        }
        self.run_json(["--with-tools"])
        after = {
            p.name: (p.read_bytes(), p.stat().st_mtime_ns)
            for p in self.fx.brain_path.parent.iterdir()
            if p.is_file()
        }
        self.assertEqual(set(before), set(after))
        for name in before:
            self.assertEqual(before[name], after[name], f"{name} 被修改")
        for suffix in ("-wal", "-shm", "-journal"):
            self.assertFalse((self.fx.brain_path.parent / ("brain.db" + suffix)).exists())

    def test_wal_snapshot_reads_uncheckpointed_data(self):
        alt = self.tmp / "wal_db"
        alt.mkdir()
        db = alt / "brain.db"
        con = sqlite3.connect(str(db))
        con.execute("pragma journal_mode=WAL")
        con.execute("pragma wal_autocheckpoint=0")
        con.executescript(
            "create table sessions(id text primary key, created_at integer, updated_at integer);"
            "create table events(session_id text, seq integer, type text, data text);"
        )
        t = ms_of(2026, 12, 15)
        con.execute("insert into sessions(id, created_at, updated_at) values ('wal-1', ?, ?)", (t, t))
        con.execute(
            "insert into events(session_id, seq, type, data) values ('wal-1', 1, 'user/message', ?)",
            (env("user/message", 1, t, user_payload("WAL 快照里的消息")),),
        )
        con.commit()
        # 保持连接打开，确保数据只存在于 -wal 中
        self.assertTrue(Path(str(db) + "-wal").exists())
        try:
            code, out, err = self.run_cli(["--db", str(db), "--out-dir", str(self.out), "--json"])
            self.assertEqual(code, 0, err)
            summary = json.loads(out)
            self.assertEqual(summary["totals"]["sessions_exported"], 1)
            md = (self.out / summary["sessions"][0]["file"]).read_text(encoding="utf-8")
            self.assertIn("WAL 快照里的消息", md)
        finally:
            con.close()


class TestCliEntry(unittest.TestCase):
    def test_help_subprocess(self):
        proc = subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "--help"],
            capture_output=True,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", errors="replace"))
        out = proc.stdout.decode("utf-8", errors="replace")
        for flag in ("--db", "--out-dir", "--since", "--limit", "--session-id", "--with-tools", "--json"):
            self.assertIn(flag, out)

    def test_version_subprocess(self):
        proc = subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "--version"],
            capture_output=True,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0)
        self.assertIn("scix-session-notes", proc.stdout.decode("utf-8", errors="replace"))

    def test_parse_since_variants(self):
        self.assertIsInstance(sn.parse_since("2026-12-15"), int)
        self.assertIsInstance(sn.parse_since("2026-12-15 10:30"), int)
        self.assertIsInstance(sn.parse_since("2026-12-15T10:30:00+08:00"), int)
        self.assertIsInstance(sn.parse_since("2026-12-15T02:30:00Z"), int)
        with self.assertRaises(ValueError):
            sn.parse_since("")
        with self.assertRaises(ValueError):
            sn.parse_since("2026/12/15 oops")


if __name__ == "__main__":
    unittest.main()
