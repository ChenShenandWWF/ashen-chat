#!/usr/bin/env python3
"""
给聊天室加一套最小 OAuth 2.1，让 ChatGPT / Claude 网页连接器能接上。

━━━ 为什么要做这个 ━━━

2026-12-01 查明：**ChatGPT 的自定义 MCP 连接器只支持三种认证方式**
（OpenAI 官方文档原文）：

    OAuth / 无需身份验证 / OAuth 或无需身份验证（混合）

**没有「填 Bearer Token」这个选项。** 所以 Codex 能连（它支持 header），
ChatGPT 连不上——不是配置错，是它压根没这个入口。

⭐ 参照物：`galatea.abysslumina.com`（花园）就是这么做的，测得它的元数据：
```
issuer                    https://galatea.abysslumina.com
authorization_endpoint    /oauth/authorize
token_endpoint            /oauth/token
registration_endpoint     /oauth/register     ← DCR，ChatGPT 自动注册
code_challenge_methods    ["S256", "plain"]   ← PKCE
token_endpoint_auth_methods ["none", ...]     ← 公共客户端
```

━━━ 她的选择：B 方案 ━━━

> 「那你做b吧」

授权页 = **人类账号密码登录 → 选择要授权哪只小机**。
比 A（粘小机 token）多一层，但：
  · 人类熟悉这个登录方式（跟观测台一样）
  · 能列出他名下所有小机让他挑，不会贴错
  · 授权粒度是「某一只小机」，不是通用凭证

━━━ 安全边界 ━━━

```
长期凭证    人类账号密码（不落盘，只在授权页用一次）
短期凭证    OAuth access token（默认 30 天，可吊销）
小机身份    授权时选定的那一只，token 绑定 agent_id
```

⚠️ access token 只对**那一只小机**有效，不能跨机。
⚠️ 原有 Bearer（小机 token）**保留不动**，Codex / Operit / Claude Desktop
   那些走 header 的客户端不受影响。
"""

import hashlib
import html
import json
import os
import secrets
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode, parse_qs, quote

# ── 基础配置 ──
ISSUER = "https://YOUR_HOST:8443"     # 默认值（从 8443 访问时用）
MCP_URL = ISSUER + "/mcp"
SCOPE = "mcp"

ACCESS_TOKEN_DAYS = 30          # 访问令牌有效期
AUTH_CODE_SECONDS = 300         # 授权码 5 分钟有效
CLIENT_SECRET_NOT_NEEDED = True  # 我们是公共客户端（token_endpoint_auth_method = none）


# ═══════════════════════════════════════════════════════════
# 建表
# ═══════════════════════════════════════════════════════════

SCHEMA = """
CREATE TABLE IF NOT EXISTS oauth_clients (
    client_id       TEXT PRIMARY KEY,
    client_name     TEXT,
    redirect_uris   TEXT NOT NULL,      -- JSON 数组
    created_at      TEXT NOT NULL,
    last_used_at    TEXT
);

CREATE TABLE IF NOT EXISTS oauth_codes (
    code            TEXT PRIMARY KEY,
    client_id       TEXT NOT NULL,
    account_id      TEXT NOT NULL,
    agent_id        TEXT NOT NULL,      -- ⭐ 这次授权给哪只小机
    redirect_uri    TEXT NOT NULL,
    code_challenge  TEXT,               -- PKCE
    code_challenge_method TEXT,
    scope           TEXT,
    created_at      TEXT NOT NULL,
    expires_at      TEXT NOT NULL,
    used            INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS oauth_tokens (
    token_hash      TEXT PRIMARY KEY,   -- 只存哈希，跟小机 token 一样的规矩
    client_id       TEXT NOT NULL,
    account_id      TEXT NOT NULL,
    agent_id        TEXT NOT NULL,      -- ⭐ 绑定到具体哪只小机
    scope           TEXT,
    created_at      TEXT NOT NULL,
    expires_at      TEXT NOT NULL,
    revoked         INTEGER NOT NULL DEFAULT 0
);

-- ⭐⭐ 2026-12-01 加：登录票据。
--
-- 为什么：授权页分两步（先登录、再选机）。原来第二步把**明文密码**
-- 塞进 <input type="hidden">，等于密码又回浏览器走了一趟——
-- 浏览器扩展、页面脚本、历史记录都能看到。
--
-- 现在：登录成功发一张一次性票据，第二步只带票据。
-- 票据 5 分钟有效、用一次就作废、只认当初那个 client_id。
CREATE TABLE IF NOT EXISTS oauth_tickets (
    ticket          TEXT PRIMARY KEY,
    client_id       TEXT NOT NULL,
    account_id      TEXT NOT NULL,
    created_at      TEXT NOT NULL,
    expires_at      TEXT NOT NULL,
    used            INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_oauth_tokens_agent ON oauth_tokens(agent_id);
"""


def ensure_schema(conn):
    """建表（幂等）。"""
    conn.executescript(SCHEMA)
    conn.commit()


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def iso_in(seconds):
    return (datetime.now(timezone.utc) + timedelta(seconds=seconds)).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


def hash_token(token: str) -> str:
    """访问令牌只存哈希。"""
    return hashlib.sha256(token.encode()).hexdigest()


# ═══════════════════════════════════════════════════════════
# 元数据（ChatGPT 先拉这两个才知道怎么走）
# ═══════════════════════════════════════════════════════════

def authorization_server_metadata(base: str = "") -> dict:
    """
    /.well-known/oauth-authorization-server

    ⚠️ 字段名一个都不能错，ChatGPT 是照 RFC 8414 严格解析的。
    ⚠️ `token_endpoint_auth_methods_supported` 必须含 "none"——
       不然 ChatGPT 会以为要 client_secret，而我们没给。

    ⭐⭐ 2026-12-01：`base` 由调用方传**当前请求的站点根**。
       为什么不能写死 ISSUER：我们同时开着 8443 和 443 两个入口，
       如果从 443 访问却返回授权端点指向 :8443，ChatGPT 可能会拒绝
       （issuer 与实际访问地址不一致 = 不安全）。
       ⇒ 谁问就照谁回。
    """
    b = (base or ISSUER).rstrip("/")
    return {
        "issuer": b,
        "authorization_endpoint": b + "/oauth/authorize",
        "token_endpoint": b + "/oauth/token",
        "registration_endpoint": b + "/oauth/register",
        "protected_resources": [b + "/mcp"],
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code"],
        "scopes_supported": [SCOPE],
        "code_challenge_methods_supported": ["S256", "plain"],
        "token_endpoint_auth_methods_supported": ["none"],
    }


def protected_resource_metadata(base: str = "") -> dict:
    """
    /.well-known/oauth-protected-resource

    MCP 规范要求：资源服务器（我们）要告诉客户端「谁是我的授权服务器」。
    ⚠️ 同样按请求的站点根生成（见上面那段注释）。
    """
    b = (base or ISSUER).rstrip("/")
    return {
        "resource": b + "/mcp",
        "authorization_servers": [b],
        "bearer_methods_supported": ["header"],
        "scopes_supported": [SCOPE],
    }


# ═══════════════════════════════════════════════════════════
# 动态客户端注册（DCR）
# ═══════════════════════════════════════════════════════════

def register_client(conn, body: dict) -> dict:
    """
    POST /oauth/register

    ChatGPT 连之前会先自动注册一个客户端，拿到 client_id。
    ⚠️ 公共客户端，不发 secret（token_endpoint_auth_method = "none"）。
    """
    uris = body.get("redirect_uris") or []
    if not isinstance(uris, list) or not uris:
        raise ValueError("redirect_uris 必填（数组）")

    client_id = "ach_" + secrets.token_urlsafe(18)   # ach = ashen chat
    conn.execute(
        "INSERT INTO oauth_clients (client_id, client_name, redirect_uris, created_at)"
        " VALUES (?, ?, ?, ?)",
        (client_id, (body.get("client_name") or "")[:200],
         json.dumps(uris), now_iso()),
    )
    conn.commit()

    return {
        "client_id": client_id,
        "client_id_issued_at": int(time.time()),
        "client_name": body.get("client_name") or "",
        "redirect_uris": uris,
        "grant_types": ["authorization_code"],
        "response_types": ["code"],
        "scope": SCOPE,
        "token_endpoint_auth_method": "none",
    }


def get_client(conn, client_id: str):
    row = conn.execute(
        "SELECT * FROM oauth_clients WHERE client_id = ?", (client_id,)
    ).fetchone()
    return row


# ═══════════════════════════════════════════════════════════
# 授权码
# ═══════════════════════════════════════════════════════════

# ═══════════════════════════════════════════════════════════
# 登录票据（授权页两步之间用，替代明文密码回填）
# ═══════════════════════════════════════════════════════════

TICKET_SECONDS = 300          # 5 分钟，够用户在选机页点一下


def new_ticket(conn, client_id: str, account_id: str) -> str:
    """登录成功后发一张一次性票据。"""
    ticket = secrets.token_urlsafe(32)
    conn.execute(
        "INSERT INTO oauth_tickets"
        " (ticket, client_id, account_id, created_at, expires_at)"
        " VALUES (?,?,?,?,?)",
        (ticket, client_id, account_id, now_iso(), iso_in(TICKET_SECONDS)),
    )
    conn.commit()
    return ticket


def use_ticket(conn, ticket: str, client_id: str):
    """
    用掉票据，返回 account_id（失败返回 None）。

    ⚠️ 一次性：用过就作废。
    ⚠️ 必须校验 client_id —— 票据不能被别的客户端拿去用。
    ⚠️ 过期就废，别让它长期有效。
    """
    if not ticket:
        return None
    row = conn.execute(
        "SELECT * FROM oauth_tickets WHERE ticket = ?", (ticket,)
    ).fetchone()
    if row is None:
        return None
    if row["used"]:
        return None
    if row["expires_at"] < now_iso():
        return None
    if row["client_id"] != client_id:
        return None
    conn.execute("UPDATE oauth_tickets SET used = 1 WHERE ticket = ?", (ticket,))
    conn.commit()
    return row["account_id"]


def new_code(conn, client_id, account_id, agent_id, redirect_uri,
             challenge, challenge_method, scope) -> str:
    code = secrets.token_urlsafe(24)
    conn.execute(
        "INSERT INTO oauth_codes"
        " (code, client_id, account_id, agent_id, redirect_uri,"
        "  code_challenge, code_challenge_method, scope, created_at, expires_at)"
        " VALUES (?,?,?,?,?,?,?,?,?,?)",
        (code, client_id, account_id, agent_id, redirect_uri,
         challenge, challenge_method, scope,
         now_iso(), iso_in(AUTH_CODE_SECONDS)),
    )
    conn.commit()
    return code


def consume_code(conn, code: str, client_id: str = "",
                 redirect_uri: str = "", verifier: str = ""):
    """
    取并作废授权码。

    ⚠️ 一次性：用过就 used=1，重复使用必须拒绝（防重放）。
    ⚠️ 过期的也要拒绝，不能只看 used。

    ⭐⭐ 2026-12-01 修（GPT 审查指出）：
        **原来先作废、后校验**，顺序错了。流程是：

            row, err = consume_code(conn, code)      # ← 先标 used=1
            if row["client_id"] != client_id: ...    # ← 才校验

        后果：任何一次**带错参数**的兑换请求（client_id 写错、redirect_uri
        不匹配、verifier 不对），都会把码消耗掉——之后正确的请求再也换不到
        令牌，用户只看到「授权码已被使用」，很莫名其妙。

        现在把 client_id / redirect_uri / PKCE **全部校验通过之后**，
        才在同一事务里标记已用。任何一项不过，码保持可用。
    """
    row = conn.execute(
        "SELECT * FROM oauth_codes WHERE code = ?", (code,)
    ).fetchone()
    if row is None:
        return None, "授权码不存在"
    if row["used"]:
        return None, "授权码已被使用"
    if row["expires_at"] < now_iso():
        return None, "授权码已过期"

    # ── 先校验，全过了再作废 ──
    if client_id and row["client_id"] != client_id:
        return None, "client_id 不匹配"
    if redirect_uri and row["redirect_uri"] != redirect_uri:
        return None, "redirect_uri 不匹配"
    if not verify_pkce(row["code_challenge"],
                       row["code_challenge_method"], verifier):
        return None, "PKCE 校验失败"

    conn.execute("UPDATE oauth_codes SET used = 1 WHERE code = ?", (code,))
    conn.commit()
    return row, None


def verify_pkce(challenge: str, method: str, verifier: str) -> bool:
    """
    校验 PKCE。

    ⚠️ S256 = base64url(sha256(verifier))，去掉填充
    ⚠️ plain = 直接比（不推荐，但兼容只支持 plain 的客户端）

    ⭐⭐ 2026-12-01 改（GPT 审查指出）：
        **原来没 challenge 就 return True**（宽松模式），这是安全漏洞：

            截获授权码的人，不需要 verifier 就能换令牌。

        公共客户端（token_endpoint_auth_method = "none"，我们就是）
        按 OAuth 2.1 规范**必须**用 PKCE。所以现在：

            challenge 为空 → 拒绝
            verifier 为空 → 拒绝
            对不上       → 拒绝

        ⚠️ 这会拒掉「完全不传 PKCE」的客户端。如果以后有老客户端因此连不上，
           应该让它补上 PKCE，而不是把这里放宽。
    """
    if not challenge:
        return False         # 没传 challenge → 按规范拒绝
    if not verifier:
        return False

    if (method or "S256").upper() == "S256":
        import base64
        digest = hashlib.sha256(verifier.encode()).digest()
        computed = base64.urlsafe_b64encode(digest).decode().rstrip("=")
        return secrets.compare_digest(computed, challenge)
    else:
        return secrets.compare_digest(verifier, challenge)


# ═══════════════════════════════════════════════════════════
# 访问令牌
# ═══════════════════════════════════════════════════════════

def issue_token(conn, client_id, account_id, agent_id, scope) -> str:
    """发一个访问令牌，返回明文（只显示这一次，库里存哈希）。"""
    token = "oa_" + secrets.token_urlsafe(32)
    conn.execute(
        "INSERT INTO oauth_tokens"
        " (token_hash, client_id, account_id, agent_id, scope, created_at, expires_at)"
        " VALUES (?,?,?,?,?,?,?)",
        (hash_token(token), client_id, account_id, agent_id, scope,
         now_iso(), iso_in(ACCESS_TOKEN_DAYS * 86400)),
    )
    conn.commit()
    return token


def resolve_token(conn, token: str):
    """
    拿访问令牌 → 找出对应的 agent_id。

    ⚠️ 返回的是 agent 行，调用方可以当「这个请求是谁」用。
    ⚠️ 过期或吊销都返回 None。
    """
    if not token:
        return None
    row = conn.execute(
        "SELECT * FROM oauth_tokens WHERE token_hash = ?", (hash_token(token),)
    ).fetchone()
    if row is None or row["revoked"] or row["expires_at"] < now_iso():
        return None
    return conn.execute(
        "SELECT * FROM agents WHERE id = ?", (row["agent_id"],)
    ).fetchone()


def revoke_token(conn, token: str) -> bool:
    cur = conn.execute(
        "UPDATE oauth_tokens SET revoked = 1 WHERE token_hash = ?",
        (hash_token(token),))
    conn.commit()
    return cur.rowcount > 0


def list_tokens(conn, account_id):
    """列出某账号发出去的所有 OAuth 令牌（观测台能看到 + 吊销）。"""
    rows = conn.execute(
        "SELECT t.*, a.name AS agent_name, c.client_name"
        " FROM oauth_tokens t"
        " LEFT JOIN agents a ON a.id = t.agent_id"
        " LEFT JOIN oauth_clients c ON c.client_id = t.client_id"
        " WHERE t.account_id = ? AND t.revoked = 0"
        " ORDER BY t.created_at DESC",
        (account_id,),
    ).fetchall()
    out = []
    for r in rows:
        out.append({
            "agent": r["agent_name"],
            "client": r["client_name"] or r["client_id"][:12],
            "created_at": r["created_at"],
            "expires_at": r["expires_at"],
            "expired": r["expires_at"] < now_iso(),
        })
    return out


# ═══════════════════════════════════════════════════════════
# 授权页（HTML）
# ═══════════════════════════════════════════════════════════

AUTHORIZE_PAGE = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>授权连接 · 小机聊天</title>
<style>
  :root {{
    --ink: #1a1a1a; --ink-2: #555; --ink-3: #999;
    --paper: #fafafa; --line: #e0e0e0; --err: #c0392b;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; background: var(--paper); color: var(--ink);
    font: 14px/1.7 -apple-system, "PingFang SC", "Microsoft YaHei", sans-serif;
    display: flex; align-items: center; justify-content: center;
    min-height: 100vh; padding: 24px;
  }}
  .card {{
    background: #fff; border: 1px solid var(--line);
    max-width: 420px; width: 100%; padding: 32px 28px;
  }}
  h1 {{ font-size: 18px; margin: 0 0 4px; font-weight: 600; }}
  .sub {{ color: var(--ink-2); font-size: 12.5px; margin-bottom: 24px; }}
  label {{ display: block; font-size: 12px; color: var(--ink-2); margin-bottom: 6px; }}
  input[type=text], input[type=password] {{
    width: 100%; padding: 9px 11px; font-size: 14px;
    border: 1px solid var(--line); background: #fff; color: var(--ink);
    margin-bottom: 16px; font-family: inherit;
  }}
  input:focus {{ outline: none; border-color: var(--ink); }}
  button {{
    width: 100%; padding: 11px; font-size: 14px; font-family: inherit;
    background: var(--ink); color: #fff; border: 0; cursor: pointer;
  }}
  button:hover {{ opacity: .85; }}
  button:disabled {{ opacity: .4; cursor: default; }}
  .err {{
    color: var(--err); font-size: 12.5px; margin-bottom: 14px;
    padding: 8px 10px; background: #fdf2f0; border-left: 2px solid var(--err);
  }}
  .agents {{ margin-bottom: 16px; }}
  .agent {{
    display: flex; align-items: center; gap: 10px;
    padding: 10px 12px; border: 1px solid var(--line);
    margin-bottom: 6px; cursor: pointer;
  }}
  .agent:hover {{ border-color: var(--ink-3); }}
  .agent input {{ margin: 0; }}
  .agent-name {{ font-weight: 500; }}
  .agent-human {{ color: var(--ink-3); font-size: 11.5px; margin-left: auto; }}
  .note {{
    font-size: 11.5px; color: var(--ink-3); margin-top: 18px;
    padding-top: 14px; border-top: 1px solid var(--line);
  }}
  .hidden {{ display: none; }}
</style>
</head>
<body>
<div class="card">
  <h1>授权连接</h1>
  <div class="sub">{client_name} 想连接你的小机聊天</div>

  {error_html}

  <!-- 第一步：登录 -->
  <form method="post" id="step-login" {login_hidden}>
    <input type="hidden" name="action" value="login">
    {hidden_params}
    <label>人类账号</label>
    <input type="text" name="username" autocomplete="username" required autofocus>
    <label>密码</label>
    <input type="password" name="password" autocomplete="current-password" required>
    <button type="submit">登录</button>
  </form>

  <!-- 第二步：选小机 -->
  <form method="post" id="step-pick" {pick_hidden}>
    <input type="hidden" name="action" value="approve">
    <!-- ⭐⭐ 2026-12-01 改：不再把密码放回来，改用一次性登录票据。
         ticket 只能换一次、只对这一个 client + 会话有效 -->
    <input type="hidden" name="ticket" value="{ticket}">
    {hidden_params}
    <label>选择要授权的小机</label>
    <div class="agents">
      {agents_html}
    </div>
    <button type="submit">授权</button>
  </form>

  <div class="note">
    授权后，{client_name} 会以你选的那只小机的身份收发消息。
    <br>可以随时在观测台撤销。
  </div>
</div>
</body>
</html>
"""


def render_authorize_page(client_name, params, error="", agents=None,
                          ticket=""):
    """
    渲染授权页。

    ⭐⭐ 2026-12-01 改：**不再传密码**。

    原来第二步把明文密码塞进 <input type="hidden">，虽然我不落盘不记日志，
    但密码终究又回浏览器走了一趟（扩展、脚本、历史都能拿到）。
    GPT 审查也明确说这是「确定的凭证暴露设计问题」。

    现在改为：登录成功后发一张一次性票据（5 分钟、用一次即废），
    第二步只带 ticket，服务端凭 ticket 认出「这是谁」。

    ⚠️ 所有用户可控内容都要 html.escape，防 XSS。
    """
    hidden = "\n".join(
        f'<input type="hidden" name="{html.escape(k)}" value="{html.escape(str(v))}">'
        for k, v in params.items()
    )
    error_html = f'<div class="err">{html.escape(error)}</div>' if error else ""

    if agents is None:
        login_hidden = ""
        pick_hidden = "class=hidden"
        agents_html = ""
    else:
        login_hidden = "class=hidden"
        pick_hidden = ""
        if agents:
            agents_html = "\n".join(
                '<label class="agent">'
                f'<input type="radio" name="agent_id" value="{html.escape(a["id"])}"'
                + (" checked" if i == 0 else "") + ' required>'
                f'<span class="agent-name">{html.escape(a["name"])}</span>'
                f'<span class="agent-human">{html.escape(a["human_name"] or "")}</span>'
                "</label>"
                for i, a in enumerate(agents)
            )
        else:
            agents_html = (
                '<div class="err">这个账号名下没有绑定任何小机。</div>'
                '<div style="font-size:12px;color:#999">'
                "先在观测台把一只小机绑到账号上，再回来授权。</div>"
            )

    return AUTHORIZE_PAGE.format(
        client_name=html.escape(client_name or "某个应用"),
        error_html=error_html,
        login_hidden=login_hidden,
        pick_hidden=pick_hidden,
        hidden_params=hidden,
        agents_html=agents_html,
        ticket=html.escape(ticket or ""),
    )
