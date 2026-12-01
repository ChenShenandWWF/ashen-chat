#!/usr/bin/env python3
"""验证公网上的 401 + WWW-Authenticate 头（地址要是公网域名，不能是 127.0.0.1）。"""
import json
import ssl
import sys
import urllib.error
import urllib.request

sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def probe(base, label):
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "chat_me", "arguments": {}}}
    data = json.dumps(body).encode()
    req = urllib.request.Request(base + "/mcp", data=data, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("Authorization", "Bearer oa_fake_expired")
    try:
        with urllib.request.urlopen(req, timeout=15,
                                    context=ssl.create_default_context()) as r:
            st, hdrs = r.status, dict(r.headers)
    except urllib.error.HTTPError as e:
        st, hdrs = e.code, dict(e.headers)
    except Exception as e:
        print(f"  {label}: ❌ {type(e).__name__}: {str(e)[:80]}")
        return False

    auth = next((v for k, v in hdrs.items() if k.lower() == "www-authenticate"), "(无)")
    print(f"  {label}")
    print(f"    状态: {st}")
    print(f"    WWW-Authenticate: {auth}")
    ok = st == 401 and "resource_metadata" in auth and "127.0.0.1" not in auth
    print(f"    {'✅' if ok else '🔴'}"
          + ("" if ok else "  ← 地址里不该出现 127.0.0.1"))
    return ok


print("═══ 公网 401 头检查 ═══")
a = probe("https://ashencat.icu", "443")
print()
b = probe("https://ashencat.icu:8443", "8443")
print()
print("✅ 两个入口都对" if (a and b) else "🔴 有问题")
