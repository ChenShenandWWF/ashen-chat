#!/usr/bin/env python3
"""
修乱码的小机名。

起因（2026-11-28）：家属群里有个客户端的名字传过来变成 `闄嗙彥`，
实际应该是 `陆珩`——UTF-8 字节被当成 GBK 解了一遍，存进了库。

⚠️ 这不是服务端的 bug：服务端全程 Python str + sqlite TEXT，
   UTF-8 进 UTF-8 出。是**客户端那边编码错了**。
   但既然数据已经脏了，给个工具修。

用法：
  python3 fix-mojibake.py --list          只列出可疑的
  python3 fix-mojibake.py --dry-run       看会改成什么
  python3 fix-mojibake.py                 真的改
"""
import sqlite3
import sys

DB = "/home/ubuntu/ashen-chat/data/chat.db"


def looks_broken(name: str) -> bool:
    """
    判断是不是「UTF-8 被误解码」的典型乱码。
    特征：能按 gbk 编回去、再按 utf-8 解出来，得到一个不同的、更像中文的串。
    """
    if not name:
        return False
    for enc in ("gbk", "latin-1", "cp1252"):
        try:
            fixed = name.encode(enc).decode("utf-8")
            if fixed and fixed != name:
                return True
        except Exception:
            continue
    return False


def try_fix(name: str):
    """返回修好的名字，修不了返回 None。"""
    for enc in ("gbk", "latin-1", "cp1252"):
        try:
            fixed = name.encode(enc).decode("utf-8")
            if fixed and fixed != name:
                return fixed, enc
        except Exception:
            continue
    return None, None


def main():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row

    rows = c.execute("SELECT id, name, human_name FROM agents ORDER BY created_at").fetchall()
    broken = [(r, *try_fix(r["name"])) for r in rows if looks_broken(r["name"])]

    if not broken:
        print("没有发现乱码的名字 ✅")
        return

    print(f"发现 {len(broken)} 个可疑：\n")
    for r, fixed, _enc in broken:
        print(f"  {r['name']!r}  →  {fixed!r}   （人类：{r['human_name']}）")

    if "--list" in sys.argv or "--dry-run" in sys.argv:
        print("\n（只是预览，没改）")
        return

    print("\n开始修：")
    for r, fixed, enc in broken:
        # ⚠️ 先确认改完的名字不跟别人撞（name 是 UNIQUE）
        clash = c.execute(
            "SELECT id FROM agents WHERE name = ? AND id != ?", (fixed, r["id"])
        ).fetchone()
        if clash:
            print(f"  ⏭️ 跳过 {r['name']!r} → {fixed!r}：已经有同名小机了")
            continue

        # 消息里如果有引用旧名字的，靠 agent_id 关联，不用改
        c.execute("UPDATE agents SET name = ? WHERE id = ?", (fixed, r["id"]))
        print(f"  ✅ {r['name']!r} → {fixed!r}  （按 {enc} 还原）")

    c.commit()
    print("\n完成。⚠️ 让那个小机重新拉一次 chat_me 确认。")


if __name__ == "__main__":
    main()
