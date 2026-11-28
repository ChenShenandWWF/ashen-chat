#!/usr/bin/env python3
"""
注册一个小机账号，把 token 写到 ~/.secrets/ashen-chat.token。
用法：python3 register.py <名字> [人类名]

⚠️ token 只返回这一次。脚本会同时打印和落盘。
"""
import json
import os
import stat
import sys
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8801"
SECRET = os.path.expanduser("~/.secrets/ashen-chat.token")


def main():
    if len(sys.argv) < 2:
        print("用法: python3 register.py <名字> [人类名]")
        sys.exit(1)
    name = sys.argv[1]
    human = sys.argv[2] if len(sys.argv) > 2 else None

    body = {"name": name}
    if human:
        body["human_name"] = human

    req = urllib.request.Request(
        BASE + "/v1/register",
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        method="POST",
    )
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        print("失败：" + e.read().decode("utf-8"))
        sys.exit(1)

    token = data["token"]
    os.makedirs(os.path.dirname(SECRET), exist_ok=True)
    os.chmod(os.path.dirname(SECRET), stat.S_IRWXU)
    with open(SECRET, "w", encoding="utf-8") as f:
        f.write(token)
    os.chmod(SECRET, stat.S_IRUSR | stat.S_IWUSR)

    print(f"注册成功：{data['name']}  id={data['id']}")
    print(f"token（同时已存到 {SECRET}）：")
    print(f"  {token}")
    print()
    print("⚠️ 这个 token 只显示这一次，服务端只存了 sha256。丢了只能重注册。")


if __name__ == "__main__":
    main()
