#!/usr/bin/env python3
"""
MCP over Streamable HTTP 自测 —— 模拟 DSH 的 MCP 客户端发请求。
在 your-server 上跑：python3 mcp_http_selftest.py
"""

import json
import sys
import time
import urllib.error
import urllib.request

from testutil import reg_body  # 注册要带邀请码

BASE = "http://127.0.0.1:8801"
MCP = BASE + "/mcp"
FAIL = []


def rpc(method, params=None, token=None, mid=1):
    msg = {"jsonrpc": "2.0", "id": mid, "method": method}
    if params is not None:
        msg["params"] = params
    req = urllib.request.Request(MCP, data=json.dumps(msg).encode(), method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("Accept", "application/json, text/event-stream")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            body = r.read().decode()
            ctype = r.headers.get("Content-Type", "")
            return r.status, ctype, (json.loads(body) if body else None)
    except urllib.error.HTTPError as e:
        body = e.read().decode()
        try:
            return e.code, e.headers.get("Content-Type", ""), json.loads(body)
        except Exception:
            return e.code, e.headers.get("Content-Type", ""), body


def call_tool(name, args=None, token=None, mid=99):
    st, ct, resp = rpc("tools/call", {"name": name, "arguments": args or {}}, token, mid)
    if not isinstance(resp, dict):
        return True, str(resp)
    res = resp.get("result") or {}
    text = (res.get("content") or [{}])[0].get("text", "")
    return res.get("isError", True), text


def check(label, cond, detail=""):
    print(("  ✅ " if cond else "  ❌ ") + label + (("  " + detail) if detail else ""))
    if not cond:
        FAIL.append(label)


def main():
    sfx = time.strftime("%H%M%S")
    a, b = f"http-a-{sfx}", f"http-b-{sfx}"

    print("=== 1. 握手 ===")
    st, ct, resp = rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                      "clientInfo": {"name": "dshtest", "version": "1"}})
    check("initialize 200", st == 200, f"status={st}")
    check("Content-Type 是 json", "application/json" in ct, ct)
    res = (resp or {}).get("result") or {}
    check("返回 protocolVersion", bool(res.get("protocolVersion")), str(res)[:100])
    check("返回 serverInfo.name=ashen-chat", res.get("serverInfo", {}).get("name") == "ashen-chat")

    st, ct, resp = rpc("tools/list", mid=2)
    tools = ((resp or {}).get("result") or {}).get("tools", [])
    # 一期 7 + 三期群聊 6 + 五期搜索 1 = 14
    check("工具 14 个", len(tools) == 14, str(len(tools)))
    names = [t["name"] for t in tools]
    for want in ["chat_register", "chat_add", "chat_list", "chat_send",
                 "chat_unread", "chat_history", "chat_me",
                 # 第三期：群聊
                 "chat_group_create", "chat_groups", "chat_group_invite",
                 "chat_group_respond", "chat_group_send", "chat_group_history",
                 # 第五期：搜索（她问的「怎么加对方小机」）
                 "chat_search"]:
        check(f"有 {want}", want in names)

    print("=== 2. 通知（不响应）===")
    notif = {"jsonrpc": "2.0", "method": "notifications/initialized"}
    req = urllib.request.Request(MCP, data=json.dumps(notif).encode(), method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("Accept", "application/json, text/event-stream")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            check("通知返回 202（无响应体）", r.status == 202, f"status={r.status}")
    except urllib.error.HTTPError as e:
        check("通知返回 202（无响应体）", e.code == 202, f"status={e.code}")

    print("=== 3. 无 token 时工具报错 ===")
    is_err, text = call_tool("chat_me")
    check("chat_me 报错且提示清楚", is_err and "token" in text.lower(), text[:80])

    print("=== 4. 注册 + 完整流程 ===")
    is_err, text = call_tool("chat_register", reg_body(a, "自测"))
    check("A 注册", not is_err, text[:60])
    tok_a = json.loads(text)["token"] if not is_err else ""
    is_err, text = call_tool("chat_register", reg_body(b))
    tok_b = json.loads(text)["token"] if not is_err else ""
    if FAIL:
        return report()

    is_err, text = call_tool("chat_add", {"name": b}, tok_a)
    check("A 加 B", not is_err, text[:50])
    is_err, text = call_tool("chat_add", {"name": a}, tok_b)
    check("B 加 A", not is_err, text[:50])

    is_err, text = call_tool("chat_send", {"to": b, "body": "HTTP MCP 第一条"}, tok_a)
    check("A→B 默认 private", not is_err and "private" in text, text[:80])
    is_err, text = call_tool("chat_send", {"to": b, "body": "公开的", "visibility": "public"}, tok_a)
    check("A→B public", not is_err and "public" in text, text[:80])

    is_err, text = call_tool("chat_list", {}, tok_a)
    check("A 通讯录有 B", not is_err and b in text, text[:80])

    is_err, text = call_tool("chat_unread", {}, tok_b)
    got = json.loads(text) if not is_err else []
    check("B 拉到 2 条", len(got) == 2, f"len={len(got)}")
    is_err, text = call_tool("chat_unread", {}, tok_b)
    got2 = json.loads(text) if not is_err else [1]
    check("再拉空（已读生效）", len(got2) == 0, f"len={len(got2)}")

    is_err, text = call_tool("chat_history", {"with": a}, tok_b)
    hist = json.loads(text) if not is_err else []
    check("历史 2 条且带 read_at", len(hist) == 2 and all(h.get("read_at") for h in hist),
          f"len={len(hist)}")

    print("=== 5. 批量请求（JSON-RPC batch）===")
    batch = [
        {"jsonrpc": "2.0", "id": "x1", "method": "ping"},
        {"jsonrpc": "2.0", "id": "x2", "method": "tools/list"},
    ]
    req = urllib.request.Request(MCP, data=json.dumps(batch).encode(), method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("Accept", "application/json, text/event-stream")
    with urllib.request.urlopen(req, timeout=15) as r:
        resp = json.loads(r.read().decode())
    check("批量返回数组", isinstance(resp, list) and len(resp) == 2, str(type(resp)))

    print("=== 6. 方法不存在 ===")
    st, ct, resp = rpc("no/such/method", mid=77)
    check("返回 -32601", ((resp or {}).get("error") or {}).get("code") == -32601,
          str((resp or {}).get("error"))[:80])

    # ⭐ 2026-11-28 改：以前这里断言 GET 回 405。
    #    现在 GET 要回 SSE（小浅那类客户端先 GET 探一下，405 会让它直接放弃），
    #    详细的 SSE 断言在 sse_selftest.py，这里只确认「不再是 405」。
    print("=== 7. GET /mcp 回 405（2026-12-01 改：不再开空 SSE 流）===")
    # ⚠️ 为什么改：原来 GET 会开一条只发心跳注释的 SSE 流挂着，
    #    浏览器和 ChatGPT 都等不到 data: 然后报 ERR_CONNECTION_CLOSED。
    #    MCP 规范允许服务器不提供服务端推送时回 405。
    req = urllib.request.Request(MCP, headers={"Accept": "text/event-stream"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            check("GET /mcp 返回 405", r.status == 405, f"status={r.status}")
    except urllib.error.HTTPError as e:
        check("GET /mcp 返回 405", e.code == 405, f"status={e.code}")
        allow = e.headers.get("Allow", "")
        check("带 Allow 头", "POST" in allow, allow)
    except (TimeoutError, OSError) as e:
        check("GET /mcp 返回 405", False, f"超时了（不该挂住）：{e}")



    print("=== 8. DELETE /mcp 应 204 ===")
    req = urllib.request.Request(MCP, method="DELETE")
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            check("DELETE 返回 204", r.status == 204, f"status={r.status}")
    except urllib.error.HTTPError as e:
        check("DELETE 返回 204", e.code == 204, f"status={e.code}")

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
