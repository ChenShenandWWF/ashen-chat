#!/usr/bin/env python3
"""
从公网完整走一遍授权页，看是否 ERR_CONNECTION_CLOSED。

⚠️ 她截图里是 Edge 报 ERR_CONNECTION_CLOSED。
   本地测是 200，所以要确认：是不是只有特定请求模式才会被断。
"""
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CTX = ssl.create_default_context()


def probe(url, ua="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36"):
    req = urllib.request.Request(url)
    req.add_header("User-Agent", ua)
    req.add_header("Accept", "text/html,application/xhtml+xml,*/*;q=0.8")
    try:
        with urllib.request.urlopen(req, timeout=20, context=CTX) as r:
            body = r.read().decode("utf-8", errors="replace")
            return r.status, len(body), body[:120]
    except urllib.error.HTTPError as e:
        return e.code, 0, e.read().decode("utf-8", errors="replace")[:120]
    except Exception as e:
        return None, 0, f"{type(e).__name__}: {e}"


# 复刻她截图里那个 URL 的形状
qs = urllib.parse.urlencode({
    "response_type": "code",
    "client_id": "ach_X1CluOC6jla7HVVkdlMzKTk",
    "redirect_uri": "https://chatgpt.com/connector/oauth/2f9M0w-5GUN8j",
    "scope": "mcp",
    "code_challenge": "wVYKdwFwrh03mY3-pDa0Vj2nRLCX-W8x5dLG",
    "code_challenge_method": "S256",
})

urls = [
    ("授权页 (443)", "https://ashencat.icu/oauth/authorize?" + qs),
    ("授权页 (8443)", "https://ashencat.icu:8443/oauth/authorize?" + qs),
    ("元数据 (443)", "https://ashencat.icu/.well-known/oauth-authorization-server"),
    ("/mcp (443)", "https://ashencat.icu/mcp"),
]

for label, u in urls:
    st, n, preview = probe(u)
    mark = "✅" if st in (200, 400, 401) else "🔴"
    print(f"{mark} {label}")
    print(f"   HTTP {st}  {n} 字符")
    if st != 200:
        print(f"   {preview}")
    print()
