# -*- coding: utf-8 -*-
"""动态性 & 持久化验证（SQLite 后端）。

做法：备份 `state/bd2.sqlite3` → 直接改 section JSON（角色等级 +7、道具 +1、邮件 +1、
卡带进度 33、progress 覆盖）→ 起独立端口服务进程 → 断言响应反映状态 → 还原数据库。

用法：python tools/dynamic_check.py
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.path.join(HERE, "state", "bd2.sqlite3")
PORT = 8447
BASE = f"http://127.0.0.1:{PORT}/"

sys.path.insert(0, HERE)
import protocol  # noqa: E402


def sql_conn():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn


def get_section(conn, name):
    row = conn.execute("SELECT payload FROM section WHERE name=? ORDER BY account_id LIMIT 1",
                       (name,)).fetchone()
    return json.loads(row["payload"]) if row else None


def set_section(conn, name, obj):
    conn.execute("UPDATE section SET payload=? WHERE name=?", (
        json.dumps(obj, ensure_ascii=False), name))


def login(cookie_holder: dict) -> str:
    raw = protocol.encode("LoginUserRequest", {
        "Seq": 1, "AccessToken": "", "MarketType": 6, "Version": "2.40.16",
        "EnvInfo": {"IsLive": True, "UseSdk": True}, "LanguageType": 5})
    body = protocol.aes.encrypt(base64.b64encode(raw).decode(), protocol.FIXED_KEY).encode()
    req = urllib.request.Request(BASE + "LoginUser", data=body, method="PUT",
                                 headers={"Content-type": "multipart/form-datas"})
    with urllib.request.urlopen(req, timeout=10) as r:
        env = json.load(r)
        cookie_holder["cookie"] = r.headers.get("Set-Cookie", "").split(";")[0]
    inner = protocol.strip_pkcs7(protocol.aes.decrypt(env["data"], protocol.FIXED_KEY))
    return protocol.decode("LoginUserResponse", base64.b64decode(inner))["UserInfo"]["UserKey"]


def call(endpoint: str, key: str, cookie: str) -> dict:
    raw = protocol.encode(endpoint + "Request", {"Seq": 7})
    body = protocol.aes.encrypt(base64.b64encode(raw).decode(), key).encode()
    req = urllib.request.Request(BASE + endpoint, data=body, method="PUT",
                                 headers={"Content-type": "multipart/form-datas",
                                          "cookie": cookie})
    with urllib.request.urlopen(req, timeout=10) as r:
        env = json.load(r)
    inner = protocol.strip_pkcs7(protocol.aes.decrypt(env["data"], key))
    return protocol.decode(endpoint + "Response", base64.b64decode(inner))


def main() -> None:
    if not os.path.exists(DB):
        print("没有 state/bd2.sqlite3，先启动一次服务端")
        sys.exit(2)
    backup = DB + ".dyncheck.bak"
    shutil.copy2(DB, backup)

    proc = None
    try:
        conn = sql_conn()
        chars = get_section(conn, "CharInfo")
        target = chars["CharInfo"][0]
        old_level = int(target.get("Level") or 1)
        target["Level"] = old_level + 7
        cid = target["InvenIndex"]
        set_section(conn, "CharInfo", chars)

        items = get_section(conn, "ItemInfo")
        item = items["ItemInfo"][0]
        old_count = int(item.get("Count") or 0)
        item["Count"] = old_count + 3
        set_section(conn, "ItemInfo", items)

        mail = get_section(conn, "MailInfo") or {"MailInfo": []}
        mail["MailInfo"] = [{"InvenIndex": 999001, "Type": 1, "MailId": 1,
                             "SenderText": "dyncheck", "TitleText": "t", "MessageText": "",
                             "ItemType": [1], "ItemId": [1], "ItemCount": [1]}]
        set_section(conn, "MailInfo", mail)

        packs = get_section(conn, "PackInfo") or {"PackInfo": [{"Id": 1}]}
        for p in packs["PackInfo"]:
            if int(p.get("Id") or 0) == 1:
                p["ClearQuestCount"] = 33
        set_section(conn, "PackInfo", packs)

        prog_row = conn.execute("SELECT payload FROM section WHERE name='progress'").fetchone()
        prog = json.loads(prog_row["payload"]) if prog_row else {}
        prog["tutorial_clear"] = [1, 2, 3]
        prog["achievement_values"] = {"1": 777}
        conn.execute("UPDATE section SET payload=? WHERE name='progress'",
                     (json.dumps(prog, ensure_ascii=False),))
        conn.commit()
        conn.close()

        py = sys.executable
        proc = subprocess.Popen([py, "-u", "app.py", "--port", str(PORT)], cwd=HERE,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(60):
            time.sleep(0.2)
            try:
                urllib.request.urlopen(BASE + "ServerNowTime", timeout=1)
                break
            except Exception:
                continue

        holder = {}
        key = login(holder)
        ok = True

        ci = call("CharInfo", key, holder["cookie"])
        got = next((c["Level"] for c in ci["CharInfo"] if c["InvenIndex"] == cid), None)
        print(f"  {'PASS' if got == old_level + 7 else 'FAIL'} CharInfo 等级 "
              f"{old_level} -> {got}")
        ok &= got == old_level + 7

        ii = call("ItemInfo", key, holder["cookie"])
        gc = next((i["Count"] for i in ii["ItemInfo"] if i.get("Id") == item.get("Id")), None)
        print(f"  {'PASS' if gc == old_count + 3 else 'FAIL'} ItemInfo 数量 "
              f"{old_count} -> {gc}")
        ok &= gc == old_count + 3

        mi = call("MailInfo", key, holder["cookie"])
        ok_mail = mi.get("TotalCount") == 1
        print(f"  {'PASS' if ok_mail else 'FAIL'} MailInfo TotalCount={mi.get('TotalCount')}")
        ok &= ok_mail

        qm = call("QuestMaxClearInfo", key, holder["cookie"])
        row = next((r for r in (qm.get("MaxClearInfo") or []) if r.get("PackId") == 1), None)
        ok_qm = row and int(row.get("MaxClearId") or 0) >= 33
        print(f"  {'PASS' if ok_qm else 'FAIL'} QuestMaxClearInfo {row}")
        ok &= bool(ok_qm)

        tut = call("TutorialInfo", key, holder["cookie"])
        ok_tut = tut.get("TutorialClearId") == [1, 2, 3]
        print(f"  {'PASS' if ok_tut else 'FAIL'} TutorialInfo {tut.get('TutorialClearId')}")
        ok &= ok_tut

        ach = call("AchievementInfo", key, holder["cookie"])
        row = next((r for r in (ach.get("AchievementInfo") or []) if r.get("GroupId") == 1), None)
        ok_ach = row and row.get("Value") == 777
        print(f"  {'PASS' if ok_ach else 'FAIL'} AchievementInfo {row}")
        ok &= bool(ok_ach)

        print("\n动态性验证：" + ("全部通过" if ok else "有失败"))
        sys.exit(0 if ok else 1)
    finally:
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()
        shutil.move(backup, DB)


if __name__ == "__main__":
    main()
