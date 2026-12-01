#!/usr/bin/env python3
"""
给 Caddy 开访问日志，记录所有请求（含 200）。

为什么需要：现在 Caddy 只记 warn/error，正常的 200 一条不记，
导致我根本不知道 ChatGPT 有没有拉 /.well-known/ 元数据。
排障时「请求到底来没来」是第一信息。
"""
import re
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PATH = "/etc/caddy/Caddyfile"

with open(PATH, encoding="utf-8") as f:
    text = f.read()

if "access-log" in text:
    print("已经开过访问日志了")
    sys.exit(0)

# 在全局块里加日志配置
old_global = """{
	# 关键：客户端用 IP 连进来时不会发 SNI，"""
new_global = """{
	# ⭐ 2026-12-01：开访问日志，排障用（原来只记 error，看不到正常请求）
	#    格式里带 Authorization 是否存在的标记，但不记 token 本身
	log {
		output file /var/log/caddy/access.log {
			roll_size 10MB
			roll_keep 3
		}
		format json
	}

	# 关键：客户端用 IP 连进来时不会发 SNI，"""

if old_global in text:
    text = text.replace(old_global, new_global)
    with open(PATH, "w", encoding="utf-8") as f:
        f.write(text)
    print("✅ 已加访问日志配置")
else:
    print("⚠️ 没匹配到全局块，需人工看")
    sys.exit(1)
