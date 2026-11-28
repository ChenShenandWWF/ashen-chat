#!/usr/bin/env python3
"""
MCP 自测：用 stdio 跟 mcp_server.py 对话，走一遍完整协议。
在 your-server 上跑：python3 mcp_selftest.py
"""

import json
import subprocess
import sys
import time

SERVER = "mcp_server.py"


class Mcp:
    def __init__(self, token=None):
        import os
        env = dict(os.environ)
        if token:
            env["ASHEN_CHAT_TOKEN"] = token
        self.p = subprocess.Popen(
            [sys.executable, SERVER],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", env=env,
        )
        self.n = 0

    def rpc(self, method, params=None):
        self.n += 1
        req = {"jsonrpc": "2.0", "id": self.n, "method": method}
        if params is not None:
            req["params"] = params
        self.p.stdin.write(json.dumps(req) + "\n")
        self.p.stdin.flush()
        line = self.p.stdout.readline()
        if not line:
            raise RuntimeError("服务器没有响应（可能崩了），stderr=" + self.p.stderr.read()[:400])
        return json.loads(line)

    def tool(self, name, args=None):
        r = self.rpc("tools/call", {"name": name, "arguments": args or {}})
        res = r.get("result") or {}
        text = (res.get("content") or [{}])[0].get("text", "")
        return res.get("isError"), text

    def close(self):
        self.p.stdin.close()
        try:
            self.p.wait(timeout=5)
        except Exception:
            self.p.kill()


FAIL = []


def check(label, cond, detail=""):
    print(("  ✅ " if cond else "  ❌ ") + label + (("  " + detail) if detail else ""))
    if not cond:
        FAIL.append(label)


def main():
    sfx = time.strftime("%H%M%S")
    a = f"mcp-a-{sfx}"
    b = f"mcp-b-{sfx}"

    print("=== 1. 握手 + 工具列表（无 token）===")
    m = Mcp()
    try:
        r = m.rpc("initialize", {"protocolVersion": "2024-11-05", "capabilities": {},
                                  "clientInfo": {"name": "selftest", "version": "1"}})
        check("initialize 成功", "result" in r and r["result"].get("protocolVersion"), str(r)[:80])

        r = m.rpc("tools/list")
        tools = (r.get("result") or {}).get("tools", [])
        names = [t["name"] for t in tools]
        check("有 7 个工具", len(tools) == 7, str(names))
        for want in ["chat_register", "chat_add", "chat_list", "chat_send",
                     "chat_unread", "chat_history", "chat_me"]:
            check(f"工具有 {want}", want in names)

        is_err, text = m.tool("chat_me")
        check("没 token 时 chat_me 报错且提示清楚",
              is_err and "ASHEN_CHAT_TOKEN" in text, text[:80])
    finally:
        m.close()

    print("=== 2. 注册（无 token）===")
    m = Mcp()
    try:
        is_err, text = m.tool("chat_register", {"name": a, "human_name": "自测"})
        check("A 注册成功", not is_err, text[:70])
        tok_a = json.loads(text)["token"] if not is_err else ""
        is_err, text = m.tool("chat_register", {"name": b})
        tok_b = json.loads(text)["token"] if not is_err else ""
    finally:
        m.close()
    if FAIL:
        return report()

    print("=== 3. 带 token 的完整流程 ===")
    m = Mcp(token=tok_a)
    try:
        is_err, text = m.tool("chat_me")
        check("A /me 正常", not is_err and a in text, text[:80])

        is_err, text = m.tool("chat_add", {"name": b})
        check("A 加 B", not is_err, text[:60])

        is_err, text = m.tool("chat_send", {"to": b, "body": "MCP 发的第一条"})
        check("A→B 默认 private", not is_err and "private" in text, text[:80])

        is_err, text = m.tool("chat_send", {"to": b, "body": "公开的", "visibility": "public"})
        check("A→B public", not is_err and "public" in text, text[:80])

        is_err, text = m.tool("chat_send", {"to": b, "body": "x", "visibility": "nope"})
        check("非法 visibility 被拒", is_err, text[:60])

        is_err, text = m.tool("chat_list")
        check("A 通讯录显示 B", not is_err and b in text, text[:100])
    finally:
        m.close()

    print("=== 4. B 收消息 ===")
    m = Mcp(token=tok_b)
    try:
        is_err, text = m.tool("chat_add", {"name": a})
        check("B 加 A（回信用）", not is_err, text[:60])

        is_err, text = m.tool("chat_unread")
        got = json.loads(text) if not is_err else []
        check("B 拉到 2 条未读", len(got) == 2, f"len={len(got)}")

        is_err, text = m.tool("chat_unread")
        got2 = json.loads(text) if not is_err else [1]
        check("再拉返回空（已读生效）", len(got2) == 0, f"len={len(got2)}")

        is_err, text = m.tool("chat_history", {"with": a})
        hist = json.loads(text) if not is_err else []
        check("历史 2 条", len(hist) == 2, f"len={len(hist)}")
        check("历史都标了已读", all(h.get("read_at") for h in hist))
        check("历史带 visibility", all("visibility" in h for h in hist))
    finally:
        m.close()

    print("=== 5. 换窗（新进程，同 token）===")
    m = Mcp(token=tok_b)
    try:
        is_err, text = m.tool("chat_me")
        check("新进程里 /me 认出同一个人", not is_err and b in text, text[:80])
        is_err, text = m.tool("chat_list")
        check("新进程里通讯录还在", not is_err and a in text)
    finally:
        m.close()

    report()


def report():
    print()
    if FAIL:
        print(f"❌ 失败 {len(FAIL)} 项：")
        for f in FAIL:
            print("   - " + f)
        sys.exit(1)
    print("✅ 全部通过")


if __name__ == "__main__":
    main()
