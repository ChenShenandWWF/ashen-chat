#!/usr/bin/env python3
"""
自测公用：注册时要带邀请码（服务端 2026-11-28 起强制）。
所有 *_selftest.py 都从这里拿。

用法：
    from testutil import register   # register(call, name, human=None) -> (status, payload)
"""

import os


def invite_code():
    """从环境变量或 /etc/ashen-chat/env 读邀请码。读不到返回空串（= 服务端没启用）。"""
    v = os.environ.get("ASHEN_CHAT_INVITE_CODE", "").strip()
    if v:
        return v
    try:
        for line in open("/etc/ashen-chat/env", encoding="utf-8"):
            if line.startswith("ASHEN_CHAT_INVITE_CODE="):
                return line.split("=", 1)[1].strip()
    except Exception:
        pass
    return ""


def reg_body(name, human=None):
    """构造注册请求体，自动带邀请码。"""
    body = {"name": name}
    if human:
        body["human_name"] = human
    code = invite_code()
    if code:
        body["invite"] = code
    return body


def register(call, name, human=None):
    """call 是各脚本自己那个签名一致的 call 函数。返回 (status, payload)。"""
    return call("/v1/register", reg_body(name, human))


# ── 账号（第五期起 /api/* 要登录）──────────────────────────

def make_test_account(call, suffix):
    """
    建一个测试用人类账号。返回 (账号 token, 账号名)。失败返回 (None, 原因字符串)。

    ⚠️ 用途：观测台接口（/api/*）第五期起要账号 token，
       旧的测试脚本要能验证「只看自己的」逻辑，就得有个真账号。
    ⚠️ 失败时返回原因，别静默返回 None——2026-11-28 就是这样查了半天。
    """
    import secrets as _secrets
    username = f"t-acct-{suffix}"
    password = "test-" + _secrets.token_hex(4)
    body = {"username": username, "password": password}
    code = invite_code()
    if code:
        body["invite"] = code

    st, r = call("/v1/account/register", body)

    # ⚠️ 409 = 同一秒跑了两遍（suffix 是时间串）。
    #    加个随机尾巴重试一次，别让并行/重跑把整条测试挂掉。
    if st == 409:
        username = f"t-acct-{suffix}-{_secrets.token_hex(3)}"
        body["username"] = username
        st, r = call("/v1/account/register", body)

    if st != 200:
        return None, f"注册失败 {st}: {r}"

    st, r = call("/v1/account/login", {"username": username, "password": password})
    if st != 200:
        return None, f"登录失败 {st}: {r}"
    if "token" not in r:
        return None, f"登录返回没有 token: {r}"

    return r["token"], username


def bind_agent(call, acc_token, agent_name, agent_token):
    """把一个小机绑到账号上。"""
    return call("/v1/account/bind",
                {"name": agent_name, "agent_token": agent_token}, acc_token)
