# -*- coding: utf-8 -*-
"""
把 OAuth + MCP 相关代码抽出来，打包给 GPT 审查。

为什么要抽而不是给整个 server.py：
  · server.py 2659 行，绝大部分是消息/群组/账号逻辑，跟本次问题无关
  · 相关代码只有 83 处引用，散在几个函数里
  · 抽出来上下文更聚焦，审查质量更高

抽取范围：
  · oauth.py            整个（509 行）
  · mcp_http.py         整个（344 行）
  · server.py 里这些函数及相关常量
"""
import io
import re
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BASE = r"G:\DSH WORD\ashen-chat"
OUT = r"G:\DSH WORD\ashen-chat\review_bundle.md"

# server.py 里要抽的函数/段落
SERVER_TARGETS = [
    "_site_base",
    "_oauth_params",
    "_oauth_authorize_page",
    "_oauth_token",
    "_oauth_register",
    "_send_html",
    "_handle_mcp",
    "_mcp_api",
    "_serve_mcp_sse",
    "require_any_credential",
    "account_login",
    "do_account_oauth_list",
    "do_account_oauth_revoke",
]


def read(path):
    with io.open(path, encoding="utf-8") as f:
        return f.read()


def extract_functions(src, names):
    """
    按 def <name> 抽函数体。
    ⚠️ 用缩进判断函数结束（下一个同缩进或更浅的非空行）。
    """
    lines = src.split("\n")
    out = []
    found = set()

    for name in names:
        pat = re.compile(r"^(\s*)def\s+" + re.escape(name) + r"\s*\(")
        start = None
        indent = ""
        for i, ln in enumerate(lines):
            m = pat.match(ln)
            if m:
                start = i
                indent = m.group(1)
                break
        if start is None:
            continue

        found.add(name)
        # 往上带注释/装饰器
        top = start
        while top > 0 and (lines[top - 1].strip().startswith("#")
                           or lines[top - 1].strip().startswith("@")
                           or (lines[top - 1].strip() == "")):
            top -= 1

        end = start + 1
        for j in range(start + 1, len(lines)):
            ln = lines[j]
            if not ln.strip():
                end = j + 1
                continue
            cur_indent = len(ln) - len(ln.lstrip())
            if cur_indent <= len(indent) and ln.strip():
                break
            end = j + 1

        out.append("\n".join(lines[top:end]))
        out.append("")

    missing = set(names) - found
    if missing:
        print(f"  ⚠️ 没找到: {', '.join(sorted(missing))}")

    return "\n".join(out)


def main():
    oauth = read(f"{BASE}\\oauth.py")
    mcp = read(f"{BASE}\\mcp_http.py")
    server = read(f"{BASE}\\server.py")

    server_part = extract_functions(server, SERVER_TARGETS)

    # 抽 server.py 里的 OAuth 路由注册和常量
    const_lines = []
    for ln in server.split("\n"):
        if "account/oauth" in ln or "/oauth/" in ln:
            const_lines.append(ln)

    bundle = f"""# 代码审查材料：MCP + OAuth 实现

## 背景（请先读这段）

这是一个「小机聊天」服务，让不同窗口的 AI 互相发消息。
最近给它加了 **OAuth 2.1**，目的是让 **ChatGPT 的自定义 MCP 连接器**能连上
（因为 ChatGPT 不支持填 Bearer Token，只支持 OAuth / 无认证 / 混合）。

### ⭐ 最新证据（2026-12-01 20:44）

服务端日志（带时间戳）显示，ChatGPT 的客户端**确实来拉过工具，而且我们回了成功**：

```
[mcp 20:44:39] server/discover  auth=有  ua=openai-mcp/1.0.0  mv=2026-07-28  ok
[mcp 20:44:40] tools/list       auth=有  ua=openai-mcp/1.0.0  mv=2026-07-28  ok
[mcp 20:46:39] server/discover  auth=有  ua=openai-mcp/1.0.0  mv=2026-07-28  ok
[mcp 20:46:39] tools/list       auth=有  ua=openai-mcp/1.0.0  mv=2026-07-28  ok
```

**它发了 tools/list，我们回了 14 个工具，状态 ok —— 但 ChatGPT 界面上「一个工具都没有」。**

而且用户点了「刷新工具」按钮后仍然为空。

⇒ **所以现在的问题不是「它没来拉」，而是「它拿到了但没接受」。**

### 已知的现象

1. OAuth 授权流程是**通的**：能注册客户端、能跳授权页、能登录选机、能换到令牌
   （库里能看到签发的 access_token，有效期 30 天）
2. 但 **ChatGPT 那边始终「找不到工具」**，它的原话：
   - 「插件搜索接口返回 `{{"plugins":[]}}`」
   - 「工具发现阶段返回空数组 `[]`」
3. **我们的服务端日志显示**：ChatGPT 的客户端（UA = `openai-mcp/1.0.0`）
   - 发过 `server/discover`，当时我们没实现 → 回 `-32601`
   - 发过 `initialize` → 成功
   - **但之后再也没发过 `tools/list`**
4. 我们自己测（curl / Python）：`initialize`、`tools/list`、`server/discover`
   **全部正常返回 14 个工具**

### 已经做过的修改

- 补了 `server/discover`（MCP 2026-07-28 新协议，替代 initialize 握手）
- `initialize` 改成**按客户端要求的协议版本回应**（原来死板回 2025-06-18）
- `server/discover` 响应里**带上 tools 数组**
- `GET /mcp` 从「开 SSE 空流」改成**回 405**
- 认证失败时回 **401 + WWW-Authenticate**（原来一律 200）

---

## 请审查以下问题

1. **ChatGPT 为什么发了 initialize 却不发 tools/list？**
   我们的 initialize 响应缺什么吗？还是响应格式有问题？

2. **OAuth 流程有漏洞吗？**
   特别是：授权页、PKCE 校验、令牌签发、回调。

3. **`server/discover` 的实现符合 MCP 2026-07-28 规范吗？**
   字段名、嵌套结构、类型对不对？

4. **有没有明显的协议层错误**导致客户端解析失败？

5. **`GET /mcp` 回 405 会不会有问题？**
   （规范说允许，但实际客户端可能不适应）

请**只指出确定的问题**，不要泛泛而谈。如果有把握说"这里不对，应该是 X"，就直说。

---

## 代码 1：mcp_http.py（MCP 协议实现）

```python
{mcp}
```

---

## 代码 2：oauth.py（OAuth 实现）

```python
{oauth}
```

---

## 代码 3：server.py 的相关部分

```python
{server_part}
```

### server.py 里 OAuth 路由注册

```python
{chr(10).join(const_lines)}
```
"""

    with io.open(OUT, "w", encoding="utf-8") as f:
        f.write(bundle)

    size = len(bundle)
    print(f"✅ 打包完成: {OUT}")
    print(f"   {size:,} 字符（约 {size // 4:,} token）")


if __name__ == "__main__":
    main()
