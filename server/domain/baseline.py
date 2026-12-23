# -*- coding: utf-8 -*-
"""服务端基线与快照一键备份/还原系统。

职责：
1. 将 Live-Ops 运营配置 (`live_ops.json`) 与服务端基础配置 (`server.json`)、
   SQLite 数据库 (`bd2.sqlite3`，WAL 安全在线备份) 打包为具名基线快照；
2. 支持列表查询、一键重置 Live-Ops 至纯净初始默认态、仅配置还原、全量(含库)还原及删除；
3. 任何还原/重置前自动保存一份 safety backup，且全量还原后尽量保留当前管理员 Web 会话；
4. 备份目录默认位于 `dirname(store.DB_PATH)/backups`（或 `BD2_BACKUPS_DIR`），测试时天然隔离。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import time
import uuid

import live_ops
import store
from config import config
from domain import auth_accounts as auth_dom
from state.player import player
from state.store import store as user_store
from store.uow import tx

_SNAP_RE = re.compile(r"^[A-Za-z0-9_.-]+$")


def backups_dir() -> str:
    """返回当前生效的基线快照根目录。"""
    override = os.environ.get("BD2_BACKUPS_DIR")
    if override:
        return os.path.abspath(override)
    return os.path.join(os.path.dirname(os.path.abspath(store.DB_PATH)), "backups")


def _safe_snap_dir(snap_id: str) -> str:
    sid = str(snap_id or "").strip()
    if not sid or sid in (".", "..") or not _SNAP_RE.fullmatch(sid):
        raise ValueError("无效的快照 ID")
    root = os.path.abspath(backups_dir())
    target = os.path.abspath(os.path.join(root, sid))
    if os.path.dirname(target) != root:
        raise ValueError("非法的快照路径")
    return target


def _atomic_copy(src_path: str, dst_path: str) -> None:
    os.makedirs(os.path.dirname(dst_path), exist_ok=True)
    tmp = f"{dst_path}.tmp.{os.getpid()}"
    shutil.copy2(src_path, tmp)
    os.replace(tmp, dst_path)


def _atomic_write_json(dst_path: str, obj: dict) -> None:
    os.makedirs(os.path.dirname(dst_path), exist_ok=True)
    tmp = f"{dst_path}.tmp.{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    os.replace(tmp, dst_path)


def _sqlite_backup_to_file(dst_db_path: str) -> None:
    """使用 SQLite Online Backup API 一致导出当前库（WAL 安全）。"""
    last_err: Exception | None = None
    for _ in range(5):
        dst = None
        try:
            src = store.get_conn()
            if src.in_transaction:
                src.commit()
            dst = sqlite3.connect(dst_db_path, timeout=10)
            src.backup(dst)
            dst.execute("PRAGMA journal_mode=DELETE")
            dst.commit()
            dst.close()
            dst = None
            return
        except sqlite3.OperationalError as e:
            last_err = e
            if dst is not None:
                try:
                    dst.close()
                except Exception:
                    pass
            time.sleep(0.05)
    raise RuntimeError(f"数据库快照导出失败: {last_err}")


def _validate_sqlite_snapshot(db_path: str) -> None:
    if not os.path.isfile(db_path) or os.path.getsize(db_path) < 1024:
        raise ValueError("快照数据库文件缺失或损坏")
    conn = None
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5)
        chk = conn.execute("PRAGMA integrity_check").fetchone()
        if not chk or chk[0] != "ok":
            raise ValueError(f"快照数据库完整性校验失败: {chk[0] if chk else 'unknown'}")
        tbls = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if not {"account", "account_profile", "meta"}.issubset(tbls):
            raise ValueError("快照数据库缺少核心表（account/account_profile/meta）")
    except sqlite3.DatabaseError as e:
        raise ValueError(f"快照数据库损坏: {e}") from e
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def _validate_json_dict(path: str, label: str) -> None:
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except Exception as e:
        raise ValueError(f"快照 {label} JSON 损坏: {e}") from e
    if not isinstance(doc, dict):
        raise ValueError(f"快照 {label} 根节点必须为 JSON 对象")


def _sqlite_restore_from_file(src_db_path: str) -> None:
    """使用 SQLite Online Backup API 将快照库写回当前运行库（WAL 安全）。"""
    last_err: Exception | None = None
    for _ in range(5):
        src = None
        dst = None
        try:
            store.reset_thread_conn()
            src = sqlite3.connect(f"file:{src_db_path}?mode=ro", uri=True, timeout=10)
            dst = sqlite3.connect(store.DB_PATH, timeout=10)
            dst.execute("PRAGMA busy_timeout=5000")
            src.backup(dst)
            dst.commit()
            return
        except sqlite3.OperationalError as e:
            last_err = e
            time.sleep(0.05)
        finally:
            for c in (dst, src):
                if c is not None:
                    try:
                        c.close()
                    except Exception:
                        pass
    raise RuntimeError(f"数据库还原失败: {last_err}")


def _db_counts() -> tuple[int, int]:
    conn = store.get_conn()
    try:
        accts = int(conn.execute("SELECT COUNT(*) FROM account").fetchone()[0])
    except Exception:
        accts = 0
    try:
        users = int(conn.execute("SELECT COUNT(*) FROM auth_user").fetchone()[0])
    except Exception:
        users = 0
    return accts, users


def _dir_size(sdir: str) -> int:
    total = 0
    for fn in os.listdir(sdir):
        fp = os.path.join(sdir, fn)
        if os.path.isfile(fp):
            total += os.path.getsize(fp)
    return total


def _read_manifest(sdir: str) -> dict | None:
    mf = os.path.join(sdir, "manifest.json")
    if not os.path.isfile(mf):
        return None
    try:
        with open(mf, encoding="utf-8") as f:
            doc = json.load(f)
        if isinstance(doc, dict):
            doc["has_db"] = os.path.isfile(os.path.join(sdir, "bd2.sqlite3"))
            doc["has_ops"] = os.path.isfile(os.path.join(sdir, "live_ops.json"))
            doc["has_server_cfg"] = os.path.isfile(os.path.join(sdir, "server.json"))
            return doc
    except Exception:
        pass
    return None


def list_baselines() -> list[dict]:
    """列出全部已保存的服务端基线快照（按创建时间倒序）。"""
    root = backups_dir()
    if not os.path.isdir(root):
        return []
    items: list[dict] = []
    for entry in os.listdir(root):
        if not _SNAP_RE.fullmatch(entry):
            continue
        sdir = os.path.join(root, entry)
        if not os.path.isdir(sdir):
            continue
        mf = _read_manifest(sdir)
        if mf is not None:
            items.append(mf)
    items.sort(key=lambda x: int(x.get("created_at") or 0), reverse=True)
    return items


def save_baseline(
    name: str = "",
    note: str = "",
    *,
    include_db: bool = True,
    is_auto: bool = False,
) -> dict:
    """保存当前服务端状态为具名基线快照。"""
    with player.lock:
        now_ms = int(time.time() * 1000)
        ts_str = time.strftime("%Y%m%d_%H%M%S")
        disp_name = str(name or "").strip() or (f"自动备份 {ts_str}" if is_auto else f"基线快照 {ts_str}")
        slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", disp_name).strip("_")[:24]
        if not slug:
            slug = "auto" if is_auto else "snap"
        snap_id = f"{ts_str}_{now_ms % 1000:03d}_{uuid.uuid4().hex[:4]}_{slug}"
        sdir = _safe_snap_dir(snap_id)
        os.makedirs(sdir, exist_ok=True)

        try:
            # 保证 live_ops.json 已落盘再拷贝
            live_ops.get_all()
            ops_src = live_ops.path()
            has_ops = False
            if os.path.isfile(ops_src):
                shutil.copy2(ops_src, os.path.join(sdir, "live_ops.json"))
                has_ops = True

            has_srv = False
            if os.path.isfile(config.path):
                shutil.copy2(config.path, os.path.join(sdir, "server.json"))
                has_srv = True

            has_db = False
            if include_db:
                _sqlite_backup_to_file(os.path.join(sdir, "bd2.sqlite3"))
                has_db = True

            accts, users = _db_counts()
            size_bytes = _dir_size(sdir)
            manifest = {
                "id": snap_id,
                "name": disp_name,
                "note": str(note or "").strip(),
                "created_at": now_ms,
                "created_at_text": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now_ms / 1000.0)),
                "accounts": accts,
                "users": users,
                "size_bytes": size_bytes,
                "has_db": has_db,
                "has_ops": has_ops,
                "has_server_cfg": has_srv,
                "is_auto": bool(is_auto),
            }
            _atomic_write_json(os.path.join(sdir, "manifest.json"), manifest)
            manifest["size_bytes"] = _dir_size(sdir)
            _atomic_write_json(os.path.join(sdir, "manifest.json"), manifest)
            return manifest
        except Exception:
            shutil.rmtree(sdir, ignore_errors=True)
            raise


def restore_baseline(
    snap_id: str,
    *,
    restore_ops: bool = True,
    restore_db: bool = True,
    preserve_session_id: str = "",
) -> dict:
    """从指定基线快照还原（预先完整校验、先库后配置、失败自动补偿回滚并刷新全部缓存）。"""
    sdir = _safe_snap_dir(snap_id)
    if not os.path.isdir(sdir):
        raise FileNotFoundError(f"快照不存在: {snap_id}")
    manifest = _read_manifest(sdir)
    if manifest is None:
        raise FileNotFoundError(f"快照清单缺失或损坏: {snap_id}")
    if not restore_ops and not restore_db:
        raise ValueError("至少需要选择还原配置或还原数据库其中一项")

    ops_file = os.path.join(sdir, "live_ops.json")
    srv_file = os.path.join(sdir, "server.json")
    db_file = os.path.join(sdir, "bd2.sqlite3")

    if restore_ops and not os.path.isfile(ops_file) and not os.path.isfile(srv_file):
        raise FileNotFoundError("该快照不包含运营或服务端配置文件")
    if restore_db and not os.path.isfile(db_file):
        raise FileNotFoundError("该快照不包含数据库存档")

    # 1. 事前预检（失败直接中止，不动任何实时状态）
    if restore_ops:
        if os.path.isfile(ops_file):
            _validate_json_dict(ops_file, "live_ops.json")
        if os.path.isfile(srv_file):
            _validate_json_dict(srv_file, "server.json")
    if restore_db:
        _validate_sqlite_snapshot(db_file)

    with player.lock:
        # 2. 生成还原前安全备份
        auto_snap = save_baseline(
            name=f"还原前自动备份 ({manifest.get('name') or snap_id})",
            note=f"还原快照 {snap_id} 前自动留存",
            include_db=True,
            is_auto=True,
        )
        auto_dir = _safe_snap_dir(auto_snap["id"])

        try:
            # 3. 先还原数据库（并保留当前管理员 auth_web_session）
            if restore_db:
                saved_sess = None
                sid_clean = str(preserve_session_id or "").strip()
                if sid_clean:
                    try:
                        row = store.get_conn().execute(
                            "SELECT session_id, user_id, expires_at, created_at FROM auth_web_session WHERE session_id=?",
                            (sid_clean,),
                        ).fetchone()
                        if row is not None:
                            saved_sess = dict(row)
                    except Exception:
                        saved_sess = None

                _sqlite_restore_from_file(db_file)
                store.reset_thread_conn()
                store.invalidate_db_init()
                conn = store.init_db(force=True)
                auth_dom.ensure_default_admin()

                if saved_sess is not None:
                    uid = int(saved_sess["user_id"])
                    u_exists = conn.execute("SELECT 1 FROM auth_user WHERE id=?", (uid,)).fetchone()
                    if u_exists is not None:
                        with tx() as tconn:
                            tconn.execute(
                                "INSERT OR REPLACE INTO auth_web_session(session_id, user_id, expires_at, created_at) "
                                "VALUES(?,?,?,?)",
                                (
                                    saved_sess["session_id"],
                                    uid,
                                    int(saved_sess["expires_at"]),
                                    int(saved_sess["created_at"]),
                                ),
                            )

                # 清理游戏会话避免旧 Cookie 串档，并重置全局 player 视图
                user_store.clear_sessions()
                player.account = {}
                player.load()

            # 4. 再还原配置文件并重载
            if restore_ops:
                if os.path.isfile(ops_file):
                    _atomic_copy(ops_file, live_ops.path())
                    live_ops.reload()
                if os.path.isfile(srv_file):
                    _atomic_copy(srv_file, config.path)
                    config.reload()
        except Exception as orig_exc:
            # 补偿回滚至 auto_snap，防止形成“新配置 + 旧库”或损坏半态
            try:
                auto_db = os.path.join(auto_dir, "bd2.sqlite3")
                if restore_db and os.path.isfile(auto_db):
                    _sqlite_restore_from_file(auto_db)
                    store.reset_thread_conn()
                    store.invalidate_db_init()
                    store.init_db(force=True)
                    player.account = {}
                    player.load()
                if restore_ops:
                    auto_ops = os.path.join(auto_dir, "live_ops.json")
                    auto_srv = os.path.join(auto_dir, "server.json")
                    if os.path.isfile(auto_ops):
                        _atomic_copy(auto_ops, live_ops.path())
                        live_ops.reload()
                    if os.path.isfile(auto_srv):
                        _atomic_copy(auto_srv, config.path)
                        config.reload()
            except Exception as comp_exc:
                raise RuntimeError(
                    f"快照还原失败({orig_exc}) 且自动补偿回滚亦失败({comp_exc})，安全备份位于: {auto_snap['id']}"
                ) from orig_exc
            raise

    return {
        "restored": snap_id,
        "restore_ops": bool(restore_ops),
        "restore_db": bool(restore_db),
        "auto_backup_id": auto_snap["id"],
        "manifest": manifest,
    }


def reset_ops_to_baseline() -> dict:
    """将 Live-Ops 运营配置一键重置为纯净初始基线（重置前自动备份）。"""
    with player.lock:
        auto_snap = save_baseline(
            name="重置运营基线前自动备份",
            note="一键重置 Live-Ops 至纯净初始状态前自动留存",
            include_db=False,
            is_auto=True,
        )
        ops = live_ops.reset_to_default()
        return {
            "reset": True,
            "auto_backup_id": auto_snap["id"],
            "ops": ops,
        }


def sync_ops_from_templates(
    preserve_custom_notices: bool = True,
    sync_passes: bool = True,
    *,
    sync_trace: bool = True,
) -> dict:
    """从最新官方模板同步 Live-Ops 排期/EventHub/通行证/公告（同步前自动备份）。"""
    with player.lock:
        auto_snap = save_baseline(
            name="同步官方模板前自动备份",
            note="同步最新官方运营模板至 live_ops.json 前自动留存",
            include_db=False,
            is_auto=True,
        )
        imported_session = ""
        if sync_trace and not os.environ.get("BD2_LIVE_OPS_PATH"):
            try:
                from templates import templates
                from tools import sync_official_templates as sot

                if os.path.abspath(templates.raw_dir) == os.path.abspath(sot.DEFAULT_TEMPLATES_DIR):
                    latest_dir = sot.find_latest_official_trace()
                    if latest_dir:
                        cand_session = os.path.basename(os.path.abspath(latest_dir))
                        cur_source = ""
                        idx_path = os.path.join(sot.DEFAULT_TEMPLATES_DIR, "index.json")
                        if os.path.isfile(idx_path):
                            with open(idx_path, encoding="utf-8") as f:
                                idx_obj = json.load(f)
                            if isinstance(idx_obj, dict):
                                cur_source = str(((idx_obj.get("GachaInfo") or {}).get("source")) or "")
                        if cand_session and cand_session != cur_source:
                            tres = sot.sync_from_official_trace(latest_dir, update_live_ops=False)
                            if tres.get("ok") and tres.get("updated"):
                                imported_session = cand_session
            except Exception as e:
                print(f"[baseline] [!] 从本地 BD2Trace 预同步官方模板跳过: {e}")
        res = live_ops.sync_from_templates(
            preserve_custom_notices=preserve_custom_notices,
            sync_passes=sync_passes,
        )
        return {
            "synced": True,
            "auto_backup_id": auto_snap["id"],
            "trace_session": imported_session,
            "summary": res["summary"],
            "ops": res["ops"],
        }


def delete_baseline(snap_id: str) -> dict:
    """删除指定的基线快照目录。"""
    sdir = _safe_snap_dir(snap_id)
    if not os.path.isdir(sdir):
        raise FileNotFoundError(f"快照不存在: {snap_id}")
    shutil.rmtree(sdir)
    return {"deleted": snap_id}
