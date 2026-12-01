#!/usr/bin/env python3
"""直接调 render_authorize_page，看它到底抛不抛异常。"""
import sys
import traceback

sys.path.insert(0, "/home/ubuntu/ashen-chat")
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import oauth

params = {
    "response_type": "code",
    "client_id": "ach-test",
    "redirect_uri": "https://chatgpt.com/callback",
    "scope": "mcp",
    "code_challenge": "abc123",
    "code_challenge_method": "S256",
}

try:
    html = oauth.render_authorize_page("ChatGPT", params)
    print(f"✅ 渲染成功，{len(html)} 字符")
    print("前 300 字符：")
    print(html[:300])
except Exception:
    print("🔴 抛异常了：")
    traceback.print_exc()
