#!/usr/bin/env python3
"""从公网测 OAuth 元数据，看 ChatGPT 应该拿到什么。"""
import json
import ssl
import sys
import urllib.error
import urllib.request

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CTX = ssl.create_default_context()


def get(url):
    req = urllib.request.Request(url)
    req.add_header("Accept", "application/json")
    req.add_header("User-Agent", "Mozilla/5.0 (Macintosh) Chrome/120 Safari/537.36")
    try:
        with urllib.request.urlopen(req, timeout=15, context=CTX) as r:
            return r.status, r.read().decode(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(), dict(e.headers)
    except Exception as e:
        return None, f"{type(e).__name__}: {e}", {}


for base in ("https://ashencat.icu", "https://ashencat.icu:8443"):
    print(f"═══ {base} ═══")
    for path in ("/.well-known/oauth-authorization-server",
                 "/.well-known/oauth-protected-resource"):
        st, raw, h = get(base + path)
        ct = h.get("Content-Type", "?")
        print(f"  {path}")
        print(f"    HTTP {st}  Content-Type: {ct}")
        if st == 200:
            try:
                d = json.loads(raw)
                print(f"    issuer: {d.get('issuer')}")
                print(f"    registration_endpoint: {d.get('registration_endpoint')}")
            except Exception:
                print(f"    🔴 不是 JSON: {raw[:120]}")
        else:
            print(f"    🔴 {raw[:150]}")
    print()


print("═══ DCR 注册（ChatGPT 第二步会调）═══")
data = json.dumps({
    "client_name": "ChatGPT",
    "redirect_uris": ["https://chatgpt.com/connector/oauth/callback"],
}).encode()
req = urllib.request.Request("https://ashencat.icu/oauth/register", data=data,
                             method="POST")
req.add_header("Content-Type", "application/json")
try:
    with urllib.request.urlopen(req, timeout=15, context=CTX) as r:
        d = json.loads(r.read().decode())
        print(f"  ✅ client_id: {d.get('client_id')}")
        print(f"     auth_method: {d.get('token_endpoint_auth_method')}")
except urllib.error.HTTPError as e:
    print(f"  🔴 HTTP {e.code}: {e.read().decode()[:150]}")
except Exception as e:
    print(f"  🔴 {type(e).__name__}: {e}")
