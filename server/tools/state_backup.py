# -*- coding: utf-8 -*-
"""存档备份 / 校验 / 恢复。

**为什么不直接复制 bd2.sqlite3**：
存档库用 WAL 模式（`journal_mode=WAL` + `synchronous=NORMAL`），已提交但未 checkpoint 的
数据还在 `bd2.sqlite3-wal` 里。只拷主库文件 = 丢掉最近一段进度（实测 WAL 曾比主库还大）。
必须用 SQLite 官方的 backup API，它会自动合并 WAL，产出一致快照；进程在跑也安全。

用法：
    python tools/state_backup.py backup              # 备份一份（带轮转）
    python tools/state_backup.py list                # 列出已有备份
    python tools/state_backup.py verify [名字]        # 校验备份可打开且内容完整
    python tools/state_backup.py restore <名字>       # 恢复（会先备份当前档）

备份目录：D:\\BD2SelfHost\\backups\\state\\<yyyyMMdd-HHmmss>\\
  bd2.sqlite3     存档快照（已合并 WAL）
  users.json      账号/会话文件
  manifest.json   来源、时间、账号、角色数等摘要
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import sys
import time

SERVER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(SERVER)
# 可用环境变量覆盖（便于在临时目录做恢复演练，不动真实存档）
DB = os.environ.get("BD2_STATE_DB") or os.path.join(SERVER, "state", "bd2.sqlite3")
USERS = os.environ.get("BD2_USERS_JSON") or os.path.join(SERVER, "state", "users.json")
BACKUP_ROOT = os.environ.get("BD2_BACKUP_ROOT") or os.path.join(ROOT, "backups", "state")
KEEP = 20          # 保留最近 N 份


def _stamp() -> str:
    return time.strftime("%Y%m%d-%H%M%S")


# ------------------------------------------------------------------ 摘要
def summarize(db_path: str) -> dict:
    """读一份存档，返回可读摘要（同时兼容 v1 section 与 v2 正规表）。"""
    info = {"ok": False, "error": "", "account": None, "sections": 0,
            "characters": 0, "items": 0, "costumes": 0, "pack": None,
            "schema_version": 1, "slots": 0}
    if not os.path.exists(db_path):
        info["error"] = "文件不存在"
        return info
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        info["slots"] = int(conn.execute("SELECT COUNT(*) FROM account").fetchone()[0])
        row = conn.execute(
            "SELECT * FROM account WHERE id=(SELECT CAST(value AS INTEGER) FROM meta "
            "WHERE key='current_account')").fetchone()
        if row is None:
            row = conn.execute("SELECT * FROM account ORDER BY id LIMIT 1").fetchone()
        aid = int(row["id"]) if row is not None else 0
        sv = int(row["schema_version"]) if (row is not None and "schema_version" in row.keys()) else 1
        info["schema_version"] = sv
        if row is not None:
            acct_d = {
                "id": aid,
                "owner_index": row["owner_index"],
                "user_id": row["user_id"],
                "last_play_pack": row["last_play_pack"],
            }
            for col in ("slot_name", "slot_tag", "is_protected"):
                if col in row.keys():
                    acct_d[col] = bool(row[col]) if col == "is_protected" else row[col]
            info["account"] = acct_d
            info["pack"] = row["last_play_pack"]
        info["sections"] = conn.execute("SELECT COUNT(*) FROM section WHERE account_id=?", (aid,)).fetchone()[0] if aid else 0

        tbls = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if sv >= 2 and aid and {"player_char", "player_item", "player_costume"}.issubset(tbls):
            info["characters"] = int(conn.execute("SELECT COUNT(*) FROM player_char WHERE account_id=?", (aid,)).fetchone()[0])
            info["items"] = int(conn.execute("SELECT COUNT(*) FROM player_item WHERE account_id=?", (aid,)).fetchone()[0])
            info["costumes"] = int(conn.execute("SELECT COUNT(*) FROM player_costume WHERE account_id=?", (aid,)).fetchone()[0])
        else:
            for name, key in (("CharInfo", "characters"), ("ItemInfo", "items"),
                              ("CostumeInfo", "costumes")):
                r = conn.execute("SELECT payload FROM section WHERE account_id=? AND name=?", (aid, name)).fetchone()
                if r:
                    try:
                        doc = json.loads(r["payload"])
                        info[key] = len(doc.get(name) or [])
                    except Exception:
                        pass
        chk = conn.execute("PRAGMA integrity_check").fetchone()[0]
        info["ok"] = (chk == "ok")
        info["error"] = "" if chk == "ok" else chk
        conn.close()
    except Exception as e:
        info["error"] = f"{type(e).__name__}: {e}"
    return info


# ------------------------------------------------------------------ 备份
def do_backup(tag: str = "") -> str:
    """用 SQLite backup API 产出一致快照；返回备份目录。"""
    if not os.path.exists(DB):
        raise SystemExit(f"存档不存在，无需备份: {DB}")

    name = _stamp() + (("-" + tag) if tag else "")
    out = os.path.join(BACKUP_ROOT, name)
    os.makedirs(out, exist_ok=True)
    dst = os.path.join(out, "bd2.sqlite3")

    src = sqlite3.connect(DB, timeout=15)
    tmp = sqlite3.connect(dst)
    try:
        # 关键：backup() 会把 WAL 内容一起写进目标，得到一致快照
        src.backup(tmp)
        tmp.commit()
        # backup() 会把目标的 journal_mode 也设成 WAL；改成 DELETE 让备份是自包含单文件，
        # 否则以后单独拷 / 移动备份时会漏掉 -wal
        tmp.execute("PRAGMA journal_mode=DELETE")
        tmp.commit()
        # 顺便把源库 checkpoint 一次，收小 WAL
        try:
            src.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        except Exception:
            pass
    finally:
        tmp.close()
        src.close()

    # 清掉 backup 过程可能残留的附属文件
    for suffix in ("-wal", "-shm"):
        p = dst + suffix
        if os.path.exists(p):
            try:
                os.remove(p)
            except Exception:
                pass

    if os.path.exists(USERS):
        shutil.copy2(USERS, os.path.join(out, "users.json"))

    info = summarize(dst)
    manifest = {
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        "tag": tag,
        "source_db": DB,
        "db_bytes": os.path.getsize(dst),
        "summary": info,
    }
    with open(os.path.join(out, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)

    if not info["ok"]:
        print(f"[!] 备份已生成但校验未通过: {info['error']}")
    return out


def rotate(keep: int = KEEP) -> list[str]:
    """只保留最近 keep 份。"""
    if not os.path.isdir(BACKUP_ROOT):
        return []
    dirs = sorted(d for d in os.listdir(BACKUP_ROOT)
                  if os.path.isdir(os.path.join(BACKUP_ROOT, d)))
    removed = []
    for d in dirs[:-keep] if len(dirs) > keep else []:
        try:
            shutil.rmtree(os.path.join(BACKUP_ROOT, d))
            removed.append(d)
        except Exception:
            pass
    return removed


def list_backups() -> list[dict]:
    if not os.path.isdir(BACKUP_ROOT):
        return []
    out = []
    for d in sorted(os.listdir(BACKUP_ROOT), reverse=True):
        p = os.path.join(BACKUP_ROOT, d)
        if not os.path.isdir(p):
            continue
        mf = os.path.join(p, "manifest.json")
        meta = {}
        if os.path.exists(mf):
            try:
                meta = json.load(open(mf, encoding="utf-8"))
            except Exception:
                pass
        out.append({"name": d, "path": p, "manifest": meta})
    return out


def verify(name: str | None = None) -> bool:
    targets = []
    if name:
        targets = [{"name": name, "path": os.path.join(BACKUP_ROOT, name)}]
    else:
        targets = list_backups()
        if targets:
            targets = targets[:1]      # 默认校验最新一份
    if not targets:
        print("没有备份可校验")
        return False
    allok = True
    for t in targets:
        db = os.path.join(t["path"], "bd2.sqlite3")
        info = summarize(db)
        flag = "OK  " if info["ok"] else "FAIL"
        if not info["ok"]:
            allok = False
        acc = info["account"] or {}
        print(f"  {flag} {t['name']}  owner={acc.get('owner_index')} "
              f"pack={info['pack']} sections={info['sections']} "
              f"角色={info['characters']} 道具={info['items']} 服装={info['costumes']}"
              + ("" if info["ok"] else f"  err={info['error']}"))
    return allok


def _is_live_server_running() -> bool:
    """检查默认线上存档对应的服务端 app.py 是否仍在运行，避免直接覆盖热库。"""
    default_db = os.path.abspath(os.path.join(SERVER, "state", "bd2.sqlite3"))
    if os.path.abspath(DB) != default_db:
        return False
    if os.name == "nt":
        try:
            import subprocess
            out = subprocess.run(
                [
                    "powershell", "-NoProfile", "-Command",
                    "(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -like '*app.py*' -and $_.Name -like 'python*' }).Count",
                ],
                capture_output=True, text=True, timeout=5,
            )
            return int((out.stdout or "0").strip() or 0) > 0
        except Exception:
            return False
    return False


def restore(name: str) -> None:
    src = os.path.join(BACKUP_ROOT, name)
    src_db = os.path.join(src, "bd2.sqlite3")
    if not os.path.exists(src_db):
        raise SystemExit(f"备份不存在: {src_db}")
    info = summarize(src_db)
    if not info["ok"]:
        raise SystemExit(f"备份校验失败，拒绝恢复: {info['error']}")
    if _is_live_server_running():
        raise SystemExit("检测到自建服 (app.py) 正在运行，请先停止服务端后再离线恢复，或使用管理后台的在线快照还原。")

    # 恢复前先把当前档再备一份，避免恢复错了不可逆
    if os.path.exists(DB):
        cur = do_backup("before-restore")
        print(f"  当前档已备份: {cur}")

    # 先拷贝到同目录临时文件并校验，再原子替换，最后才清理旧 WAL/SHM
    tmp_db = f"{DB}.restore_tmp.{os.getpid()}"
    try:
        shutil.copy2(src_db, tmp_db)
        if not summarize(tmp_db)["ok"]:
            raise RuntimeError("临时复制后的数据库完整性校验失败")
        os.replace(tmp_db, DB)
    except Exception as e:
        if os.path.exists(tmp_db):
            try:
                os.remove(tmp_db)
            except Exception:
                pass
        raise SystemExit(f"数据库文件替换失败，原存档未覆盖: {e}")

    for suffix in ("-wal", "-shm"):
        p = DB + suffix
        if os.path.exists(p):
            os.remove(p)

    u = os.path.join(src, "users.json")
    if os.path.exists(u):
        tmp_u = f"{USERS}.restore_tmp.{os.getpid()}"
        shutil.copy2(u, tmp_u)
        os.replace(tmp_u, USERS)
    print(f"  已恢复: {src} -> {DB}")
    print(f"  {json.dumps(summarize(DB), ensure_ascii=False)}")


def checkpoint() -> None:
    """把 WAL 合并进主库（服务端启动/退出时调用）。"""
    if not os.path.exists(DB):
        return
    try:
        conn = sqlite3.connect(DB, timeout=15)
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.close()
    except Exception as e:
        print(f"[!] checkpoint 失败: {e}")


def main() -> None:
    ap = argparse.ArgumentParser(description="自建服存档备份/校验/恢复")
    sub = ap.add_subparsers(dest="cmd")
    b = sub.add_parser("backup", help="备份一份")
    b.add_argument("--tag", default="")
    sub.add_parser("list", help="列出备份")
    v = sub.add_parser("verify", help="校验备份")
    v.add_argument("name", nargs="?", default=None)
    r = sub.add_parser("restore", help="恢复备份")
    r.add_argument("name")
    sub.add_parser("check", help="校验当前存档")
    sub.add_parser("checkpoint", help="把 WAL 合并进主库")
    args = ap.parse_args()

    if args.cmd == "backup":
        out = do_backup(args.tag)
        print(f"已备份 -> {out}")
        print(f"  {json.dumps(summarize(os.path.join(out, 'bd2.sqlite3')), ensure_ascii=False)}")
        for d in rotate():
            print(f"  已清理旧备份: {d}")
    elif args.cmd == "list":
        for t in list_backups():
            m = t["manifest"].get("summary", {})
            print(f"  {t['name']}  pack={m.get('pack')} 角色={m.get('characters')} "
                  f"sections={m.get('sections')} ok={m.get('ok')}")
    elif args.cmd == "verify":
        sys.exit(0 if verify(args.name) else 1)
    elif args.cmd == "restore":
        restore(args.name)
    elif args.cmd == "check":
        info = summarize(DB)
        print(json.dumps(info, ensure_ascii=False, indent=2))
        sys.exit(0 if info["ok"] else 1)
    elif args.cmd == "checkpoint":
        checkpoint()
        print("checkpoint 完成")
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
