#!/usr/bin/env python3
"""看最近 Caddy 收到了哪些请求（精简显示 method / uri / ua）。"""
import json
import subprocess
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

out = subprocess.run(
    ["sudo", "journalctl", "-u", "caddy", "--since", "15 minutes ago",
     "--no-pager", "-o", "cat"],
    capture_output=True, text=True, timeout=30).stdout

rows = []
for line in out.split("\n"):
    line = line.strip()
    if not line.startswith("{"):
        continue
    try:
        d = json.loads(line)
    except Exception:
        continue
    req = d.get("request") or {}
    if not req:
        continue
    hdr = req.get("headers") or {}
    ua = (hdr.get("User-Agent") or ["-"])[0][:30]
    rows.append({
        "ts": d.get("ts", 0),
        "method": req.get("method"),
        "uri": req.get("uri"),
        "ua": ua,
        "ip": req.get("client_ip"),
        "auth": "Y" if hdr.get("Authorization") else "N",
        "err": (d.get("error") or "")[:40],
    })

if not rows:
    print("（15 分钟内没有任何 Caddy 请求日志）")
else:
    print(f"共 {len(rows)} 条：")
    for r in rows:
        print(f"  {r['method']:6} {r['uri'][:40]:42} ua={r['ua']:30} "
              f"auth={r['auth']} {r['err']}")
