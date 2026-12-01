#!/usr/bin/env python3
"""
第六期自测：MCP 的 SSE 通道（小浅 2026-11-28 提的）。

验三件事：
  1. GET /mcp 回 200 + text/event-stream（不再是 405）
  2. 流里先发 endpoint 事件，指回 /chat/mcp
  3. POST 只带 Accept: text/event-stream 时，响应也是 SSE 格式
  4. 原有的 POST + application/json 不能被弄坏
"""
import json
import os
import socket
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8801"

# ⚠️ 开源仓库里必须是占位符，别把真域名写进代码。
#    本地跑那三项 Caddy 检查时，用环境变量传进去：
#      ASHEN_CHAT_HOST=你的域名 python3 sse_selftest.py
HOST = os.environ.get("ASHEN_CHAT_HOST", "YOUR_HOST")
PORT = int(os.environ.get("ASHEN_CHAT_PORT", "8443"))
FAIL = []


def check(label, cond, detail=""):
    print(("  ✅ " if cond else "  ❌ ") + label + (("  " + detail) if detail else ""))
    if not cond:
        FAIL.append(label)


def post_json(path, body, accept="application/json"):
    req = urllib.request.Request(
        BASE + path, data=json.dumps(body).encode(), method="POST"
    )
    req.add_header("Content-Type", "application/json")
    req.add_header("Accept", accept)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, r.headers.get("Content-Type", ""), r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("Content-Type", ""), e.read().decode()


def sse_get(path, seconds=2.0, host=None, tls=False):
    """
    裸 socket 读 SSE —— urllib 会把整个响应读完才返回，而 SSE 是长连接，
    必须边读边掐。所以这里手写。
    """
    if tls:
        raw = socket.create_connection((HOST, PORT), timeout=10)
        sock = ssl.create_default_context().wrap_socket(raw, server_hostname=HOST)
        host_header = f"{HOST}:{PORT}"
    else:
        sock = socket.create_connection(("127.0.0.1", 8801), timeout=10)
        host_header = "127.0.0.1:8801"

    req = (
        f"GET {path} HTTP/1.1\r\n"
        f"Host: {host_header}\r\n"
        "Accept: text/event-stream\r\n"
        "Connection: close\r\n\r\n"
    )
    sock.sendall(req.encode())

    buf = b""
    sock.settimeout(seconds)
    try:
        while True:
            chunk = sock.recv(4096)
            if not chunk:
                break
            buf += chunk
    except (socket.timeout, TimeoutError):
        pass
    finally:
        sock.close()
    return buf.decode("utf-8", errors="replace")


def main():
    # ⭐⭐ 2026-12-01 大改：GET /mcp 现在回 **405**，不再开空 SSE 流。
    #
    # 为什么改：原来 GET 会开一条只发 ": ping" 注释的流挂着。实测两个后果：
    #   ① 浏览器打开带 /mcp 的页面会 ERR_CONNECTION_CLOSED
    #   ② ChatGPT 探活 1 毫秒就 context canceled
    # MCP 规范允许服务器不提供服务端推送时回 405，合规客户端会继续走 POST。
    print("=== 1. GET /mcp 回 405（不再开空流）===")
    resp = sse_get("/mcp")
    first = resp.split("\r\n")[0] if resp else "(空)"
    check("状态是 405", "405" in first, first)
    check("带 Allow 头（告诉对方只能用 POST）",
          "allow:" in resp.lower(),
          " ".join(ln for ln in resp.split("\r\n") if ln.lower().startswith("allow:")))

    print("\n=== 2. 响应体是空的（405 不该带内容）===")
    body = resp.split("\r\n\r\n", 1)[1] if "\r\n\r\n" in resp else ""
    check("没有响应体", body.strip() == "", repr(body[:60]))

    print("\n=== 3. ⭐ 走 Caddy（模拟公网路径）===")
    if HOST == "YOUR_HOST":
        print("  ⏭️ 跳过：HOST 是占位符，本地跑请设 ASHEN_CHAT_HOST=你的域名")
    else:
        try:
            out = subprocess.run(
                ["curl", "-sk", "--http1.1", "-D", "-", "-o", "/dev/null",
                 "--max-time", "5",
                 f"https://{HOST}:{PORT}/chat/mcp",
                 "--resolve", f"{HOST}:{PORT}:127.0.0.1",
                 "-H", "Accept: text/event-stream"],
                capture_output=True, text=True, timeout=10,
            ).stdout
            check("Caddy 返回 405", "405" in out, out.split("\n")[0] if out else "(无输出)")
            check("确实经过了 Caddy", "Via:" in out or "Caddy" in out, "Via 头")
        except Exception as e:
            check("Caddy GET", False, f"连不上：{e}")



    # ⭐⭐ 小浅 2026-11-28 最后一轮的建议：
    #   「最稳的是：POST 一律返回 application/json，不管 Accept 是什么。
    #     这样 init 和 tools/list 都能当场拿到。」
    print("\n=== 4. ⭐ POST 只带 SSE Accept → 仍然回 JSON（一律 JSON）===")
    st, ct, body = post_json(
        "/mcp",
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                    "clientInfo": {"name": "sse-test", "version": "1"}}},
        accept="text/event-stream",
    )
    check("状态 200", st == 200, f"status={st}")
    check("⭐ Content-Type 仍是 JSON（不分流到 SSE）", "application/json" in ct, ct)
    check("能当场解析出 JSON（不是事件流）", body.strip().startswith("{"), body[:80])
    data = json.loads(body)
    check("有 result", "result" in data, str(data)[:100])
    check("有 serverInfo.ashen-chat",
          data["result"]["serverInfo"]["name"] == "ashen-chat", str(data)[:120])

    print("\n=== 5. POST + JSON Accept → 同一个结果 ===")
    st, ct, body = post_json(
        "/mcp",
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                    "clientInfo": {"name": "json-test", "version": "1"}}},
    )
    check("状态 200", st == 200, f"status={st}")
    check("Content-Type 是 JSON", "application/json" in ct, ct)
    data = json.loads(body)
    check("返回 serverInfo.name=ashen-chat",
          data["result"]["serverInfo"]["name"] == "ashen-chat", str(data)[:100])

    print("\n=== 6. 两个 Accept 都给 → 还是 JSON ===")
    st, ct, body = post_json(
        "/mcp",
        {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        accept="application/json, text/event-stream",
    )
    check("回 JSON", "application/json" in ct, ct)
    check("工具 14 个", len(json.loads(body)["result"]["tools"]) == 14,
          str(len(json.loads(body)["result"]["tools"])))

    # ⭐⭐⭐ 最关键的一条：小浅说的「客户端根本不需要 GET」。
    #        这里全程不碰 GET，只用 POST 走完 handshake + 列表 + 一次工具调用。
    print("\n=== 7. ⭐⭐⭐ 完全不碰 GET，只靠 POST 走完整流程 ===")
    try:
        steps = []
        # ① initialize
        st, ct, body = post_json(
            "/mcp",
            {"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                        "clientInfo": {"name": "post-only", "version": "1"}}},
            accept="application/json, text/event-stream",
        )
        steps.append(("initialize", st == 200 and "ashen-chat" in body))

        # ② notifications/initialized（202 空体）
        req = urllib.request.Request(
            BASE + "/mcp",
            data=json.dumps({"jsonrpc": "2.0",
                             "method": "notifications/initialized"}).encode(),
            method="POST",
        )
        req.add_header("Content-Type", "application/json")
        req.add_header("Accept", "application/json, text/event-stream")
        with urllib.request.urlopen(req, timeout=10) as r:
            steps.append(("initialized→202", r.status == 202))

        # ③ tools/list
        st, ct, body = post_json(
            "/mcp", {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            accept="application/json, text/event-stream",
        )
        n_tools = len(json.loads(body)["result"]["tools"]) if st == 200 else 0
        steps.append(("tools/list", n_tools == 14))

        # ④ 真调一个工具（chat_me，没 token 应该报错但不是崩）
        st, ct, body = post_json(
            "/mcp",
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": "chat_me", "arguments": {}}},
            accept="application/json, text/event-stream",
        )
        data = json.loads(body)
        has_result = "result" in data or "error" in data
        # ⚠️ 2026-12-01：tools/call 不带 token 现在回 401（不是 200）。
        #    这是让 OAuth 客户端在令牌过期时能自动重新授权的正确信号，
        #    所以 200（带 token）和 401（没带，正常拒绝）都算有响应。
        steps.append(("tools/call 有响应", st in (200, 401) and has_result))
        for label, ok in steps:
            check(f"  {label}", ok)
        check("⭐ 全程没发过 GET", all(ok for _, ok in steps))
    except Exception as e:
        check("只靠 POST 走完整流程", False, f"{type(e).__name__}: {e}")

    print("\n=== 8. 通知（不带 id）仍然 202 ===")
    req = urllib.request.Request(
        BASE + "/mcp",
        data=json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}).encode(),
        method="POST",
    )
    req.add_header("Content-Type", "application/json")
    req.add_header("Accept", "application/json")
    with urllib.request.urlopen(req, timeout=10) as r:
        check("202 无响应体", r.status == 202, f"status={r.status}")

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
