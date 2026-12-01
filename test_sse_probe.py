#!/usr/bin/env python3
"""
模拟 ChatGPT 的 GET /mcp（SSE 探活），看实际发生什么。

从 Caddy 日志看到的特征：
  method: GET
  uri: /mcp
  User-Agent: undici
  Accept: text/event-stream
  Mcp-Protocol-Version: 2025-06-18
  Authorization: Bearer <oauth 令牌>
  error: reading: context canceled  (duration 0.001s)
"""
import json
import socket
import ssl
import sys
import time

sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def raw_get(host, port, path, headers, use_tls=True, timeout=10):
    """发原始 HTTP GET，读回前几百字节，看服务器到底发了什么。"""
    sock = socket.create_connection((host, port), timeout=timeout)
    if use_tls:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        sock = ctx.wrap_socket(sock, server_hostname=host)

    req = f"GET {path} HTTP/1.1\r\nHost: {host}\r\n"
    for k, v in headers.items():
        req += f"{k}: {v}\r\n"
    req += "Connection: close\r\n\r\n"
    sock.sendall(req.encode())

    t0 = time.time()
    data = b""
    try:
        while len(data) < 3000:
            try:
                chunk = sock.recv(400)
            except socket.timeout:
                data += b"\n[SOCKET TIMEOUT]"
                break
            if not chunk:
                data += b"\n[EOF]"
                break
            data += chunk
    except socket.timeout:
        data += b"\n[TIMEOUT]"
    elapsed = time.time() - t0
    sock.close()
    return data.decode("utf-8", errors="replace"), elapsed


print("═══ 1. 直连 8801（HTTP/1.1）═══")
h = {
    "Accept": "text/event-stream",
    "User-Agent": "undici",
    "Mcp-Protocol-Version": "2025-06-18",
    "Authorization": "Bearer oa_test_fake",
}
d, t = raw_get("127.0.0.1", 8801, "/mcp", h, use_tls=False, timeout=6)
print(f"  耗时 {t:.2f}s")
print(f"  收到 {len(d)} 字符:")
for line in d.split("\n")[:12]:
    print(f"    {line}")

print("\n═══ 2. 走公网 443（HTTPS/HTTP2）═══")
d2, t2 = raw_get("ashencat.icu", 443, "/mcp", h, use_tls=True, timeout=6)
print(f"  耗时 {t2:.2f}s")
print(f"  收到 {len(d2)} 字符:")
for line in d2.split("\n")[:12]:
    print(f"    {line}")
