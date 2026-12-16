#!/usr/bin/env python3
"""批量从本地 BD2CDN 只读导出全角色 Spine 2D 图集与中文角色/服装目录。

输出结构（默认 D:\\AI\\bd2_dumped，位于仓库之外）：
  standing/<char_id>/   角色立绘站姿
  cutscene/<char_id>/   技能动画过场
  dating/<stem>/        心契之约互动 (illust_dating*)
  special/<stem>/       特殊/卡带 Spine (illust_special*, illust_pack*)
  catalog.json          中文角色与服装索引（供 BD2 Mod Studio 使用）
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
SERVER_DIR = REPO_ROOT / "server"
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

DEFAULT_CDN_ROOT = Path(r"D:\BD2CDN\StandaloneWindows64\HD\20261202213817")
DEFAULT_OUT_ROOT = Path(r"D:\AI\bd2_dumped")
FALLBACK_UNITY_VERSION = "2022.3.22f1"


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if s:
                rows.append(json.loads(s))
    return rows


def load_name_lookup() -> dict[str, Any]:
    """从 server/gamedata 只读表构建 char/costume/prestige/dating -> 中文名称映射。"""
    from gamedata._core import COMMON_TABLE_DIR, _pick_text

    table_dir = Path(COMMON_TABLE_DIR)
    char_names: dict[int, str] = {}
    for row in _load_jsonl(table_dir / "CharTable.jsonl"):
        uid = int(row.get("UniqueCharId") or 0)
        if uid <= 0 or uid in char_names:
            continue
        nm = _pick_text(int(row.get("CharNameTextId") or 0), prefer_name=True)
        if nm:
            char_names[uid] = nm

    costumes: dict[int, dict[str, Any]] = {}
    for row in _load_jsonl(table_dir / "CostumeTable.jsonl"):
        cid = int(row.get("Id") or 0)
        if cid <= 0:
            continue
        costumes[cid] = {
            "unique_char_id": int(row.get("UseUniqueCharId") or 0),
            "name": _pick_text(int(row.get("CostumeNameTextId") or 0), prefer_name=True),
        }

    prestige: dict[int, dict[str, Any]] = {}
    for row in _load_jsonl(table_dir / "PrestigeSkinTable.jsonl"):
        pid = int(row.get("Id") or 0)
        if pid <= 0:
            continue
        prestige[pid] = {
            "costume_id": int(row.get("CostumeId") or 0),
            "name": _pick_text(int(row.get("SkinNameTextId") or 0), prefer_name=True),
        }

    def _prefab_priority(e: dict[str, Any]) -> tuple[int, int, int]:
        cid = int(e.get("costume_id") or 0)
        did = int(e.get("design_id") or 0)
        has_name = 0 if e.get("char_name") else 1
        playable = 0 if (did in prestige or (0 < cid < 100000)) else 1
        return (has_name, playable, cid if cid > 0 else 9999999)

    prefab_map: dict[str, dict[str, Any]] = {}
    for row in _load_jsonl(table_dir / "CostumeDesignTable.jsonl"):
        did = int(row.get("Id") or 0)
        cid = int(row.get("CostumeId") or 0)
        prefab = str(row.get("PrefabName") or "").strip().lower()
        cinfo = costumes.get(cid, {})
        uid = int(cinfo.get("unique_char_id") or 0)
        if uid <= 0 and cid >= 10000:
            uid = cid // 100
        cname = cinfo.get("name") or ""
        if did in prestige:
            pname = prestige[did].get("name") or cname
            cname = f"{pname} (至臻)" if pname else "至臻皮肤"
        entry = {
            "unique_char_id": uid,
            "char_name": char_names.get(uid, ""),
            "costume_id": cid,
            "design_id": did,
            "costume_name": cname,
        }
        prio = _prefab_priority(entry)
        if prefab and (prefab not in prefab_map or prio < _prefab_priority(prefab_map[prefab])):
            prefab_map[prefab] = entry
        if did > 0:
            dkey = f"char{did:06d}"
            if dkey not in prefab_map or prio < _prefab_priority(prefab_map[dkey]):
                prefab_map[dkey] = entry

    dating_map: dict[str, dict[str, Any]] = {}
    for row in _load_jsonl(table_dir / "LobbySettingItemTable.jsonl"):
        res = str(row.get("InteractionResourceName") or "").strip().lower()
        if not res:
            continue
        cid = int(row.get("CostumeId") or 0)
        pid = int(row.get("PrestigeSkinId") or 0)
        eff_cid = (int(prestige[pid].get("costume_id") or 0) if pid in prestige else 0) or cid or pid
        cinfo = costumes.get(eff_cid, {})
        uid = int(cinfo.get("unique_char_id") or 0)
        if uid <= 0 and eff_cid >= 10000:
            uid = eff_cid // 100
        elif uid <= 0 and 1 <= eff_cid < 10000:
            uid = eff_cid // 10 if eff_cid >= 100 else eff_cid
        cname = ""
        if pid in prestige:
            cname = f"{prestige[pid].get('name') or ''} (至臻心契)".strip()
        elif eff_cid in costumes:
            cname = f"{costumes[eff_cid].get('name') or ''} (心契)".strip()
        else:
            item_nm = _pick_text(int(row.get("ItemNameTextId") or 0), prefer_name=True)
            if item_nm and item_nm != "（不使用）":
                cname = item_nm
        dating_map[res] = {
            "unique_char_id": uid,
            "char_name": char_names.get(uid, ""),
            "costume_id": eff_cid,
            "costume_name": cname or res,
        }

    return {
        "char_names": char_names,
        "costumes": costumes,
        "prestige": prestige,
        "prefab_map": prefab_map,
        "dating_map": dating_map,
    }


def resolve_display_info(category: str, item_id: str, lookup: dict[str, Any]) -> dict[str, Any]:
    """根据分类和资产 ID 解析中文角色名与服装名。"""
    low = item_id.lower()
    if category in ("standing", "cutscene"):
        info = lookup["prefab_map"].get(low)
        if not info:
            m = re.search(r"char(\d+)", low)
            if m:
                num = int(m.group(1))
                uid = num // 100 if num >= 10000 else num
                info = {
                    "unique_char_id": uid,
                    "char_name": lookup["char_names"].get(uid, ""),
                    "costume_id": num,
                    "costume_name": lookup["costumes"].get(num, {}).get("name", ""),
                }
        if info:
            return dict(info)
    elif category == "dating":
        info = lookup["dating_map"].get(low)
        if not info:
            base_low = re.sub(r"_[a-z0-9]+$", "", low)
            info = lookup["dating_map"].get(base_low)
        if info:
            return dict(info)

    return {
        "unique_char_id": 0,
        "char_name": "其他 / 特殊插画" if category == "special" else "未命名角色",
        "costume_id": 0,
        "costume_name": item_id,
    }


def collect_bundle_jobs(cdn_root: Path, out_root: Path) -> list[dict[str, str]]:
    jobs: list[dict[str, str]] = []
    char_base = cdn_root / "common-cutscenes-character_assets_cutscenes" / "character"
    if char_base.is_dir():
        for bpath in sorted(char_base.glob("char*\\skeletondata\\*.bundle")):
            name = bpath.name
            m_stand = re.match(r"^(char\d+)_", name, re.IGNORECASE)
            m_cut = re.match(r"^(cutscene_char\d+)_", name, re.IGNORECASE)
            if m_stand:
                item_id = m_stand.group(1).lower()
                jobs.append(
                    {
                        "category": "standing",
                        "item_id": item_id,
                        "bundle": str(bpath),
                        "out_dir": str(out_root / "standing" / item_id),
                    }
                )
            elif m_cut:
                raw_id = m_cut.group(1).lower()
                char_key = raw_id.replace("cutscene_", "", 1)
                jobs.append(
                    {
                        "category": "cutscene",
                        "item_id": char_key,
                        "bundle": str(bpath),
                        "out_dir": str(out_root / "cutscene" / char_key),
                    }
                )

    skel_base = cdn_root / "common-skeleton-data_assets_skeletondata"
    if skel_base.is_dir():
        for bpath in sorted(skel_base.glob("*.bundle")):
            stem = bpath.stem.lower()
            if stem.startswith("illust_dating"):
                jobs.append(
                    {
                        "category": "dating",
                        "item_id": stem,
                        "bundle": str(bpath),
                        "out_dir": str(out_root / "dating" / stem),
                    }
                )
            elif stem.startswith("illust_specia") or stem.startswith("illust_pack"):
                jobs.append(
                    {
                        "category": "special",
                        "item_id": stem,
                        "bundle": str(bpath),
                        "out_dir": str(out_root / "special" / stem),
                    }
                )
    return jobs


def _extract_atlas_page_names(atlas_text: str) -> list[str]:
    pages: list[str] = []
    for raw in atlas_text.splitlines():
        s = raw.strip()
        if s.lower().endswith(".png") and ":" not in s:
            pages.append(s)
    return pages


def _count_atlas_regions(atlas_text: str) -> int:
    return sum(1 for ln in atlas_text.splitlines() if ln.strip().startswith("bounds:"))


def _bundle_marker_path(out_dir: Path, bundle_path: str | Path) -> Path:
    safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(bundle_path).stem)
    return out_dir / f".done.{safe_stem}.json"


def export_one_bundle(job: dict[str, str], force: bool = False) -> dict[str, Any]:
    import UnityPy

    UnityPy.config.FALLBACK_UNITY_VERSION = FALLBACK_UNITY_VERSION
    out_dir = Path(job["out_dir"])
    marker = _bundle_marker_path(out_dir, job["bundle"])
    if marker.is_file() and not force:
        try:
            cached = json.loads(marker.read_text(encoding="utf-8"))
            has_skels = "skels" in cached and all(Path(sp).is_file() for sp in cached.get("skels", []))
            if not cached.get("atlases") or has_skels:
                cached["skipped"] = True
                return cached
        except Exception:
            pass

    out_dir.mkdir(parents=True, exist_ok=True)
    env = UnityPy.load(job["bundle"])

    atlases: dict[str, str] = {}
    skels: dict[str, bytes] = {}
    textures: dict[str, Any] = {}
    for obj in env.objects:
        t = obj.type.name
        if t == "TextAsset":
            try:
                data = obj.read()
                nm = str(getattr(data, "m_Name", "") or "")
                low_nm = nm.lower()
                if low_nm.endswith(".atlas"):
                    txt = data.m_Script
                    if isinstance(txt, bytes):
                        txt = txt.decode("utf-8", errors="replace")
                    atlases[nm] = txt
                elif low_nm.endswith(".skel"):
                    raw = data.m_Script
                    if isinstance(raw, str):
                        raw = raw.encode("utf-8", "surrogateescape")
                    skels[nm] = bytes(raw)
            except Exception:
                pass
        elif t == "Texture2D":
            try:
                data = obj.read()
                nm = str(getattr(data, "m_Name", "") or "")
                if nm:
                    textures[nm] = data
            except Exception:
                pass

    if not atlases:
        res = {
            "category": job["category"],
            "item_id": job["item_id"],
            "bundle": job["bundle"],
            "out_dir": str(out_dir),
            "atlases": [],
            "pngs": [],
            "skels": [],
            "region_count": 0,
            "skipped": False,
        }
        marker.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        return res

    tex_by_lower = {k.lower(): (k, v) for k, v in textures.items()}
    written_atlases: list[str] = []
    written_pngs: list[str] = []
    written_skels: list[str] = []
    seen_png_lower: set[str] = set()
    region_count = 0

    for sname, sbytes in sorted(skels.items()):
        skel_file = out_dir / f"{sname}.bytes"
        if force or not skel_file.is_file():
            skel_file.write_bytes(sbytes)
        written_skels.append(str(skel_file))

    for aname, atxt in sorted(atlases.items()):
        atlas_file = out_dir / f"{aname}.txt"
        if force or not atlas_file.is_file():
            atlas_file.write_text(atxt, encoding="utf-8")
        written_atlases.append(str(atlas_file))
        region_count += _count_atlas_regions(atxt)

        for page_png in _extract_atlas_page_names(atxt):
            stem_low = Path(page_png).stem.lower()
            if stem_low in tex_by_lower and page_png.lower() not in seen_png_lower:
                png_out = out_dir / page_png
                if force or not png_out.is_file():
                    _orig_k, tex_obj = tex_by_lower[stem_low]
                    im = tex_obj.image.convert("RGBA")
                    im.save(png_out, "PNG", compress_level=1)
                written_pngs.append(str(png_out))
                seen_png_lower.add(page_png.lower())

    # 若有未被 page 名精确匹配到的散落 Texture2D，仅在 written_pngs 为空时兜底导出
    if not written_pngs and textures:
        for tname, tex_obj in sorted(textures.items()):
            png_out = out_dir / f"{tname}.png"
            if force or not png_out.is_file():
                im = tex_obj.image.convert("RGBA")
                im.save(png_out, "PNG", compress_level=1)
            written_pngs.append(str(png_out))

    res = {
        "category": job["category"],
        "item_id": job["item_id"],
        "bundle": job["bundle"],
        "out_dir": str(out_dir),
        "atlases": written_atlases,
        "pngs": written_pngs,
        "skels": written_skels,
        "region_count": region_count,
        "skipped": False,
    }
    tmp_marker = out_dir / f"{marker.name}.tmp.{os.getpid()}"
    tmp_marker.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp_marker, marker)
    return res


def _worker_export(args: tuple[dict[str, str], bool]) -> dict[str, Any]:
    job, force = args
    try:
        return export_one_bundle(job, force=force)
    except Exception as e:
        return {
            "category": job["category"],
            "item_id": job["item_id"],
            "bundle": job["bundle"],
            "out_dir": job["out_dir"],
            "atlases": [],
            "pngs": [],
            "region_count": 0,
            "error": str(e),
        }


def build_catalog(results: list[dict[str, Any]], lookup: dict[str, Any], out_root: Path) -> dict[str, Any]:
    groups: dict[str, dict[str, Any]] = {}
    summary = {"total_atlases": 0, "standing": 0, "cutscene": 0, "dating": 0, "special": 0, "errors": 0}
    seen_atlases: set[str] = set()

    for r in results:
        if r.get("error"):
            summary["errors"] += 1
            continue
        atlases = r.get("atlases") or []
        if not atlases:
            continue
        cat = r["category"]
        item_id = r["item_id"]
        info = resolve_display_info(cat, item_id, lookup)
        uid = int(info.get("unique_char_id") or 0)
        resolved_name = (info.get("char_name") or "").strip()
        if resolved_name:
            cname = resolved_name
            gkey = f"name:{cname}"
        elif uid > 0:
            cname = f"角色 #{uid}"
            gkey = f"uid:{uid}"
        else:
            cname = "其他 / 特殊插画" if cat == "special" else "未命名角色"
            gkey = f"misc:{cname}"

        if gkey not in groups:
            groups[gkey] = {
                "unique_char_id": uid,
                "char_name": cname,
                "atlases": [],
            }
        elif uid > 0 and (groups[gkey]["unique_char_id"] <= 0 or uid < groups[gkey]["unique_char_id"]):
            groups[gkey]["unique_char_id"] = uid

        cat_label = {"standing": "立绘", "cutscene": "技能过场", "dating": "心契之约", "special": "特殊插画"}.get(cat, cat)
        costume_name = info.get("costume_name") or item_id
        for apath in atlases:
            norm_a = os.path.normcase(os.path.abspath(apath))
            if norm_a in seen_atlases:
                continue
            seen_atlases.add(norm_a)
            summary["total_atlases"] += 1
            summary[cat] = summary.get(cat, 0) + 1
            groups[gkey]["atlases"].append(
                {
                    "id": item_id,
                    "category": cat,
                    "category_label": cat_label,
                    "costume_id": int(info.get("costume_id") or 0),
                    "costume_name": costume_name,
                    "display_name": f"[{cat_label}] {costume_name} ({Path(apath).stem.replace('.atlas', '')})",
                    "atlas_path": apath,
                    "dir": r["out_dir"],
                    "pngs": r.get("pngs") or [],
                    "region_count": int(r.get("region_count") or 0),
                }
            )

    def _costume_group_key(a: dict[str, Any]) -> tuple[int, str]:
        raw = str(a.get("costume_name") or a.get("id") or "").strip()
        is_prestige = 0 if "(至臻" in raw else 1
        base_name = re.sub(r"\s*\((?:至臻心契|至臻|心契)\)\s*$", "", raw) or str(a.get("id") or "")
        return (is_prestige, base_name)

    cat_order = {"standing": 0, "cutscene": 1, "dating": 2, "special": 3}
    sorted_groups = sorted(
        groups.values(),
        key=lambda g: (0 if g["unique_char_id"] > 0 else 1, g["unique_char_id"] or 999999, g["char_name"]),
    )
    for g in sorted_groups:
        group_min_cid: dict[tuple[int, str], int] = {}
        for a in g["atlases"]:
            gk = _costume_group_key(a)
            cid = int(a.get("costume_id") or 0)
            if cid > 0 and (gk not in group_min_cid or cid < group_min_cid[gk]):
                group_min_cid[gk] = cid
        g["atlases"].sort(
            key=lambda a: (
                _costume_group_key(a)[0],
                group_min_cid.get(_costume_group_key(a), 9999999),
                _costume_group_key(a)[1],
                cat_order.get(a["category"], 9),
                a["id"],
                a["display_name"],
            )
        )

    catalog = {
        "generated_at_epoch": int(time.time()),
        "out_root": str(out_root),
        "summary": summary,
        "characters": sorted_groups,
    }
    (out_root / "catalog.json").write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8")
    return catalog


def _default_cdn_root() -> Path:
    env_val = (os.environ.get("BD2_CDN_ROOT") or "").strip()
    if env_val:
        return Path(env_val)
    return DEFAULT_CDN_ROOT


def _default_out_root() -> Path:
    env_val = (os.environ.get("BD2_MOD_STUDIO_DUMPED_ROOT") or "").strip()
    if env_val:
        return Path(env_val)
    if DEFAULT_OUT_ROOT.exists():
        return DEFAULT_OUT_ROOT
    return REPO_ROOT / "tools" / "work" / "bd2_dumped"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="批量从本地 BD2CDN 只读导出全角色 Spine 2D 图集")
    parser.add_argument("--cdn", default=str(_default_cdn_root()), help="BD2CDN HD 资源根目录")
    parser.add_argument("--out", default=str(_default_out_root()), help="图集导出目录（建议 D:\\AI\\bd2_dumped 或 tools\\work\\bd2_dumped）")
    parser.add_argument("--workers", type=int, default=min(8, os.cpu_count() or 4), help="并发导出进程数")
    parser.add_argument("--force", action="store_true", help="忽略缓存标记强制重新导出")
    args = parser.parse_args(argv)

    cdn_root = Path(args.cdn).resolve()
    out_root = Path(args.out).resolve()
    out_root.mkdir(parents=True, exist_ok=True)

    t0 = time.monotonic()
    jobs = collect_bundle_jobs(cdn_root, out_root)
    print(f"FOUND_BUNDLES={len(jobs)} cdn={cdn_root} out={out_root}")

    results: list[dict[str, Any]] = []
    if args.workers <= 1:
        for idx, j in enumerate(jobs, 1):
            r = _worker_export((j, args.force))
            results.append(r)
            if idx % 50 == 0 or idx == len(jobs):
                print(f"PROGRESS {idx}/{len(jobs)}")
    else:
        with concurrent.futures.ProcessPoolExecutor(max_workers=args.workers) as pool:
            for idx, r in enumerate(pool.map(_worker_export, [(j, args.force) for j in jobs]), 1):
                results.append(r)
                if idx % 50 == 0 or idx == len(jobs):
                    print(f"PROGRESS {idx}/{len(jobs)}")

    lookup = load_name_lookup()
    catalog = build_catalog(results, lookup, out_root)
    elapsed = time.monotonic() - t0
    print(
        f"EXPORT_DONE elapsed={elapsed:.1f}s characters={len(catalog['characters'])} "
        f"summary={json.dumps(catalog['summary'], ensure_ascii=False)}"
    )
    if catalog["summary"]["errors"] > 0:
        for r in results:
            if r.get("error"):
                print(f"ERR {r['bundle']}: {r['error']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
