# -*- coding: utf-8 -*-
"""
让本机 CPA 反代出来的 GPT 审查 OAuth / MCP 代码。

⚠️ 用她自己的 GPT Plus 账号（经 CPA 反代），不碰任何付费 API。
CPA 在 http://127.0.0.1:8317，key 在 config.yaml。
"""
import io
import json
import sys
import time
import urllib.error
import urllib.request

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CPA = "http://127.0.0.1:8317/v1/chat/completions"
KEY = "ashen-local-7f3c91d2"
BUNDLE = r"G:\DSH WORD\ashen-chat\review_bundle.md"
OUT = r"G:\DSH WORD\ashen-chat\review_result.md"

with io.open(BUNDLE, encoding="utf-8") as f:
    material = f.read()

SYSTEM = """你是一个严格的协议实现审查员，专长是 MCP（Model Context Protocol）和 OAuth 2.1。

你的任务：找出对方代码里**导致 ChatGPT 无法发现工具**的具体原因。

要求：
1. **只指出确定的问题**，每条都要说清「哪里错了 / 应该是什么 / 为什么」
2. 不确定的标明「不确定」，但要说清你的怀疑方向
3. 不要泛泛而谈"建议加日志""注意安全"这种废话
4. 直接给可执行的判断，不要写客套话

如果你认为代码是对的、问题在客户端，也直接说。"""


def ask(model, timeout=180):
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": material},
        ],
        "temperature": 0.2,
        "max_tokens": 4000,
    }
    data = json.dumps(payload).encode()
    req = urllib.request.Request(CPA, data=data, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("Authorization", "Bearer " + KEY)

    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read().decode())
            txt = d["choices"][0]["message"]["content"]
            usage = d.get("usage") or {}
            return txt, usage, time.time() - t0, None
    except urllib.error.HTTPError as e:
        return None, {}, time.time() - t0, f"HTTP {e.code}: {e.read().decode()[:200]}"
    except Exception as e:
        return None, {}, time.time() - t0, f"{type(e).__name__}: {e}"


for model in ("gpt-6-sol", "gpt-6-astra", "gpt-6.1-sol"):
    print(f"\n{'='*60}")
    print(f"  审查员：{model}")
    print("=" * 60)
    txt, usage, dur, err = ask(model)
    if err:
        print(f"  ⚠️ 失败（{dur:.1f}s）：{err}")
        continue

    print(f"  ✅ 完成（{dur:.1f}s，{usage.get('total_tokens', '?')} tokens）")
    print()
    print(txt)

    with io.open(OUT, "w", encoding="utf-8") as f:
        f.write(f"# GPT 审查结果（{model}）\n\n")
        f.write(f"耗时 {dur:.1f}s，{usage.get('total_tokens', '?')} tokens\n\n")
        f.write(txt)
    print(f"\n  已存到 {OUT}")
    break
