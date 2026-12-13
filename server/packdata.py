# -*- coding: utf-8 -*-
"""按"当前卡带"取内容表 + 跨包 id 校验。

背景（真机验证）：模板是从**某个特定包**抓的，凡是"内容按包变化"的接口，
直接回模板就会把别的包的 id 塞给客户端 → 客户端用当前包的表查不到 →
`DataNotFoundException` → 崩溃（实例：pack21 里出现了 pack1 的 FieldMonster id）。

所以：
* `current_pack()` 从状态里的 `PackInGameInfo.PackId` 取当前包（兜底 21）；
* `table_rows(pack, table)` 读 `analysis/export/pack<pack>/<table>.jsonl`；
* `filter_by_ids(rows, valid, key)` 把不在当前包表里的 id 丢掉并打日志。
"""
from __future__ import annotations

import json
import os

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXPORT = os.environ.get("BD2_EXPORT_DIR") or os.path.join(_REPO_ROOT, "analysis", "export")
_TABLE_CACHE: dict[tuple[int, str], list[dict]] = {}
_VALID_ID_CACHE: dict[tuple[int, str, str], set[int]] = {}
_MAP_ID_CACHE: dict[int, set[int]] = {}


def clear_cache() -> None:
    _TABLE_CACHE.clear()
    _VALID_ID_CACHE.clear()
    _MAP_ID_CACHE.clear()


def current_pack() -> int:
    """玩家当前所在卡带（从当前上下文/激活账号的 last_play_pack 读取）。"""
    import context
    from store.repos import account_repo
    try:
        ctx = context.current_context()
        aid = int(ctx.account_id) if (ctx and ctx.account_id) else account_repo.current_account_id()
        if aid:
            acct = account_repo.get_account_by_id(aid)
            if acct and int(acct.get("last_play_pack") or 0):
                return int(acct["last_play_pack"])
    except Exception:
        pass
    return 21


def table_path(pack: int, table: str) -> str:
    return os.path.join(EXPORT, f"pack{pack}", f"{table}.jsonl")


def table_rows(pack: int, table: str) -> list[dict]:
    key = (int(pack), str(table))
    cached = _TABLE_CACHE.get(key)
    if cached is not None:
        return cached
    path = table_path(pack, table)
    rows = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    rows.append(json.loads(line))
    except FileNotFoundError:
        _TABLE_CACHE[key] = []
        return []
    except Exception as e:
        print(f"[packdata] 读取 {table} (pack{pack}) 失败: {e}")
    _TABLE_CACHE[key] = rows
    return rows


def valid_ids(pack: int, table: str, key: str = "Id") -> set[int]:
    ckey = (int(pack), str(table), str(key))
    cached = _VALID_ID_CACHE.get(ckey)
    if cached is not None:
        return cached
    out = set()
    for r in table_rows(pack, table):
        v = r.get(key)
        if isinstance(v, list):
            v = v[0] if v else None
        if v is not None:
            try:
                out.add(int(v))
            except Exception:
                pass
    _VALID_ID_CACHE[ckey] = out
    return out


def filter_by_ids(rows: list[dict], ids: set[int], key: str, endpoint: str = "") -> list[dict]:
    kept, dropped = [], []
    for r in rows:
        try:
            v = int(r.get(key) or 0)
        except Exception:
            dropped.append(r.get(key))
            continue
        if not ids or v in ids:
            kept.append(r)
        else:
            dropped.append(v)
    if dropped:
        print(f"[packdata] {endpoint}: 丢弃跨包 id {dropped[:8]}"
              f"（当前包含 {len(ids)} 个合法 id）")
    return kept

def valid_map_ids(pack: int) -> set[int]:
    """当前包合法地图 id（取自 QuestTable<pack> 的 MapId）。"""
    p = int(pack)
    cached = _MAP_ID_CACHE.get(p)
    if cached is not None:
        return cached
    out = set()
    path = os.path.join(EXPORT, "common", f"QuestTable{p}.jsonl")
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                d = json.loads(line)
                if d.get("MapId"):
                    out.add(int(d["MapId"]))
    except Exception:
        pass
    _MAP_ID_CACHE[p] = out
    return out


def sanitize(obj: dict, pack: int | None = None, endpoint: str = "") -> dict:
    """把模板/状态里的"别包内容"剔掉：非法怪物 id、别包的 HuntingGroundInfo。

    只用于**按包变化**的接口（调用方负责限定范围），避免误伤战斗接口的 MonsterTable id。
    """
    pack = pack or current_pack()
    valid = valid_ids(pack, "FieldMonsterTable", "Id")
    valid_maps = valid_map_ids(pack)
    dropped = []

    def walk(node):
        if isinstance(node, dict):
            out = {}
            for k, v in node.items():
                if k == "HuntingGroundInfo" and isinstance(v, dict):
                    hp = v.get("PackId")
                    if hp and int(hp) != pack:
                        print(f"[packdata] {endpoint}: 丢弃别包 HuntingGroundInfo(PackId={hp}, 当前={pack})")
                        continue
                if k == "MapActiveInfo" and isinstance(v, list) and valid_maps:
                    kept = []
                    for m in v:
                        mid = int((m or {}).get("MapId") or 0)
                        if mid in valid_maps:
                            kept.append(m)
                        else:
                            print(f"[packdata] {endpoint}: 丢弃别包 MapActiveInfo(MapId={mid}, 当前包={pack})")
                    out[k] = walk(kept)
                    continue
                out[k] = walk(v)
            return out
        if isinstance(node, list):
            res = []
            for it in node:
                if isinstance(it, dict) and "MonsterId" in it:
                    mid = int(it.get("MonsterId") or 0)
                    if valid and mid not in valid:
                        dropped.append(mid)
                        continue
                res.append(walk(it))
            return res
        return node

    out = walk(obj)
    if dropped:
        print(f"[packdata] {endpoint}: 丢弃跨包怪物 id {dropped[:8]}（当前包 {pack}）")
    return out
