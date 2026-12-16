#!/usr/bin/env python3
"""BD2 Mod Studio — 本地 Spine 2D 可视化选区、提示词出图与热装配工作台后端。

运行于 127.0.0.1:8199（仅使用 Python 标准库 + PIL + tools/spine_atlas_tool.py）。
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import dataclasses
import hashlib
import io
import json
import mimetypes
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

from PIL import Image, ImageChops

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools import spine_atlas_tool as sat


def _resolve_default_path(env_key: str, legacy_path: Path, repo_fallback: Path) -> Path:
    env_val = (os.environ.get(env_key) or "").strip()
    if env_val:
        return Path(env_val)
    if legacy_path.exists():
        return legacy_path
    return repo_fallback


def _resolve_default_dump_exe() -> Path:
    env_val = (os.environ.get("BD2_MOD_STUDIO_DUMP_EXE") or "").strip()
    if env_val:
        return Path(env_val)
    repo_exe = REPO_ROOT / "tools" / "dump_spine_polygons.exe"
    if repo_exe.is_file():
        return repo_exe
    legacy_exe = Path(r"D:\AI\work\dump_spine_polygons.exe")
    if legacy_exe.is_file():
        return legacy_exe
    return repo_exe


def _resolve_default_comfy_url() -> str:
    return (os.environ.get("BD2_MOD_STUDIO_COMFYUI_URL") or "").strip() or "http://127.0.0.1:8188"


@dataclasses.dataclass
class StudioConfig:
    dumped_root: Path = dataclasses.field(
        default_factory=lambda: _resolve_default_path(
            "BD2_MOD_STUDIO_DUMPED_ROOT", Path(r"D:\AI\bd2_dumped"), REPO_ROOT / "tools" / "work" / "bd2_dumped"
        )
    )
    extra_dumped_root: Path = REPO_ROOT / "mods" / "_dumped"
    mods_dir: Path = dataclasses.field(
        default_factory=lambda: Path((os.environ.get("BD2_MOD_STUDIO_MODS_DIR") or "").strip())
        if (os.environ.get("BD2_MOD_STUDIO_MODS_DIR") or "").strip()
        else REPO_ROOT / "mods"
    )
    work_dir: Path = dataclasses.field(
        default_factory=lambda: _resolve_default_path(
            "BD2_MOD_STUDIO_WORK_DIR", Path(r"D:\AI\work\studio"), REPO_ROOT / "tools" / "work" / "studio"
        )
    )
    thumbs_dir: Path = dataclasses.field(
        default_factory=lambda: _resolve_default_path(
            "BD2_MOD_STUDIO_THUMBS_DIR", Path(r"D:\AI\work\_thumbs"), REPO_ROOT / "tools" / "work" / "_thumbs"
        )
    )
    previews_dir: Path = dataclasses.field(
        default_factory=lambda: _resolve_default_path(
            "BD2_MOD_STUDIO_PREVIEWS_DIR", Path(r"D:\AI\work\_previews"), REPO_ROOT / "tools" / "work" / "_previews"
        )
    )
    dump_exe_path: Path = dataclasses.field(default_factory=_resolve_default_dump_exe)
    comfy_root: Path = dataclasses.field(
        default_factory=lambda: _resolve_default_path(
            "BD2_MOD_STUDIO_COMFY_ROOT", Path(r"D:\AI\ComfyUI_windows_portable\ComfyUI"), REPO_ROOT / "ComfyUI"
        )
    )
    comfyui_url: str = dataclasses.field(default_factory=_resolve_default_comfy_url)
    start_comfyui_script: Path = dataclasses.field(
        default_factory=lambda: _resolve_default_path(
            "BD2_MOD_STUDIO_START_COMFY_SCRIPT", Path(r"D:\AI\start_comfyui.ps1"), REPO_ROOT / "tools" / "start_comfyui.ps1"
        )
    )
    ui_html_path: Path = Path(__file__).resolve().with_name("mod_studio_ui.html")


def _allowed_roots(cfg: StudioConfig) -> list[Path]:
    return [
        cfg.dumped_root.resolve(),
        cfg.extra_dumped_root.resolve(),
        cfg.mods_dir.resolve(),
        cfg.work_dir.resolve(),
        cfg.thumbs_dir.resolve(),
        cfg.previews_dir.resolve(),
    ]


def is_allowed_path(path: str | Path, cfg: StudioConfig) -> bool:
    try:
        rp = Path(path).resolve()
    except Exception:
        return False
    for root in _allowed_roots(cfg):
        try:
            rp.relative_to(root)
            return True
        except ValueError:
            continue
    return False


def is_inside(path: str | Path, root: Path) -> bool:
    try:
        Path(path).resolve().relative_to(root.resolve())
        return True
    except Exception:
        return False


_ACTIVE_PIN_LOCK = threading.Lock()
_ACTIVE_PIN_COUNTS: dict[Path, int] = {}
_RUNS_DIR_LOCK = threading.Lock()


class _CandidateInUseError(RuntimeError):
    pass


def _pin_run_files(paths: list[Path | None]) -> list[Path]:
    pinned: list[Path] = []
    with _ACTIVE_PIN_LOCK:
        for p in paths:
            if p is None:
                continue
            rp = Path(p).resolve()
            _ACTIVE_PIN_COUNTS[rp] = _ACTIVE_PIN_COUNTS.get(rp, 0) + 1
            pinned.append(rp)
    return pinned


def _unpin_run_files(pinned: list[Path]) -> None:
    with _ACTIVE_PIN_LOCK:
        for rp in pinned:
            cnt = _ACTIVE_PIN_COUNTS.get(rp, 0)
            if cnt <= 1:
                _ACTIVE_PIN_COUNTS.pop(rp, None)
            else:
                _ACTIVE_PIN_COUNTS[rp] = cnt - 1


def _collect_pinned_keep_paths(runs_dir: Path) -> set[Path]:
    keep: set[Path] = set()
    runs_res = runs_dir.resolve()
    for sc_path in runs_dir.glob("run_*.json"):
        try:
            sc = json.loads(sc_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(sc, dict) or not sc.get("pinned"):
            continue
        png_path = sc_path.with_suffix(".png")
        if not png_path.is_file():
            continue
        keep.add(sc_path.resolve())
        keep.add(png_path.resolve())
        mk = sc.get("mask_path")
        if mk:
            try:
                mk_p = Path(str(mk)).resolve()
                mk_p.relative_to(runs_res)
                if mk_p.is_file():
                    keep.add(mk_p)
            except Exception:
                pass
    return keep


def _prune_runs_dir(runs_dir: Path, keep_paths: set[Path]) -> None:
    if not runs_dir.is_dir():
        return
    with _RUNS_DIR_LOCK:
        keep_resolved = {p.resolve() for p in keep_paths}
        keep_resolved.update(_collect_pinned_keep_paths(runs_dir))
        with _ACTIVE_PIN_LOCK:
            keep_resolved.update(_ACTIVE_PIN_COUNTS.keys())
        for entry in runs_dir.iterdir():
            if not entry.is_file():
                continue
            name = entry.name.lower()
            is_generated = (
                (name.startswith("run_") and name.endswith((".png", ".json")))
                or (name.startswith(("mask_", "poly_mask_")) and name.endswith(".png"))
            )
            if not is_generated or entry.resolve() in keep_resolved:
                continue
            try:
                entry.unlink()
            except OSError:
                pass


def _list_runs_dir_candidates(
    runs_dir: Path,
    meta_key: str,
    default_meta_path: Path,
    default_mask_path: Path | None = None,
) -> list[dict[str, Any]]:
    if not runs_dir.is_dir():
        return []
    pinned_rows: list[tuple[float, float, dict[str, Any]]] = []
    normal_rows: list[tuple[float, dict[str, Any]]] = []
    default_mask_str = str(default_mask_path.resolve()) if default_mask_path is not None else None
    with _RUNS_DIR_LOCK:
        for rp in runs_dir.glob("run_*.png"):
            if not rp.is_file():
                continue
            try:
                mtime = rp.stat().st_mtime
            except OSError:
                continue
            sidecar: dict[str, Any] = {}
            sc_path = rp.with_suffix(".json")
            if sc_path.is_file():
                try:
                    loaded = json.loads(sc_path.read_text(encoding="utf-8"))
                    if isinstance(loaded, dict):
                        sidecar = loaded
                except Exception:
                    pass
            is_pinned = bool(sidecar.get("pinned"))
            pinned_at = sidecar.get("pinned_at")
            item = {
                "path": str(rp.resolve()),
                "url": _file_url(rp),
                "name": rp.name,
                meta_key: sidecar.get(meta_key) or str(default_meta_path.resolve()),
                "mask_path": sidecar.get("mask_path") or default_mask_str,
                "seed": sidecar.get("seed", "-"),
                "engine": sidecar.get("engine") or "sdxl",
                "model_name": sidecar.get("model_name") or "",
                "pinned": is_pinned,
                "pinned_at": pinned_at if is_pinned else None,
            }
            if is_pinned:
                try:
                    pin_ts = float(pinned_at or 0.0)
                except (TypeError, ValueError):
                    pin_ts = 0.0
                pinned_rows.append((pin_ts, mtime, item))
            else:
                normal_rows.append((mtime, item))
    pinned_rows.sort(key=lambda t: (t[0], t[1]), reverse=True)
    normal_rows.sort(key=lambda t: t[0], reverse=True)
    return [t[2] for t in pinned_rows[:48]] + [t[1] for t in normal_rows[:MAX_BATCH_COUNT]]


def _validate_run_candidate_path(path_str: str | Path, cfg: StudioConfig) -> Path:
    if not path_str or not is_inside(path_str, cfg.work_dir):
        raise PermissionError("Invalid or disallowed candidate path")
    rp = Path(path_str).resolve()
    if rp.parent.name != "runs" or not rp.name.lower().startswith("run_") or rp.suffix.lower() != ".png":
        raise PermissionError("Path is not a generated run candidate PNG")
    return rp


def set_candidate_pinned(cand_path: str | Path, pinned: bool, cfg: StudioConfig) -> dict[str, Any]:
    rp = _validate_run_candidate_path(cand_path, cfg)
    with _RUNS_DIR_LOCK:
        if not rp.is_file():
            raise FileNotFoundError(f"Candidate image not found: {rp}")
        sc_path = rp.with_suffix(".json")
        sc: dict[str, Any] = {}
        if sc_path.is_file():
            try:
                loaded = json.loads(sc_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    sc = loaded
            except Exception:
                sc = {}
        pin_flag = bool(pinned)
        pinned_at = round(time.time(), 3) if pin_flag else None
        sc["pinned"] = pin_flag
        sc["pinned_at"] = pinned_at
        tmp_sc = sc_path.with_name(f".{sc_path.name}.{os.getpid()}.tmp")
        tmp_sc.write_text(json.dumps(sc, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp_sc, sc_path)
    return {"ok": True, "path": str(rp), "pinned": pin_flag, "pinned_at": pinned_at}


def _box_selection_signature(meta_obj: dict[str, Any]) -> tuple[str, tuple[str, ...], tuple[str, ...], str]:
    atlas_s = str(Path(str(meta_obj.get("atlas_path") or "")).resolve()).lower() if meta_obj.get("atlas_path") else ""
    regs = tuple(sorted({str(r).strip().lower() for r in (meta_obj.get("regions") or []) if str(r).strip()}))
    refs = tuple(sorted({str(r).strip().lower() for r in (meta_obj.get("ref_regions") or []) if str(r).strip()}))
    anim_s = str(meta_obj.get("anim") or "").strip()
    return (atlas_s, regs, refs, anim_s)


def _matching_sibling_box_dirs(box_meta_path: Path) -> list[tuple[Path, Path]]:
    """返回同图集目录下与当前选区 (atlas, regions, ref_regions, anim) 一致的兄弟 box_dir 及 box_meta.json。"""
    cur_meta_p = box_meta_path.resolve()
    cur_dir = cur_meta_p.parent
    parent_dir = cur_dir.parent
    if not cur_meta_p.is_file() or not parent_dir.is_dir():
        return []
    try:
        cur_sig = _box_selection_signature(json.loads(cur_meta_p.read_text(encoding="utf-8")))
    except Exception:
        return []
    out: list[tuple[Path, Path]] = []
    for sib in parent_dir.iterdir():
        if not sib.is_dir() or sib.resolve() == cur_dir:
            continue
        sib_meta = sib / "box_meta.json"
        if not sib_meta.is_file():
            continue
        try:
            sib_sig = _box_selection_signature(json.loads(sib_meta.read_text(encoding="utf-8")))
        except Exception:
            continue
        if sib_sig == cur_sig:
            out.append((sib, sib_meta))
    return out


def _list_composite_box_candidates(box_meta_path: Path, default_mask_path: Path | None = None) -> list[dict[str, Any]]:
    cur_meta_p = box_meta_path.resolve()
    cur_runs = cur_meta_p.parent / "runs"
    cur_editable: list[str] = []
    cur_refs: list[str] = []
    try:
        cur_bm = json.loads(cur_meta_p.read_text(encoding="utf-8"))
        cur_editable = [str(r) for r in (cur_bm.get("editable_regions") or cur_bm.get("regions") or []) if str(r).strip()]
        cur_refs = [str(r) for r in (cur_bm.get("reference_regions") or cur_bm.get("ref_regions") or []) if str(r).strip()]
    except Exception:
        pass

    cur_items = _list_runs_dir_candidates(cur_runs, "box_meta_path", box_meta_path, default_mask_path=default_mask_path)
    for item in cur_items:
        item["editable_regions"] = list(cur_editable)
        item["reference_regions"] = list(cur_refs)

    seen_paths = {item["path"] for item in cur_items}
    extra_pinned: list[dict[str, Any]] = []
    for sib_dir, sib_meta in _matching_sibling_box_dirs(box_meta_path):
        sib_runs = sib_dir / "runs"
        sib_mask = sib_dir / "box_mask.png"
        sib_editable = list(cur_editable)
        sib_refs = list(cur_refs)
        try:
            sib_bm = json.loads(sib_meta.read_text(encoding="utf-8"))
            sib_editable = [str(r) for r in (sib_bm.get("editable_regions") or sib_bm.get("regions") or []) if str(r).strip()]
            sib_refs = [str(r) for r in (sib_bm.get("reference_regions") or sib_bm.get("ref_regions") or []) if str(r).strip()]
        except Exception:
            pass
        for item in _list_runs_dir_candidates(
            sib_runs,
            "box_meta_path",
            sib_meta,
            default_mask_path=sib_mask if sib_mask.is_file() else default_mask_path,
        ):
            if item.get("pinned") and item["path"] not in seen_paths:
                seen_paths.add(item["path"])
                item["editable_regions"] = list(sib_editable)
                item["reference_regions"] = list(sib_refs)
                extra_pinned.append(item)

    pinned_all = [x for x in cur_items if x.get("pinned")] + extra_pinned
    pinned_all.sort(key=lambda x: float(x.get("pinned_at") or 0.0), reverse=True)
    normal_all = [x for x in cur_items if not x.get("pinned")]
    return pinned_all[:48] + normal_all


def unpin_all_candidates(target_meta_path: Path, cfg: StudioConfig) -> dict[str, Any]:
    if not is_inside(target_meta_path, cfg.work_dir):
        raise PermissionError("Invalid or disallowed meta path")
    resolved_meta = target_meta_path.resolve()
    target_runs_dirs = [resolved_meta.parent / "runs"]
    if resolved_meta.name == "box_meta.json":
        for sib_dir, _ in _matching_sibling_box_dirs(resolved_meta):
            target_runs_dirs.append(sib_dir / "runs")
    count = 0
    with _RUNS_DIR_LOCK:
        for runs_dir in target_runs_dirs:
            if not runs_dir.is_dir():
                continue
            for sc_path in runs_dir.glob("run_*.json"):
                if not sc_path.is_file():
                    continue
                try:
                    sc = json.loads(sc_path.read_text(encoding="utf-8"))
                except Exception:
                    continue
                if not isinstance(sc, dict) or not sc.get("pinned"):
                    continue
                sc["pinned"] = False
                sc["pinned_at"] = None
                tmp_sc = sc_path.with_name(f".{sc_path.name}.{os.getpid()}.tmp")
                tmp_sc.write_text(json.dumps(sc, ensure_ascii=False, indent=2), encoding="utf-8")
                os.replace(tmp_sc, sc_path)
                count += 1
    return {"ok": True, "unpinned_count": count}


def delete_candidate_run(cand_path: str | Path, cfg: StudioConfig) -> dict[str, Any]:
    rp = _validate_run_candidate_path(cand_path, cfg)
    runs_dir = rp.parent.resolve()
    with _RUNS_DIR_LOCK:
        with _ACTIVE_PIN_LOCK:
            if rp in _ACTIVE_PIN_COUNTS:
                raise _CandidateInUseError("该候选图正作为当前生图任务的精修底图，请等待生成结束或停止后再删除")
            active_pins = set(_ACTIVE_PIN_COUNTS.keys())
        sc_path = rp.with_suffix(".json")
        mask_candidate: Path | None = None
        if sc_path.is_file():
            try:
                sc = json.loads(sc_path.read_text(encoding="utf-8"))
                if isinstance(sc, dict) and sc.get("mask_path"):
                    mk_p = Path(str(sc["mask_path"])).resolve()
                    if (
                        is_inside(mk_p, runs_dir)
                        and mk_p.parent == runs_dir
                        and mk_p.name.lower().startswith(("mask_", "poly_mask_"))
                        and mk_p.suffix.lower() == ".png"
                    ):
                        mask_candidate = mk_p
            except Exception:
                pass
        rp.unlink(missing_ok=True)
        sc_path.unlink(missing_ok=True)
        if mask_candidate is not None and mask_candidate.is_file() and mask_candidate not in active_pins:
            still_used = False
            for other_sc in runs_dir.glob("run_*.json"):
                try:
                    osc = json.loads(other_sc.read_text(encoding="utf-8"))
                    if isinstance(osc, dict) and osc.get("mask_path") and Path(str(osc["mask_path"])).resolve() == mask_candidate:
                        still_used = True
                        break
                except Exception:
                    continue
            if not still_used:
                try:
                    mask_candidate.unlink(missing_ok=True)
                except OSError:
                    pass
    return {"ok": True, "deleted": True, "path": str(rp)}


def _resolve_refine_base_image(
    raw_path: str,
    expected_meta_key: str,
    expected_meta_path: Path,
    cfg: StudioConfig,
) -> tuple[Path | None, Path | None]:
    src = (raw_path or "").strip()
    if not src:
        return None, None
    if not is_inside(src, cfg.work_dir):
        raise PermissionError("Disallowed base_image_path")
    base_p = Path(src).resolve()
    if not base_p.is_file():
        raise FileNotFoundError("指定的精修底图已不存在，请点击「恢复原底图」后重新生成")
    sc_path = base_p.with_suffix(".json")
    if not sc_path.is_file():
        raise ValueError("精修底图缺少元数据，无法确认归属")
    sc = json.loads(sc_path.read_text(encoding="utf-8"))
    sc_meta = sc.get(expected_meta_key)
    if not sc_meta:
        raise ValueError("精修底图缺少元数据，无法确认归属")
    if Path(sc_meta).resolve() != expected_meta_path.resolve():
        # 多选复合历史图及跨 box_key 已保留图在重新准备时因 mods_sig 变化会生成新 box_key；同图集、同部件、同框选区域则允许精修接力
        part_hist_root = cfg.work_dir / "_part_history"
        comp_root = cfg.work_dir / "_composite"
        allowed_cross_box = False
        if not is_inside(base_p, cfg.work_dir):
            raise PermissionError("Disallowed base_image_path")
        allowed_cross_box = False
        if expected_meta_key == "box_meta_path" and (
            is_inside(base_p, part_hist_root)
            or (is_inside(base_p, comp_root) and bool(sc.get("pinned")) and Path(sc_meta).is_file())
        ):
            try:
                cur_bm = json.loads(expected_meta_path.read_text(encoding="utf-8"))
                src_bm = sc if is_inside(base_p, part_hist_root) else json.loads(Path(sc_meta).read_text(encoding="utf-8"))
                same_atlas = Path(src_bm.get("atlas_path") or "").resolve() == Path(cur_bm.get("atlas_path") or "").resolve()
                sc_regs = {str(r).strip().lower() for r in (src_bm.get("regions") or []) if str(r).strip()}
                cur_regs = {str(r).strip().lower() for r in (cur_bm.get("regions") or []) if str(r).strip()}
                sc_refs = {str(r).strip().lower() for r in (src_bm.get("ref_regions") or []) if str(r).strip()}
                cur_refs = {str(r).strip().lower() for r in (cur_bm.get("ref_regions") or []) if str(r).strip()}
                same_anim = str(src_bm.get("anim") or "") == str(cur_bm.get("anim") or "")
                same_crop = src_bm.get("crop") == cur_bm.get("crop")
                same_size = int(src_bm.get("canvas_size") or 0) == int(cur_bm.get("canvas_size") or 0)
                allowed_cross_box = bool(
                    same_atlas and sc_regs and sc_regs == cur_regs and sc_refs == cur_refs
                    and same_anim and same_crop and same_size
                )
            except Exception:
                allowed_cross_box = False
        elif expected_meta_key == "meta_path" and is_inside(base_p, part_hist_root):
            try:
                cur_m = json.loads(expected_meta_path.read_text(encoding="utf-8"))
                same_atlas = Path(sc.get("atlas_path") or "").resolve() == Path(cur_m.get("atlas_path") or "").resolve()
                sc_regs = {str(r).strip().lower() for r in (sc.get("regions") or []) if str(r).strip()}
                cur_reg = str(cur_m.get("region_name") or "").strip().lower()
                allowed_cross_box = bool(same_atlas and cur_reg and cur_reg in sc_regs)
            except Exception:
                allowed_cross_box = False
        if not allowed_cross_box:
            raise ValueError("精修底图与当前编辑部件/区域不匹配")
    prev_mask: Path | None = None
    if sc.get("mask_path"):
        cand_m = Path(sc["mask_path"]).resolve()
        if cand_m.is_file() and is_inside(cand_m, cfg.work_dir):
            prev_mask = cand_m
    return base_p, prev_mask


def _scan_models(folder: Path, exts: tuple[str, ...]) -> list[str]:
    if not folder.is_dir():
        return []
    out: list[str] = []
    for p in sorted(folder.rglob("*")):
        if p.is_file() and p.suffix.lower() in exts:
            out.append(p.relative_to(folder).as_posix())
    return out


def _probe_comfyui(url: str) -> dict[str, Any]:
    base = url.rstrip("/")
    try:
        stats = sat._http_json(f"{base}/system_stats", timeout=3)
        devices = stats.get("devices") or []
        dev = devices[0] if devices else {}
        return {
            "online": True,
            "device": dev.get("name", ""),
            "vram_total_mb": round((dev.get("vram_total") or 0) / (1024 * 1024)),
            "vram_free_mb": round((dev.get("vram_free") or 0) / (1024 * 1024)),
        }
    except Exception as e:
        return {"online": False, "error": str(e)}


def _active_mod_names(mods_dir: Path) -> set[str]:
    if not mods_dir.is_dir():
        return set()
    return {p.name.lower() for p in mods_dir.iterdir() if p.is_file() and p.suffix.lower() == ".png"}


def load_merged_catalog(cfg: StudioConfig, query: str = "") -> dict[str, Any]:
    cat_file = cfg.dumped_root / "catalog.json"
    if cat_file.is_file():
        data = json.loads(cat_file.read_text(encoding="utf-8"))
        characters = data.get("characters", [])
        summary = data.get("summary", {})
    else:
        characters = []
        summary = {"total_atlases": 0, "standing": 0, "cutscene": 0, "dating": 0, "special": 0}

    # 补充挂载 mods/_dumped/ 下的手动 F9 导出目录（若有尚未覆盖到 catalog 的）
    known_dirs = set()
    for ch in characters:
        for a in ch.get("atlases", []):
            known_dirs.add(str(Path(a.get("atlas_path", "")).resolve()).lower())

    extra_atlases: list[dict[str, Any]] = []
    if cfg.extra_dumped_root.is_dir():
        for ap in sorted(cfg.extra_dumped_root.rglob("*.atlas.txt")):
            rap = str(ap.resolve()).lower()
            if rap in known_dirs:
                continue
            extra_atlases.append(
                {
                    "id": ap.stem.replace(".atlas", ""),
                    "category": "dumped",
                    "category_label": "游戏内F9导出",
                    "costume_id": 0,
                    "costume_name": ap.parent.name,
                    "display_name": f"[F9导出] {ap.parent.name} ({ap.stem.replace('.atlas', '')})",
                    "atlas_path": str(ap.resolve()),
                    "dir": str(ap.parent.resolve()),
                    "pngs": [str(p.resolve()) for p in sorted(ap.parent.glob("*.png"))],
                    "region_count": 0,
                }
            )

    if extra_atlases:
        characters = list(characters) + [
            {"unique_char_id": -1, "char_name": "游戏内 F9 手动导出", "atlases": extra_atlases}
        ]

    active_mods = _active_mod_names(cfg.mods_dir)
    q = query.strip().lower()
    filtered_chars: list[dict[str, Any]] = []
    for ch in characters:
        cname = ch.get("char_name", "")
        uid_str = str(ch.get("unique_char_id", ""))
        matched_atlases: list[dict[str, Any]] = []
        char_matches = bool(q) and (q in cname.lower() or q == uid_str)
        for a in ch.get("atlases", []):
            hay = " ".join(
                [
                    cname,
                    uid_str,
                    str(a.get("id", "")),
                    str(a.get("costume_name", "")),
                    str(a.get("display_name", "")),
                    str(a.get("category_label", "")),
                ]
            ).lower()
            if not q or char_matches or q in hay:
                png_names = {Path(p).name.lower() for p in a.get("pngs", [])}
                a_copy = dict(a)
                a_copy["has_active_mod"] = bool(png_names & active_mods)
                matched_atlases.append(a_copy)
        if matched_atlases:
            filtered_chars.append(
                {
                    "unique_char_id": ch.get("unique_char_id", 0),
                    "char_name": cname,
                    "has_active_mod": any(a["has_active_mod"] for a in matched_atlases),
                    "atlases": matched_atlases,
                }
            )

    return {
        "summary": summary,
        "active_mods": sorted(active_mods),
        "characters": filtered_chars,
    }


_MOD_DIFF_CACHE: dict[tuple[str, str], tuple[str, dict[str, str]]] = {}


def _rgba_max_diff_channel(img_a: Image.Image, img_b: Image.Image) -> Image.Image:
    diff = ImageChops.difference(img_a, img_b)
    r_c, g_c, b_c, a_c = diff.split()
    rgb_max = ImageChops.lighter(ImageChops.lighter(r_c, g_c), b_c)
    # 两边均为 alpha=0（完全透明）的像素，Unity 图集边缘常有不可见 RGB 溢出色，不应判作改图差异
    vis = ImageChops.lighter(img_a.getchannel("A"), img_b.getchannel("A")).point(
        lambda v: 255 if v > 0 else 0, mode="L"
    )
    return ImageChops.lighter(a_c, ImageChops.darker(rgb_max, vis))


def _detect_modified_regions_for_atlas(
    atlas_path: Path,
    cfg: StudioConfig,
    pages: list[Any] | None = None,
) -> dict[str, str]:
    """对比官方原图与 mods/ 现存贴图，返回 {region_name.lower(): 'hidden' | 'edited'}。"""
    if not cfg.mods_dir.is_dir():
        return {}
    if pages is None:
        pages = sat.parse_atlas(atlas_path)
    mods_sig = _mods_signature_for_atlas(atlas_path, cfg.mods_dir, True)
    cache_key = (str(cfg.mods_dir.resolve()), str(atlas_path.resolve()))
    cached = _MOD_DIFF_CACHE.get(cache_key)
    if cached and cached[0] == mods_sig:
        return dict(cached[1])

    active_pages: list[tuple[Any, Path]] = []
    for page in pages:
        mp = (cfg.mods_dir / Path(page.name).name).resolve()
        if is_inside(mp, cfg.mods_dir) and mp.is_file() and page.path.is_file():
            active_pages.append((page, mp))

    if not active_pages:
        if len(_MOD_DIFF_CACHE) >= 64:
            _MOD_DIFF_CACHE.clear()
        _MOD_DIFF_CACHE[cache_key] = (mods_sig, {})
        return {}

    poly_data = sat.load_atlas_polygons(atlas_path)
    result: dict[str, str] = {}
    for page, mod_path in active_pages:
        with Image.open(page.path) as orig_f, Image.open(mod_path) as mod_f:
            orig_im = orig_f.convert("RGBA")
            mod_im = mod_f.convert("RGBA")
            if mod_im.size != orig_im.size:
                mod_cmp = mod_im.resize(orig_im.size, Image.Resampling.BILINEAR)
                diff_thresh = 10
            else:
                mod_cmp = mod_im
                diff_thresh = 2
            max_diff_im = _rgba_max_diff_channel(orig_im, mod_cmp)

            for reg in page.regions:
                x0 = max(0, min(orig_im.width, reg.x))
                y0 = max(0, min(orig_im.height, reg.y))
                x1 = max(x0, min(orig_im.width, reg.x + reg.packed_w))
                y1 = max(y0, min(orig_im.height, reg.y + reg.packed_h))
                if x1 <= x0 or y1 <= y0:
                    continue
                box = (x0, y0, x1, y1)
                max_diff = max_diff_im.crop(box)
                if max_diff.getbbox() is None:
                    continue

                changed_mask = max_diff.point(lambda v, t=diff_thresh: 255 if v > t else 0, mode="L")
                poly_m = sat.build_region_polygon_mask(reg, poly_data)
                if poly_m is not None:
                    if box != (reg.x, reg.y, reg.x + reg.packed_w, reg.y + reg.packed_h):
                        poly_m = poly_m.crop((x0 - reg.x, y0 - reg.y, x1 - reg.x, y1 - reg.y))
                    if poly_m.size != changed_mask.size:
                        poly_m = poly_m.resize(changed_mask.size, Image.Resampling.NEAREST)
                    changed_mask = ImageChops.darker(changed_mask, poly_m)
                if changed_mask.getbbox() is None:
                    continue

                orig_a = orig_im.getchannel("A").crop(box)
                mod_a = mod_cmp.getchannel("A").crop(box)
                orig_opaque = orig_a.point(lambda v: 255 if v > 12 else 0, mode="L")
                mod_opaque = mod_a.point(lambda v: 255 if v > 12 else 0, mode="L")
                if poly_m is not None:
                    orig_opaque = ImageChops.darker(orig_opaque, poly_m)
                    mod_opaque = ImageChops.darker(mod_opaque, poly_m)
                if orig_opaque.getbbox() is not None and mod_opaque.getbbox() is None:
                    result[reg.name.lower()] = "hidden"
                else:
                    result[reg.name.lower()] = "edited"

    if len(_MOD_DIFF_CACHE) >= 64:
        _MOD_DIFF_CACHE.clear()
    _MOD_DIFF_CACHE[cache_key] = (mods_sig, result)
    return dict(result)


def list_atlas_regions(atlas_path: Path, cfg: StudioConfig, query: str = "") -> list[dict[str, Any]]:
    pages = sat.parse_atlas(atlas_path)
    active_mods = _active_mod_names(cfg.mods_dir)
    mod_states = _detect_modified_regions_for_atlas(atlas_path, cfg, pages=pages)
    q = query.strip().lower()
    rows: list[dict[str, Any]] = []
    for page in pages:
        page_active = page.name.lower() in active_mods
        for reg in page.regions:
            if q and q not in reg.name.lower():
                continue
            area = reg.w * reg.h
            qs = urllib.parse.urlencode({"atlas": str(atlas_path), "region": reg.name})
            mstate = mod_states.get(reg.name.lower(), "")
            rows.append(
                {
                    "name": reg.name,
                    "page_name": reg.page_name,
                    "x": reg.x,
                    "y": reg.y,
                    "w": reg.w,
                    "h": reg.h,
                    "rotate": reg.rotate,
                    "area": area,
                    "has_active_mod": page_active,
                    "mod_state": mstate,
                    "is_modified": bool(mstate),
                    "thumb_url": f"/api/thumb?{qs}",
                }
            )
    rows.sort(key=lambda r: (-r["area"], r["name"].lower()))
    return rows


def get_or_build_thumbnail(atlas_path: Path, region_name: str, cfg: StudioConfig, size: int = 160) -> Path:
    cfg.thumbs_dir.mkdir(parents=True, exist_ok=True)
    pages = sat.parse_atlas(atlas_path)
    reg = sat.find_region(pages, region_name)
    mtime = int(reg.page_path.stat().st_mtime) if reg.page_path.is_file() else 0
    poly_path = sat.get_polygons_path(atlas_path)
    poly_mtime = int(poly_path.stat().st_mtime_ns) if poly_path.is_file() else 0
    key_raw = f"v2_poly|{atlas_path.resolve()}|{mtime}|{poly_mtime}|{reg.name}|{size}".encode("utf-8")
    key = hashlib.sha1(key_raw).hexdigest()
    thumb_path = cfg.thumbs_dir / f"{key}.png"
    if thumb_path.is_file():
        return thumb_path

    poly_data = sat.load_atlas_polygons(atlas_path)
    with Image.open(reg.page_path) as im:
        rgba = im.convert("RGBA")
        isolated, _, _ = sat.extract_upright_region(reg, rgba, poly_data=poly_data, isolate=True)

    scale = min((size - 8) / max(1, isolated.width), (size - 8) / max(1, isolated.height), 2.0)
    nw = max(1, int(round(isolated.width * scale)))
    nh = max(1, int(round(isolated.height * scale)))
    resized = isolated.resize((nw, nh), Image.Resampling.LANCZOS)

    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    canvas.alpha_composite(resized, ((size - nw) // 2, (size - nh) // 2))
    tmp = thumb_path.with_name(f"{thumb_path.stem}.tmp.png")
    canvas.save(tmp, "PNG", compress_level=1)
    os.replace(tmp, thumb_path)
    return thumb_path


def _find_skel_for_atlas(atlas_path: Path) -> Path | None:
    stem = _atlas_stem(atlas_path)
    skel_path = atlas_path.with_name(f"{stem}.skel.bytes")
    if skel_path.is_file():
        return skel_path
    skels = sorted(atlas_path.parent.glob("*.skel.bytes"))
    return skels[0] if len(skels) == 1 else None


def _mods_signature_for_atlas(atlas_path: Path, mods_dir: Path, use_mods: bool) -> str:
    if not use_mods or not mods_dir.is_dir():
        return ""
    try:
        pages = sat.parse_atlas(atlas_path)
        return "|".join(
            f"{pg.name}:{(mods_dir / Path(pg.name).name).stat().st_mtime_ns if (mods_dir / Path(pg.name).name).is_file() else 0}"
            for pg in pages
        )
    except Exception:
        return str(time.time())


_TRANSLATE_CACHE: dict[str, str] = {}
_TRANSLATE_LOCK = threading.Lock()
_ZH_TO_EN_GLOSSARY: list[tuple[str, str]] = [
    ("去掉肩带", "bare shoulders, strapless, clean smooth skin, no straps"),
    ("去除肩带", "bare shoulders, strapless, clean smooth skin, no straps"),
    ("删掉肩带", "bare shoulders, strapless, clean smooth skin, no straps"),
    ("无肩带", "bare shoulders, strapless"),
    ("光滑自然肤色", "smooth natural fair skin, soft skin shading"),
    ("自然肤色", "natural skin tone, clean skin"),
    ("无遮挡", "uncensored, bare skin, unobstructed anatomy"),
    ("全裸", "completely nude, bare skin, anatomical details"),
    ("透视薄纱", "sheer translucent gauze, see-through fabric"),
    ("半透明薄纱", "semi-transparent sheer chiffon, translucent fabric"),
    ("半透明", "semi-transparent, translucent, sheer"),
    ("湿身透肤", "wet skin, clinging translucent wet fabric, glistening droplets"),
    ("湿漉漉", "wet, glistening water droplets, glossy highlights"),
    ("水润高光", "glossy skin, dewy shine, specular highlights"),
    ("柔和动漫光影", "soft anime cel shading, warm rim lighting, clean lineart"),
    ("柔和阴影", "soft shadows, natural ambient shading"),
    ("汗水", "sweat, glistening sweat drops"),
    ("汗珠", "glistening sweat drops, sweat"),
    ("肩带", "straps, shoulder straps"),
    ("内裤", "panties, underwear"),
    ("文胸", "bra, underwear"),
    ("胸罩", "bra, underwear"),
    ("内衣", "bra, underwear"),
    ("泳衣", "swimsuit"),
    ("衣物", "clothing, clothes"),
    ("衣服", "clothing, clothes"),
    ("布料", "fabric, cloth"),
    ("短裤", "shorts"),
    ("裤子", "pants, shorts"),
    ("裙子", "skirt"),
    ("外套", "coat, jacket"),
    ("马赛克", "mosaic, censor"),
    ("遮挡", "censor, covered"),
    ("黑边", "dark outline, harsh outline"),
    ("描边", "harsh outline, thick lineart"),
    ("接缝", "seam, hard edge"),
    ("保持原轮廓", "preserve original silhouette, consistent pose"),
    ("蕾丝花边", "delicate lace trim, intricate lace pattern"),
    ("蕾丝", "lace trim"),
    ("过膝袜", "thighhighs"),
    ("连裤袜", "pantyhose"),
    ("白丝", "white thighhighs, sheer white stockings"),
    ("黑丝", "black thighhighs, sheer black stockings"),
    ("渔网袜", "fishnet stockings"),
    ("比基尼", "bikini, swimwear"),
    ("抹胸", "bandeau, strapless top"),
    ("吊带", "camisole straps, spaghetti straps"),
    ("创可贴", "bandaid covering"),
    ("星形", "star-shaped"),
    ("星星眼", "starry eyes, glossy anime eyes"),
    ("星星", "star motif, golden stars"),
    ("玩偶", "cute plushie doll"),
    ("丝带", "ribbon"),
    ("蝴蝶结", "bow ribbon"),
    ("锁骨", "collarbone"),
    ("肚脐", "navel, midriff"),
    ("肌肤", "smooth skin"),
    ("肤色", "natural skin tone"),
    ("光滑", "smooth"),
    ("高光", "glossy highlights"),
    ("光影", "anime lighting and shading"),
    ("去掉", "remove, without"),
    ("去除", "remove, without"),
    ("删掉", "remove, without"),
    ("换成", "replace with"),
    ("改为", "change to"),
    ("变成", "turn into"),
    ("改成", "change to"),
    ("金色", "golden"),
    ("银色", "silver"),
    ("粉色", "pastel pink"),
    ("黑色", "black"),
    ("白色", "white"),
    ("红色", "crimson red"),
    ("天蓝色", "sky blue"),
    ("蓝色", "blue"),
    ("紫色", "purple"),
]
_ZH_TO_EN_GLOSSARY.sort(key=lambda kv: len(kv[0]), reverse=True)


def translate_prompt_to_english(prompt_raw: str, allow_online: bool = True) -> dict[str, Any]:
    """将中文提示词自动转换为适合二次元 SDXL/NoobAI 的英文标签；纯英文直接透传。"""
    src = (prompt_raw or "").strip()
    if not src or not re.search(r"[\u4e00-\u9fff]", src):
        return {"original": src, "translated": src, "used_translation": False, "method": "passthrough"}

    tokens: list[str] = []
    work = src
    used_glossary = False
    for zh, en in _ZH_TO_EN_GLOSSARY:
        if zh in work:
            marker = f" __TAG{len(tokens)}__ "
            tokens.append(en)
            work = work.replace(zh, marker)
            used_glossary = True

    def _restore(text: str) -> str:
        out = text
        for i, val in enumerate(tokens):
            out = re.sub(rf"__TAG{i}__", val, out, flags=re.IGNORECASE)
        out = re.sub(r"[，、；。]+", ", ", out)
        out = re.sub(r"\s*,\s*", ", ", out)
        out = re.sub(r"(?:,\s*){2,}", ", ", out)
        return re.sub(r"\s{2,}", " ", out).strip(" ,")

    # 剥离标点和占位符后若已无剩余中文，直接本地输出
    leftover = re.sub(r"__TAG\d+__", "", work)
    if not re.search(r"[\u4e00-\u9fff]", leftover):
        return {
            "original": src,
            "translated": _restore(work),
            "used_translation": True,
            "method": "glossary",
        }

    if allow_online:
        with _TRANSLATE_LOCK:
            cached = _TRANSLATE_CACHE.get(src)
        if cached:
            return {"original": src, "translated": cached, "used_translation": True, "method": "online_cache"}

        try:
            url = (
                "https://translate.googleapis.com/translate_a/single?client=gtx&sl=zh-CN&tl=en&dt=t&q="
                + urllib.parse.quote(work)
            )
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=4) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            joined = "".join(seg[0] for seg in (data[0] or []) if seg and seg[0])
            restored = _restore(joined)
            if restored and not re.search(r"[\u4e00-\u9fff]", restored):
                with _TRANSLATE_LOCK:
                    if len(_TRANSLATE_CACHE) > 256:
                        _TRANSLATE_CACHE.clear()
                    _TRANSLATE_CACHE[src] = restored
                return {
                    "original": src,
                    "translated": restored,
                    "used_translation": True,
                    "method": "glossary+online" if used_glossary else "online",
                }
        except Exception:
            pass

    return {
        "original": src,
        "translated": _restore(work),
        "used_translation": used_glossary,
        "method": "glossary" if used_glossary else "passthrough",
    }


def build_region_context_bg(
    atlas_path: Path,
    region_name: str,
    cfg: StudioConfig,
    anim: str = "",
    use_mods: bool = True,
    canvas_size: int = 1024,
    target_ratio: float = 0.62,
    staged_items: list[dict[str, Any]] | None = None,
) -> Path | None:
    """用 Spine 骨骼按当前编辑部件的姿态/缩放离线渲染周围全部身体与服饰上下文。"""
    skel_path = _find_skel_for_atlas(atlas_path)
    if skel_path is None or not cfg.dump_exe_path.is_file():
        return None

    staged_info = _resolve_staged_preview_items(
        staged_items or [],
        cfg,
        expected_atlas=atlas_path,
        exclude_regions={str(region_name or "").strip().lower()},
        ignore_missing=True,
    )
    resolved_staged = staged_info["items"]
    staged_sig = staged_info["staged_sig"]
    staged_part = f"|staged:{staged_sig}" if staged_sig else ""

    cfg.previews_dir.mkdir(parents=True, exist_ok=True)
    mods_sig = _mods_signature_for_atlas(atlas_path, cfg.mods_dir, use_mods)
    key = hashlib.sha1(
        f"ctx|{atlas_path.resolve()}|{region_name.lower()}|{anim}|{use_mods}|{mods_sig}|{canvas_size}|{target_ratio}{staged_part}".encode("utf-8")
    ).hexdigest()
    out_png = cfg.previews_dir / f"ctx_{key}.png"
    if out_png.is_file():
        return out_png

    with _staged_mods_context(atlas_path, skel_path, resolved_staged, cfg, use_mods=use_mods) as eff_mods_dir:
        cmd = [
            str(cfg.dump_exe_path),
            "--render-context",
            str(atlas_path),
            str(skel_path),
            "--region",
            region_name,
            "--out",
            str(out_png),
            "--canvas",
            str(canvas_size),
            "--target-ratio",
            f"{target_ratio:.2f}",
        ]
        if anim:
            cmd.extend(["--anim", anim])
        if eff_mods_dir is not None:
            cmd.extend(["--mods-dir", str(eff_mods_dir)])
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run(cmd, capture_output=True, text=True, creationflags=flags, timeout=30)
    if proc.returncode == 0 and out_png.is_file():
        return out_png
    return None


def _atlas_stem(atlas_path: Path) -> str:
    nm = atlas_path.name
    if nm.lower().endswith(".atlas.txt"):
        return nm[: -len(".atlas.txt")]
    return atlas_path.stem


PREVIEW_MAX_SIZE = 2560
PREVIEW_CACHE_VERSION = "v4_native_2560_xf"
MAX_BATCH_COUNT = 16


def get_atlas_preview_and_layout(
    atlas_path: Path,
    cfg: StudioConfig,
    anim: str = "",
    use_mods: bool = False,
) -> dict[str, Any]:
    stem = _atlas_stem(atlas_path)
    default_png = atlas_path.with_name(f"{stem}.preview.png")
    default_layout = atlas_path.with_name(f"{stem}.layout.json")

    skel_path = atlas_path.with_name(f"{stem}.skel.bytes")
    if not skel_path.is_file():
        skels = sorted(atlas_path.parent.glob("*.skel.bytes"))
        if len(skels) == 1:
            skel_path = skels[0]

    if not skel_path.is_file() or not cfg.dump_exe_path.is_file():
        if default_png.is_file() and default_layout.is_file():
            layout = json.loads(default_layout.read_text(encoding="utf-8"))
            qs = urllib.parse.urlencode({"atlas": str(atlas_path)})
            return {
                "has_preview": True,
                "preview_path": str(default_png.resolve()),
                "preview_url": f"/api/atlas/preview?{qs}",
                "anim": layout.get("default_anim", ""),
                **layout,
            }
        return {"has_preview": False, "animations": [], "visible_regions": {}}

    cfg.previews_dir.mkdir(parents=True, exist_ok=True)
    mods_sig = ""
    if use_mods and cfg.mods_dir.is_dir():
        try:
            pages = sat.parse_atlas(atlas_path)
            parts = []
            for pg in pages:
                mp = cfg.mods_dir / Path(pg.name).name
                parts.append(f"{pg.name}:{int(mp.stat().st_mtime_ns) if mp.is_file() else 0}")
            mods_sig = "|".join(parts)
        except Exception:
            mods_sig = str(time.time())

    key = hashlib.sha1(f"{PREVIEW_CACHE_VERSION}|{atlas_path.resolve()}|{anim}|{use_mods}|{mods_sig}".encode("utf-8")).hexdigest()
    out_png = cfg.previews_dir / f"{key}.png"
    out_layout = cfg.previews_dir / f"{key}.layout.json"

    if not out_png.is_file() or not out_layout.is_file():
        cmd = [
            str(cfg.dump_exe_path),
            "--render",
            str(atlas_path),
            str(skel_path),
            "--out",
            str(out_png),
            "--layout-out",
            str(out_layout),
            "--size",
            str(PREVIEW_MAX_SIZE),
        ]
        if anim:
            cmd.extend(["--anim", anim])
        if use_mods:
            cmd.extend(["--mods-dir", str(cfg.mods_dir)])
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run(cmd, capture_output=True, text=True, creationflags=flags, timeout=30)
        if proc.returncode != 0 or not out_png.is_file() or not out_layout.is_file():
            raise RuntimeError(f"Render preview failed: {proc.stderr or proc.stdout}")

    layout = json.loads(out_layout.read_text(encoding="utf-8"))
    qs_dict: dict[str, str] = {"atlas": str(atlas_path), "v": key[:8]}
    if anim:
        qs_dict["anim"] = anim
    if use_mods:
        qs_dict["use_mods"] = "1"
    qs = urllib.parse.urlencode(qs_dict)
    return {
        "has_preview": True,
        "preview_path": str(out_png.resolve()),
        "preview_url": f"/api/atlas/preview?{qs}",
        "anim": anim or layout.get("default_anim", ""),
        **layout,
    }


def _extract_single_region_active_mod_base(
    atlas_path: Path,
    meta_path: Path,
    meta: dict[str, Any],
    reg_dir: Path,
    cfg: StudioConfig,
    region_mod_state: str,
) -> tuple[Path | None, Path | None]:
    """当目标部件在 mods/ 中已有修改且未被隐藏时，拆出该已生效部件作为单部件编辑/重绘底图（仅写 work_dir，绝不触碰 mods/）。"""
    if region_mod_state != "edited":
        return None, None
    page_name = Path(str(meta.get("page_name") or "")).name
    if not page_name:
        return None, None
    mod_png = (cfg.mods_dir / page_name).resolve()
    if not is_inside(mod_png, cfg.mods_dir) or not mod_png.is_file():
        return None, None

    region_name = str(meta.get("region_name") or "").strip()
    if not region_name:
        return None, None
    mods_sig = _mods_signature_for_atlas(atlas_path, cfg.mods_dir, True)
    stem = sat.sanitize_filename(region_name)
    mod_img_file = reg_dir / f"{stem}_mod.png"
    mod_mask_file = reg_dir / f"{stem}_mod_mask.png"
    mod_sidecar_file = reg_dir / f"{stem}_mod.json"
    meta_res_str = str(meta_path.resolve())

    if mod_img_file.is_file() and mod_sidecar_file.is_file():
        try:
            sc = json.loads(mod_sidecar_file.read_text(encoding="utf-8"))
            if (
                isinstance(sc, dict)
                and sc.get("mods_sig") == mods_sig
                and sc.get("meta_path") == meta_res_str
            ):
                mk_str = str(sc.get("mask_path") or "").strip()
                if not mk_str or (is_inside(mk_str, cfg.work_dir) and Path(mk_str).is_file()):
                    return mod_img_file.resolve(), (Path(mk_str).resolve() if mk_str else None)
        except Exception:
            pass

    pages = sat.parse_atlas(atlas_path)
    reg = sat.find_region(pages, region_name)
    poly_data = sat.load_atlas_polygons(atlas_path)
    with Image.open(mod_png) as mod_f:
        mod_rgba = mod_f.convert("RGBA")
    exp_w = int(getattr(reg, "page_width", 0) or 0)
    exp_h = int(getattr(reg, "page_height", 0) or 0)
    if (exp_w <= 0 or exp_h <= 0) and getattr(reg, "page_path", None) and Path(reg.page_path).is_file():
        with Image.open(reg.page_path) as orig_f:
            exp_w, exp_h = orig_f.size
    if exp_w > 0 and exp_h > 0 and mod_rgba.size != (exp_w, exp_h):
        mod_rgba = mod_rgba.resize((exp_w, exp_h), Image.Resampling.LANCZOS)

    mod_up, mod_vis_mask, _used_poly = sat.extract_upright_region(
        reg, mod_rgba, poly_data=poly_data, isolate=True
    )
    tmp_img = mod_img_file.with_name(f".{mod_img_file.name}.{os.getpid()}.tmp.png")
    mod_up.save(tmp_img, "PNG")
    os.replace(tmp_img, mod_img_file)

    eff_mod_mask: Path | None = None
    orig_mask_p = Path(str(meta.get("mask_file") or "")).resolve()
    if orig_mask_p.is_file():
        with Image.open(orig_mask_p) as om_f:
            orig_mask_l = om_f.convert("L")
        if orig_mask_l.size != mod_vis_mask.size:
            orig_mask_l = orig_mask_l.resize(mod_vis_mask.size, Image.Resampling.NEAREST)
        if ImageChops.subtract(mod_vis_mask, orig_mask_l).getbbox() is not None:
            merged_mask = ImageChops.lighter(orig_mask_l, mod_vis_mask)
            tmp_mk = mod_mask_file.with_name(f".{mod_mask_file.name}.{os.getpid()}.tmp.png")
            merged_mask.save(tmp_mk, "PNG")
            os.replace(tmp_mk, mod_mask_file)
            eff_mod_mask = mod_mask_file.resolve()

    eff_mod_mask_str = str(eff_mod_mask) if eff_mod_mask is not None else ""
    tmp_sc = mod_sidecar_file.with_name(f".{mod_sidecar_file.name}.{os.getpid()}.tmp.json")
    tmp_sc.write_text(
        json.dumps(
            {
                "meta_path": meta_res_str,
                "mask_path": eff_mod_mask_str or None,
                "source": "active_mod",
                "region_name": region_name,
                "mods_sig": mods_sig,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    os.replace(tmp_sc, mod_sidecar_file)
    return mod_img_file.resolve(), eff_mod_mask


def prepare_region_workspace(
    atlas_path: Path,
    region_name: str,
    cfg: StudioConfig,
    use_mods: bool = True,
) -> dict[str, Any]:
    atlas_stem = sat.sanitize_filename(atlas_path.stem.replace(".atlas", ""))
    reg_dir = cfg.work_dir / atlas_stem / sat.sanitize_filename(region_name)
    meta_path = sat.unpack_region(atlas_path, region_name, reg_dir, isolate=True)
    meta = json.loads(meta_path.read_text(encoding="utf-8"))

    page_name = meta["page_name"]
    mod_file = cfg.mods_dir / Path(page_name).name
    backup_dir = _backup_dir_for(cfg, page_name)
    backups = sorted(backup_dir.glob("*.json")) if backup_dir.is_dir() else []

    mod_states = _detect_modified_regions_for_atlas(atlas_path, cfg)
    region_mod_state = mod_states.get(str(meta.get("region_name") or "").lower(), "")
    mod_img_p: Path | None = None
    mod_mask_p: Path | None = None
    if use_mods and region_mod_state == "edited":
        mod_img_p, mod_mask_p = _extract_single_region_active_mod_base(
            atlas_path, meta_path, meta, reg_dir, cfg, region_mod_state
        )

    using_mod_base = mod_img_p is not None and mod_img_p.is_file()
    eff_image_path = str(mod_img_p) if using_mod_base else meta["image_file"]
    eff_image_url = _file_url(mod_img_p) if using_mod_base else _file_url(meta["image_file"])

    runs_dir = reg_dir / "runs"
    recent_runs = _list_runs_dir_candidates(runs_dir, "meta_path", meta_path)

    return {
        "meta_path": str(meta_path),
        "atlas_path": meta["atlas_path"],
        "region_name": meta["region_name"],
        "page_name": page_name,
        "w": meta["w"],
        "h": meta["h"],
        "rotate": meta["rotate"],
        "orig_image_path": meta["image_file"],
        "orig_image_url": _file_url(meta["image_file"]),
        "mod_image_path": str(mod_img_p) if using_mod_base else "",
        "mod_image_url": _file_url(mod_img_p) if using_mod_base else "",
        "mod_mask_path": str(mod_mask_p) if (using_mod_base and mod_mask_p is not None) else "",
        "region_mod_state": region_mod_state,
        "using_mod_base": using_mod_base,
        "image_path": eff_image_path,
        "image_url": eff_image_url,
        "mask_path": meta["mask_file"],
        "mask_url": _file_url(meta["mask_file"]),
        "has_active_mod": mod_file.is_file(),
        "mod_path": str(mod_file.resolve()),
        "can_undo": len(backups) > 0,
        "recent_runs": recent_runs,
    }


_PROJECT_STATE_LOCK = threading.Lock()
PROJECT_STATE_VERSION = 1
MAX_PROJECT_ATLASES = 64


def _project_state_file(cfg: StudioConfig) -> Path:
    return cfg.work_dir / "project.json"


def _norm_atlas_key(path_str: str | Path) -> str:
    src = str(path_str or "").strip()
    if not src:
        return ""
    try:
        return str(Path(src).resolve()).lower()
    except Exception:
        return src.lower()


def _read_raw_project_state(cfg: StudioConfig) -> tuple[dict[str, Any], bool]:
    pf = _project_state_file(cfg)
    if not pf.is_file():
        return {
            "version": PROJECT_STATE_VERSION,
            "updated_at": 0,
            "last_char_id": None,
            "last_char_name": "",
            "last_atlas_path": "",
            "global_settings": {},
            "uploaded_refs": [],
            "atlases": {},
        }, False
    try:
        raw = json.loads(pf.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raw = {}
    except Exception:
        raw = {}
    return {
        "version": int(raw.get("version") or PROJECT_STATE_VERSION),
        "updated_at": int(raw.get("updated_at") or 0),
        "last_char_id": raw.get("last_char_id"),
        "last_char_name": str(raw.get("last_char_name") or ""),
        "last_atlas_path": str(raw.get("last_atlas_path") or ""),
        "global_settings": dict(raw.get("global_settings") or {}) if isinstance(raw.get("global_settings"), dict) else {},
        "uploaded_refs": list(raw.get("uploaded_refs") or []) if isinstance(raw.get("uploaded_refs"), list) else [],
        "atlases": dict(raw.get("atlases") or {}) if isinstance(raw.get("atlases"), dict) else {},
    }, True


def _write_raw_project_state(cfg: StudioConfig, data: dict[str, Any]) -> None:
    cfg.work_dir.mkdir(parents=True, exist_ok=True)
    pf = _project_state_file(cfg)
    tmp_f = pf.with_name(f".{pf.name}.{os.getpid()}.{threading.get_ident()}.tmp.json")
    tmp_f.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp_f, pf)


def _sanitize_global_settings(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {}
    out: dict[str, Any] = {}
    for k, v in raw.items():
        ks = str(k or "").strip()[:80]
        if not ks:
            continue
        if isinstance(v, (bool, int, float)):
            out[ks] = v
        elif isinstance(v, str):
            out[ks] = v[:4000]
    return out


def _sanitize_ref_entry(raw: Any, cfg: StudioConfig) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    p_s = str(raw.get("path") or "").strip()
    if not p_s or not is_allowed_path(p_s, cfg):
        return None
    rp = Path(p_s).resolve()
    if not rp.is_file():
        return None
    regs = [str(r).strip() for r in (raw.get("regions") or []) if str(r).strip()] if isinstance(raw.get("regions"), list) else []
    return {
        "path": str(rp),
        "url": _file_url(rp),
        "label": str(raw.get("label") or rp.name)[:200],
        "mode": "composite" if str(raw.get("mode") or "").strip().lower() == "composite" else "single",
        "regions": regs[:32],
        "source": str(raw.get("source") or "history")[:32],
        "seed": raw.get("seed", "-"),
    }


def _sanitize_staged_preview_entry(raw: Any, cfg: StudioConfig) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    ed_s = str(raw.get("edited_path") or "").strip()
    if not ed_s or not is_allowed_path(ed_s, cfg):
        return None
    ed_p = Path(ed_s).resolve()
    if not ed_p.is_file():
        return None

    bm_s = str(raw.get("box_meta_path") or "").strip()
    m_s = str(raw.get("meta_path") or "").strip()
    bm_res = ""
    m_res = ""
    if bm_s:
        if not is_inside(bm_s, cfg.work_dir):
            return None
        bm_p = Path(bm_s).resolve()
        if not bm_p.is_file():
            return None
        bm_res = str(bm_p)
    elif m_s:
        if not is_inside(m_s, cfg.work_dir):
            return None
        m_p = Path(m_s).resolve()
        if not m_p.is_file():
            return None
        m_res = str(m_p)
    else:
        return None

    mk_s = str(raw.get("mask_path") or "").strip()
    mk_res = ""
    if mk_s and is_inside(mk_s, cfg.work_dir):
        mk_p = Path(mk_s).resolve()
        if mk_p.is_file():
            mk_res = str(mk_p)

    pinned_val = bool(raw.get("pinned"))
    if ed_p.parent.name == "runs" and ed_p.name.lower().startswith("run_"):
        sc_p = ed_p.with_suffix(".json")
        if sc_p.is_file():
            try:
                sc = json.loads(sc_p.read_text(encoding="utf-8"))
                if isinstance(sc, dict):
                    pinned_val = bool(sc.get("pinned"))
            except Exception:
                pass

    regs = [str(r).strip() for r in (raw.get("regions") or []) if str(r).strip()] if isinstance(raw.get("regions"), list) else []
    refs = [str(r).strip() for r in (raw.get("reference_regions") or []) if str(r).strip()] if isinstance(raw.get("reference_regions"), list) else []
    return {
        "slotKey": str(raw.get("slotKey") or "")[:240],
        "label": str(raw.get("label") or "+".join(regs) or ed_p.stem)[:200],
        "regions": regs[:32],
        "reference_regions": refs[:32],
        "edited_path": str(ed_p),
        "meta_path": m_res,
        "box_meta_path": bm_res,
        "mask_path": mk_res,
        "seed": raw.get("seed", "-"),
        "engine": str(raw.get("engine") or "sdxl")[:32],
        "anim": str(raw.get("anim") or "")[:120],
        "pinned": pinned_val,
        "source_history_id": str(raw.get("source_history_id") or "")[:120],
        "from_history": bool(raw.get("from_history")),
    }


def _sanitize_refine_base_entry(raw: Any, cfg: StudioConfig) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    p_s = str(raw.get("path") or "").strip()
    if not p_s or not is_inside(p_s, cfg.work_dir):
        return None
    rp = Path(p_s).resolve()
    if not rp.is_file() or not rp.with_suffix(".json").is_file():
        return None

    def _valid_work_file(val: Any, required_if_present: bool = False) -> str | None:
        vs = str(val or "").strip()
        if not vs:
            return ""
        if not is_inside(vs, cfg.work_dir):
            return None if required_if_present else ""
        vp = Path(vs).resolve()
        if not vp.is_file():
            return None if required_if_present else ""
        return str(vp)

    m_res = _valid_work_file(raw.get("meta_path"), required_if_present=True)
    bm_res = _valid_work_file(raw.get("box_meta_path"), required_if_present=True)
    act_res = _valid_work_file(raw.get("active_target_meta_path"), required_if_present=False)
    mk_res = _valid_work_file(raw.get("mask_path"), required_if_present=False)
    if m_res is None or bm_res is None:
        return None
    if not m_res and not bm_res:
        return None
    return {
        "path": str(rp),
        "url": _file_url(rp),
        "seed": raw.get("seed", "-"),
        "engine": str(raw.get("engine") or "sdxl")[:32],
        "meta_path": m_res,
        "box_meta_path": bm_res,
        "mask_path": mk_res or "",
        "active_target_meta_path": act_res or "",
    }


def _sanitize_atlas_project_entry(raw: Any, cfg: StudioConfig) -> tuple[str, dict[str, Any]] | None:
    if not isinstance(raw, dict):
        return None
    ap_s = str(raw.get("atlas_path") or "").strip()
    if not ap_s or not is_allowed_path(ap_s, cfg):
        return None
    ap = Path(ap_s).resolve()
    if not ap.is_file():
        return None
    key = _norm_atlas_key(ap)
    sel_regs = [str(r).strip() for r in (raw.get("selected_regions") or []) if str(r).strip()] if isinstance(raw.get("selected_regions"), list) else []
    ref_regs = [str(r).strip() for r in (raw.get("reference_regions") or []) if str(r).strip()] if isinstance(raw.get("reference_regions"), list) else []
    staged: list[dict[str, Any]] = []
    seen_slots: set[str] = set()
    for it in (raw.get("staged_previews") or []):
        if len(staged) >= 24:
            break
        clean_it = _sanitize_staged_preview_entry(it, cfg)
        if clean_it is None:
            continue
        sk = clean_it.get("slotKey") or clean_it["edited_path"].lower()
        if sk in seen_slots:
            continue
        seen_slots.add(sk)
        staged.append(clean_it)
    rb = _sanitize_refine_base_entry(raw.get("refine_base"), cfg)
    cr = _sanitize_ref_entry(raw.get("cross_ref"), cfg)
    upd = int(raw.get("updated_at") or 0) or _next_backup_ts_ms()
    return key, {
        "atlas_path": str(ap),
        "anim": str(raw.get("anim") or "")[:120],
        "selected_regions": sel_regs[:32],
        "reference_regions": ref_regs[:32],
        "prefer_orig_base": bool(raw.get("prefer_orig_base")),
        "staged_previews": staged,
        "refine_base": rb,
        "cross_ref": cr,
        "updated_at": upd,
    }


def _trim_project_atlases(atlases: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    if len(atlases) <= MAX_PROJECT_ATLASES:
        return atlases
    ordered = sorted(atlases.items(), key=lambda kv: int(kv[1].get("updated_at") or 0), reverse=True)
    return dict(ordered[:MAX_PROJECT_ATLASES])


def load_studio_project(cfg: StudioConfig) -> dict[str, Any]:
    """读取并自愈清理工作区持久配置 work_dir/project.json，绝不触碰 mods/。"""
    with _PROJECT_STATE_LOCK:
        raw, existed = _read_raw_project_state(cfg)
        last_ap = str(raw.get("last_atlas_path") or "").strip()
        if last_ap and is_allowed_path(last_ap, cfg) and Path(last_ap).resolve().is_file():
            last_ap_clean = str(Path(last_ap).resolve())
        else:
            last_ap_clean = ""

        up_refs: list[dict[str, Any]] = []
        seen_up: set[str] = set()
        for it in raw.get("uploaded_refs") or []:
            c_ref = _sanitize_ref_entry(it, cfg)
            if c_ref is None:
                continue
            pk = c_ref["path"].lower()
            if pk in seen_up:
                continue
            seen_up.add(pk)
            up_refs.append(c_ref)
            if len(up_refs) >= 12:
                break

        clean_atlases: dict[str, dict[str, Any]] = {}
        for _k, val in (raw.get("atlases") or {}).items():
            parsed = _sanitize_atlas_project_entry(val, cfg)
            if parsed is None:
                continue
            ak, aval = parsed
            prev = clean_atlases.get(ak)
            if prev is None or int(aval.get("updated_at") or 0) >= int(prev.get("updated_at") or 0):
                clean_atlases[ak] = aval
        clean_atlases = _trim_project_atlases(clean_atlases)

        cleaned = {
            "version": PROJECT_STATE_VERSION,
            "updated_at": int(raw.get("updated_at") or 0),
            "last_char_id": raw.get("last_char_id"),
            "last_char_name": str(raw.get("last_char_name") or "")[:120],
            "last_atlas_path": last_ap_clean,
            "global_settings": _sanitize_global_settings(raw.get("global_settings")),
            "uploaded_refs": up_refs,
            "atlases": clean_atlases,
        }
        if existed and cleaned != raw:
            try:
                _write_raw_project_state(cfg, cleaned)
            except Exception:
                pass
        return {"ok": True, **cleaned}


def save_studio_project(body: dict[str, Any], cfg: StudioConfig) -> dict[str, Any]:
    """增量保存当前工作区配置到 work_dir/project.json（不写 mods/）。"""
    if not isinstance(body, dict):
        raise ValueError("Project payload must be a JSON object")
    with _PROJECT_STATE_LOCK:
        cur, _ = _read_raw_project_state(cfg)
        if "last_char_id" in body:
            cur["last_char_id"] = body.get("last_char_id")
        if "last_char_name" in body:
            cur["last_char_name"] = str(body.get("last_char_name") or "")[:120]
        if "last_atlas_path" in body:
            lap = str(body.get("last_atlas_path") or "").strip()
            if lap and is_allowed_path(lap, cfg) and Path(lap).resolve().is_file():
                cur["last_atlas_path"] = str(Path(lap).resolve())
            elif not lap:
                cur["last_atlas_path"] = ""
        if "global_settings" in body:
            merged_gs = _sanitize_global_settings(cur.get("global_settings"))
            merged_gs.update(_sanitize_global_settings(body.get("global_settings")))
            cur["global_settings"] = merged_gs
        if "uploaded_refs" in body and isinstance(body.get("uploaded_refs"), list):
            up_clean: list[dict[str, Any]] = []
            seen_up: set[str] = set()
            for it in body["uploaded_refs"]:
                c_ref = _sanitize_ref_entry(it, cfg)
                if c_ref is None:
                    continue
                pk = c_ref["path"].lower()
                if pk in seen_up:
                    continue
                seen_up.add(pk)
                up_clean.append(c_ref)
                if len(up_clean) >= 12:
                    break
            cur["uploaded_refs"] = up_clean

        atlases = dict(cur.get("atlases") or {}) if isinstance(cur.get("atlases"), dict) else {}
        clear_ap = str(body.get("clear_atlas_path") or "").strip()
        if clear_ap:
            atlases.pop(_norm_atlas_key(clear_ap), None)
        if isinstance(body.get("atlas_state"), dict):
            parsed = _sanitize_atlas_project_entry(body["atlas_state"], cfg)
            if parsed is not None:
                ak, aval = parsed
                aval["updated_at"] = _next_backup_ts_ms()
                atlases[ak] = aval
        cur["atlases"] = _trim_project_atlases(atlases)
        cur["version"] = PROJECT_STATE_VERSION
        cur["updated_at"] = _next_backup_ts_ms()
        _write_raw_project_state(cfg, cur)
        return {"ok": True, "updated_at": cur["updated_at"]}


def _file_url(path: str | Path) -> str:
    return "/api/file?" + urllib.parse.urlencode({"path": str(Path(path).resolve())})


def _backup_dir_for(cfg: StudioConfig, page_name: str) -> Path:
    stem = sat.sanitize_filename(Path(page_name).stem)
    return cfg.work_dir / "_backups" / stem


_BACKUP_TS_LOCK = threading.Lock()
_LAST_BACKUP_TS_MS = 0
_PART_HISTORY_LOCK = threading.Lock()
MAX_PART_HISTORY_PER_PART = 30


def _part_history_dir(cfg: StudioConfig, atlas_path: Path) -> Path:
    stem = sat.sanitize_filename(_atlas_stem(atlas_path))
    return cfg.work_dir / "_part_history" / stem


def _load_part_history_index(hdir: Path) -> dict[str, Any]:
    idx_file = hdir / "index.json"
    if idx_file.is_file():
        try:
            raw = json.loads(idx_file.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return {
                    "records": list(raw.get("records") or []),
                    "active_by_part": dict(raw.get("active_by_part") or {}),
                }
        except Exception:
            pass
    return {"records": [], "active_by_part": {}}


def _save_part_history_index(hdir: Path, data: dict[str, Any]) -> None:
    hdir.mkdir(parents=True, exist_ok=True)
    idx_file = hdir / "index.json"
    tmp_file = hdir / f".index.{os.getpid()}.{threading.get_ident()}.tmp.json"
    tmp_file.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp_file, idx_file)


def _canonical_part_key(regions: list[str], mode: str) -> str:
    clean = list(dict.fromkeys(str(r).strip() for r in (regions or []) if str(r).strip()))
    if not clean:
        return "unknown"
    if mode == "single" or len(clean) == 1:
        return clean[0]
    return " + ".join(clean)


def _unlink_part_history_files(rec: dict[str, Any]) -> None:
    for key in ("image_path", "mask_path", "sidecar_path"):
        p_str = str(rec.get(key) or "").strip()
        if not p_str:
            continue
        try:
            Path(p_str).unlink(missing_ok=True)
        except OSError:
            pass
    img_str = str(rec.get("image_path") or "").strip()
    if img_str:
        try:
            Path(img_str).with_suffix(".json").unlink(missing_ok=True)
        except OSError:
            pass


def _record_applied_part_history(
    cfg: StudioConfig,
    atlas_path: Path,
    regions: list[str],
    mode: str,
    edited_path: Path,
    mask_path: Path | None = None,
    meta_path: Path | None = None,
    box_meta_path: Path | None = None,
    sidecar: dict[str, Any] | None = None,
    source_history_id: str | None = None,
    anim: str = "",
    crop: Any = None,
    canvas_size: int | None = None,
    reference_regions: list[str] | None = None,
) -> dict[str, Any]:
    clean_regs = list(dict.fromkeys(str(r).strip() for r in (regions or []) if str(r).strip()))
    clean_refs = list(dict.fromkeys(str(r).strip() for r in (reference_regions or []) if str(r).strip()))
    part_key = _canonical_part_key(clean_regs, mode)
    hdir = _part_history_dir(cfg, atlas_path)
    sc = sidecar if isinstance(sidecar, dict) else {}

    with _PART_HISTORY_LOCK:
        idx = _load_part_history_index(hdir)
        records: list[dict[str, Any]] = idx["records"]
        active_map: dict[str, str] = idx["active_by_part"]

        src_id = str(source_history_id or "").strip()
        if src_id:
            existing = next((r for r in records if r.get("id") == src_id), None)
            if existing is not None and existing.get("image_path") and Path(existing["image_path"]).is_file():
                eff_pk = str(existing.get("part_key") or part_key)
                active_map[eff_pk] = src_id
                _save_part_history_index(hdir, idx)
                out = dict(existing)
                out["is_active"] = True
                out["image_url"] = _file_url(existing["image_path"])
                return out

        ts_ms = _next_backup_ts_ms()
        rec_id = f"ph_{ts_ms}_{uuid.uuid4().hex[:6]}"
        img_dir = hdir / "images"
        img_dir.mkdir(parents=True, exist_ok=True)

        dst_img = img_dir / f"{rec_id}.png"
        shutil.copy2(edited_path, dst_img)

        dst_mask_str = ""
        if mask_path is not None and Path(mask_path).is_file():
            dst_mask = img_dir / f"{rec_id}_mask.png"
            shutil.copy2(mask_path, dst_mask)
            dst_mask_str = str(dst_mask.resolve())

        sc_out: dict[str, Any] = {
            "history_id": rec_id,
            "atlas_path": str(atlas_path.resolve()),
            "regions": clean_regs,
            "mode": mode,
            "seed": sc.get("seed", "-"),
            "engine": sc.get("engine") or "sdxl",
            "model_name": sc.get("model_name") or "",
            "prompt": sc.get("prompt") or "",
            "mask_path": dst_mask_str or None,
        }
        if meta_path is not None:
            sc_out["meta_path"] = str(Path(meta_path).resolve())
        if box_meta_path is not None:
            sc_out["box_meta_path"] = str(Path(box_meta_path).resolve())
            sc_out["anim"] = anim
            sc_out["ref_regions"] = clean_refs
            if crop is not None:
                sc_out["crop"] = crop
            if canvas_size is not None:
                sc_out["canvas_size"] = canvas_size

        dst_sidecar = dst_img.with_suffix(".json")
        dst_sidecar.write_text(json.dumps(sc_out, ensure_ascii=False, indent=2), encoding="utf-8")

        created_at = round(ts_ms / 1000.0, 3)
        rec = {
            "id": rec_id,
            "part_key": part_key,
            "mode": mode,
            "regions": clean_regs,
            "reference_regions": clean_refs,
            "anim": anim or str(sc_out.get("anim") or ""),
            "ts_ms": ts_ms,
            "created_at": created_at,
            "time_str": time.strftime("%m-%d %H:%M:%S", time.localtime(created_at)),
            "seed": sc_out["seed"],
            "engine": sc_out["engine"],
            "model_name": sc_out["model_name"],
            "prompt": sc_out["prompt"],
            "image_path": str(dst_img.resolve()),
            "mask_path": dst_mask_str,
            "sidecar_path": str(dst_sidecar.resolve()),
            "meta_path": sc_out.get("meta_path", ""),
            "box_meta_path": sc_out.get("box_meta_path", ""),
        }
        records.append(rec)
        active_map[part_key] = rec_id

        # 仅按当前 part_key 上限裁剪最旧记录
        same_pk = [r for r in records if r.get("part_key") == part_key]
        if len(same_pk) > MAX_PART_HISTORY_PER_PART:
            same_pk_sorted = sorted(same_pk, key=lambda r: int(r.get("ts_ms") or 0))
            to_drop = {r["id"] for r in same_pk_sorted[:-MAX_PART_HISTORY_PER_PART]}
            kept: list[dict[str, Any]] = []
            for r in records:
                if r.get("id") in to_drop:
                    _unlink_part_history_files(r)
                else:
                    kept.append(r)
            idx["records"] = kept
            if active_map.get(part_key) in to_drop:
                active_map.pop(part_key, None)

        _save_part_history_index(hdir, idx)
        out = dict(rec)
        out["is_active"] = True
        out["image_url"] = _file_url(dst_img)
        return out


def _clear_part_history_active(
    atlas_path: Path,
    cfg: StudioConfig,
    region_name: str | None = None,
) -> None:
    hdir = _part_history_dir(cfg, atlas_path)
    if not (hdir / "index.json").is_file():
        return
    with _PART_HISTORY_LOCK:
        idx = _load_part_history_index(hdir)
        active_map: dict[str, str] = idx["active_by_part"]
        if not active_map:
            return
        changed = False
        if not region_name:
            active_map.clear()
            changed = True
        else:
            target_low = region_name.strip().lower()
            for pk in list(active_map.keys()):
                rec = next((r for r in idx["records"] if r.get("id") == active_map[pk]), None)
                regs_low = (
                    {str(x).strip().lower() for x in (rec.get("regions") or [])}
                    if rec
                    else {s.strip().lower() for s in pk.split("+")}
                )
                if target_low in regs_low or pk.strip().lower() == target_low:
                    active_map.pop(pk, None)
                    changed = True
        if changed:
            _save_part_history_index(hdir, idx)


def _sync_part_history_active_from_disk(atlas_path: Path, cfg: StudioConfig) -> None:
    """若当前图集在 mods/ 已无任何活跃贴图，自动清除生效标（保留历史图本身）。"""
    page_names = _atlas_page_names(atlas_path)
    if not any((cfg.mods_dir / pn).is_file() for pn in page_names):
        _clear_part_history_active(atlas_path, cfg, region_name=None)


def list_applied_part_history(
    atlas_path: Path,
    cfg: StudioConfig,
    region: str = "",
) -> dict[str, Any]:
    _sync_part_history_active_from_disk(atlas_path, cfg)
    hdir = _part_history_dir(cfg, atlas_path)
    reg_filter = str(region or "").strip().lower()

    with _PART_HISTORY_LOCK:
        idx = _load_part_history_index(hdir)
        valid_records: list[dict[str, Any]] = []
        changed = False
        for rec in idx["records"]:
            img_p = Path(str(rec.get("image_path") or ""))
            if img_p.is_file() and is_inside(img_p, cfg.work_dir):
                valid_records.append(rec)
            else:
                changed = True
        valid_ids = {r.get("id") for r in valid_records}
        active_map: dict[str, str] = idx["active_by_part"]
        for pk in list(active_map.keys()):
            if active_map[pk] not in valid_ids:
                active_map.pop(pk, None)
                changed = True
        if changed and (hdir / "index.json").is_file():
            idx["records"] = valid_records
            _save_part_history_index(hdir, idx)

    grouped: dict[str, list[dict[str, Any]]] = {}
    for rec in valid_records:
        pk = str(rec.get("part_key") or _canonical_part_key(rec.get("regions") or [], rec.get("mode") or "single"))
        if reg_filter:
            regs_low = {str(x).strip().lower() for x in (rec.get("regions") or [])}
            if reg_filter not in regs_low and pk.lower() != reg_filter:
                continue
        item = dict(rec)
        item["part_key"] = pk
        item["anim"] = str(rec.get("anim") or "")
        item["is_active"] = (active_map.get(pk) == rec.get("id"))
        item["image_url"] = _file_url(rec["image_path"])
        grouped.setdefault(pk, []).append(item)

    parts_list: list[dict[str, Any]] = []
    total_count = 0
    for pk, items in grouped.items():
        items.sort(key=lambda r: int(r.get("ts_ms") or 0), reverse=True)
        total_count += len(items)
        latest = items[0]
        parts_list.append(
            {
                "part_key": pk,
                "mode": latest.get("mode") or ("composite" if len(latest.get("regions") or []) > 1 else "single"),
                "regions": latest.get("regions") or [pk],
                "active_id": active_map.get(pk, ""),
                "latest_ts_ms": int(latest.get("ts_ms") or 0),
                "count": len(items),
                "records": items,
            }
        )
    parts_list.sort(key=lambda g: g["latest_ts_ms"], reverse=True)
    return {
        "ok": True,
        "atlas_path": str(atlas_path.resolve()),
        "total_count": total_count,
        "parts_count": len(parts_list),
        "parts": parts_list,
    }


def list_atlas_reference_candidates(atlas_path: Path, cfg: StudioConfig) -> dict[str, Any]:
    """只读收集当前图集可作为「跨动作/同类部位参考图」的本地记录（历史应用、已保留候选、已生效MOD拆片），绝不写入 mods/。"""
    resolved_atlas = atlas_path.resolve()
    atlas_stem = sat.sanitize_filename(_atlas_stem(resolved_atlas))
    items: list[dict[str, Any]] = []
    seen_paths: set[str] = set()
    active_single_low: set[str] = set()

    # 1. 已应用过并记录在局部历史里的图（含单部件与合成历史）
    hist = list_applied_part_history(resolved_atlas, cfg)
    for grp in hist.get("parts") or []:
        for rec in grp.get("records") or []:
            img_s = str(rec.get("image_path") or "").strip()
            if not img_s:
                continue
            img_p = Path(img_s).resolve()
            if not img_p.is_file() or not is_inside(img_p, cfg.work_dir):
                continue
            regs = [str(r).strip() for r in (rec.get("regions") or []) if str(r).strip()]
            mode = str(rec.get("mode") or ("composite" if len(regs) > 1 else "single"))
            if rec.get("is_active") and mode == "single":
                for r in regs:
                    active_single_low.add(r.lower())
            p_key = str(img_p).lower()
            if p_key in seen_paths:
                continue
            seen_paths.add(p_key)
            items.append(
                {
                    "source": "history",
                    "mode": mode,
                    "regions": regs or ([str(rec.get("part_key") or "")] if rec.get("part_key") else []),
                    "part_key": str(rec.get("part_key") or (regs[0] if regs else img_p.stem)),
                    "path": str(img_p),
                    "url": _file_url(img_p),
                    "seed": rec.get("seed", "-"),
                    "engine": rec.get("engine") or "sdxl",
                    "anim": str(rec.get("anim") or ""),
                    "time_str": str(rec.get("time_str") or ""),
                }
            )

    # 2. 单部件工作区里已星标保留的本地候选图（未应用到游戏也可作为其他动作参考）
    atlas_work_dir = (cfg.work_dir / atlas_stem).resolve()
    if atlas_work_dir.is_dir() and is_inside(atlas_work_dir, cfg.work_dir):
        with _RUNS_DIR_LOCK:
            for rdir in sorted(atlas_work_dir.iterdir(), key=lambda p: p.name.lower()):
                if not rdir.is_dir():
                    continue
                runs_dir = rdir / "runs"
                if not runs_dir.is_dir():
                    continue
                fallback_reg = rdir.name
                meta_guess = rdir / f"{rdir.name}_meta.json"
                if meta_guess.is_file():
                    try:
                        m_obj = json.loads(meta_guess.read_text(encoding="utf-8"))
                        if m_obj.get("region_name"):
                            fallback_reg = str(m_obj["region_name"]).strip()
                    except Exception:
                        pass
                for rp in sorted(runs_dir.glob("run_*.png"), key=lambda p: p.stat().st_mtime, reverse=True):
                    sc_p = rp.with_suffix(".json")
                    if not sc_p.is_file():
                        continue
                    try:
                        sc = json.loads(sc_p.read_text(encoding="utf-8"))
                    except Exception:
                        continue
                    if not sc.get("pinned"):
                        continue
                    reg_nm = fallback_reg
                    mp_str = str(sc.get("meta_path") or "").strip()
                    if mp_str and is_inside(mp_str, cfg.work_dir) and Path(mp_str).is_file():
                        try:
                            m2 = json.loads(Path(mp_str).read_text(encoding="utf-8"))
                            if m2.get("region_name"):
                                reg_nm = str(m2["region_name"]).strip()
                        except Exception:
                            pass
                    rp_res = rp.resolve()
                    p_key = str(rp_res).lower()
                    if p_key in seen_paths:
                        continue
                    seen_paths.add(p_key)
                    items.append(
                        {
                            "source": "pinned",
                            "mode": "single",
                            "regions": [reg_nm] if reg_nm else [],
                            "part_key": reg_nm or rp_res.stem,
                            "path": str(rp_res),
                            "url": _file_url(rp_res),
                            "seed": sc.get("seed", "-"),
                            "engine": sc.get("engine") or "sdxl",
                            "anim": "",
                            "time_str": "",
                        }
                    )

    # 3. 当前 mods/ 中已修改但尚未在单部件历史中登记的部位（只读拆片缓存至 _ref_cache）
    try:
        pages = sat.parse_atlas(resolved_atlas)
        mod_states = _detect_modified_regions_for_atlas(resolved_atlas, cfg, pages=pages)
    except Exception:
        pages = []
        mod_states = {}

    edited_lows = [rl for rl, st in mod_states.items() if st == "edited" and rl not in active_single_low]
    if edited_lows and pages:
        mods_sig = _mods_signature_for_atlas(resolved_atlas, cfg.mods_dir, True)
        sig_tag = hashlib.sha1(mods_sig.encode("utf-8")).hexdigest()[:10] if mods_sig else "mod"
        ref_cache_dir = cfg.work_dir / "_ref_cache" / atlas_stem
        poly_data = sat.load_atlas_polygons(resolved_atlas)
        reg_lookup: dict[str, tuple[Any, Any]] = {}
        for pg in pages:
            for reg in pg.regions:
                reg_lookup.setdefault(reg.name.lower(), (pg, reg))

        opened_pages: dict[str, Image.Image] = {}
        try:
            for rl in edited_lows:
                pair = reg_lookup.get(rl)
                if not pair:
                    continue
                pg, reg = pair
                pn = Path(pg.name).name
                mod_png = (cfg.mods_dir / pn).resolve()
                if not is_inside(mod_png, cfg.mods_dir) or not mod_png.is_file():
                    continue
                ref_cache_dir.mkdir(parents=True, exist_ok=True)
                out_p = ref_cache_dir / f"{sat.sanitize_filename(reg.name)}_{sig_tag}.png"
                if not out_p.is_file():
                    if pn not in opened_pages:
                        mod_rgba = Image.open(mod_png).convert("RGBA")
                        exp_w, exp_h = int(getattr(pg, "width", 0) or 0), int(getattr(pg, "height", 0) or 0)
                        if (exp_w <= 0 or exp_h <= 0) and getattr(pg, "path", None) and Path(pg.path).is_file():
                            with Image.open(pg.path) as orig_f:
                                exp_w, exp_h = orig_f.size
                        if exp_w > 0 and exp_h > 0 and mod_rgba.size != (exp_w, exp_h):
                            mod_rgba = mod_rgba.resize((exp_w, exp_h), Image.Resampling.LANCZOS)
                        opened_pages[pn] = mod_rgba
                    clean_up, _mask_im, _used_poly = sat.extract_upright_region(
                        reg, opened_pages[pn], poly_data=poly_data, isolate=True
                    )
                    tmp_p = out_p.with_name(f".{out_p.name}.{os.getpid()}.tmp.png")
                    clean_up.save(tmp_p, "PNG")
                    os.replace(tmp_p, out_p)
                out_res = out_p.resolve()
                p_key = str(out_res).lower()
                if p_key in seen_paths:
                    continue
                seen_paths.add(p_key)
                items.append(
                    {
                        "source": "mod",
                        "mode": "single",
                        "regions": [reg.name],
                        "part_key": reg.name,
                        "path": str(out_res),
                        "url": _file_url(out_res),
                        "seed": "-",
                        "engine": "mod",
                        "anim": "",
                        "time_str": "",
                    }
                )
        finally:
            for im in opened_pages.values():
                try:
                    im.close()
                except Exception:
                    pass

    return {
        "ok": True,
        "atlas_path": str(resolved_atlas),
        "items": items,
    }


def save_uploaded_reference_image(data_url: str, filename: str, cfg: StudioConfig) -> dict[str, Any]:
    """将本地上传参考图解码并校验后保存到 work_dir/_uploaded_refs，不触碰 mods/。"""
    src = (data_url or "").strip()
    if not src:
        raise ValueError("缺少参考图内容")
    up_dir = cfg.work_dir / "_uploaded_refs"
    up_dir.mkdir(parents=True, exist_ok=True)
    ts = _next_backup_ts_ms()
    out_p = up_dir / f"ref_{ts}_{uuid.uuid4().hex[:6]}.png"
    saved = _decode_rgba_data_url(src, out_p, max_dim=2048)
    if saved is None or not saved.is_file():
        raise ValueError("上传的参考图为空或全透明，请更换有效图片")
    clean_name = Path(str(filename or "local_ref.png")).name or "local_ref.png"
    return {
        "ok": True,
        "path": str(saved.resolve()),
        "url": _file_url(saved),
        "name": clean_name,
    }


def transfer_reference_as_refine_base(
    meta_path: Path,
    ref_image_path: Path,
    cfg: StudioConfig,
) -> dict[str, Any]:
    """将单部件参考图按目标部位 Alpha 轮廓对齐迁移为本地候选/精修底图（绝不写入 mods/）。"""
    if not is_inside(meta_path, cfg.work_dir):
        raise PermissionError("Invalid or disallowed meta_path")
    if not is_allowed_path(ref_image_path, cfg):
        raise PermissionError("Invalid or disallowed ref_image_path")

    mp = meta_path.resolve()
    rp = ref_image_path.resolve()
    if not mp.is_file():
        raise FileNotFoundError(f"meta_path not found: {mp}")
    if not rp.is_file():
        raise FileNotFoundError(f"ref_image_path not found: {rp}")

    sidecar_p = rp.with_suffix(".json")
    if sidecar_p.is_file():
        try:
            sc = json.loads(sidecar_p.read_text(encoding="utf-8"))
            if str(sc.get("box_meta_path") or "").strip() or str(sc.get("mode") or "").strip().lower() == "composite":
                raise ValueError(
                    "该参考图是多部件合成画布，无法直接按单部件轮廓迁移底图；请保持选中作为「跨动作参考图」直接点生成即可"
                )
        except ValueError:
            raise
        except Exception:
            pass

    meta = json.loads(mp.read_text(encoding="utf-8"))
    target_img_p = Path(meta["image_file"]).resolve()
    if not target_img_p.is_file():
        raise FileNotFoundError(f"Target region image not found: {target_img_p}")

    with Image.open(rp) as rim:
        ref_rgba = rim.convert("RGBA")
        ref_a = ref_rgba.getchannel("A")
        min_a, _max_a = ref_a.getextrema()
        if min_a >= 250 and max(ref_rgba.size) >= 768:
            raise ValueError(
                "该参考图是多部件合成画布，无法直接按单部件轮廓迁移底图；请保持选中作为「跨动作参考图」直接点生成即可"
            )
        rbox = ref_a.getbbox() or (0, 0, ref_rgba.width, ref_rgba.height)
        ref_crop = ref_rgba.crop(rbox)

    with Image.open(target_img_p) as tim:
        target_rgba = tim.convert("RGBA")
        target_a = target_rgba.getchannel("A")
        tbox = target_a.getbbox() or (0, 0, target_rgba.width, target_rgba.height)

    tw = max(1, tbox[2] - tbox[0])
    th = max(1, tbox[3] - tbox[1])
    resized_ref = ref_crop.resize((tw, th), Image.Resampling.LANCZOS)
    layer = Image.new("RGBA", target_rgba.size, (0, 0, 0, 0))
    layer.paste(resized_ref, (tbox[0], tbox[1]), resized_ref)
    merged = Image.alpha_composite(target_rgba, layer)
    merged.putalpha(target_a)
    merged = sat.clean_straight_alpha(merged)

    runs_dir = mp.parent / "runs"
    with _RUNS_DIR_LOCK:
        runs_dir.mkdir(parents=True, exist_ok=True)
        ts = _next_backup_ts_ms()
        out_png = runs_dir / f"run_{ts}_transfer_s0.png"
        tmp_png = out_png.with_name(f".{out_png.name}.{os.getpid()}.tmp.png")
        merged.save(tmp_png, "PNG")
        os.replace(tmp_png, out_png)

        sidecar = out_png.with_suffix(".json")
        sidecar.write_text(
            json.dumps(
                {
                    "meta_path": str(mp),
                    "mask_path": None,
                    "seed": 0,
                    "engine": "transfer",
                    "model_name": "cross_action_transfer",
                    "prompt": f"轮廓迁移参考：{rp.name}"[:160],
                    "pinned": False,
                    "pinned_at": None,
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

    cand_obj = {
        "path": str(out_png.resolve()),
        "url": _file_url(out_png),
        "name": out_png.name,
        "seed": 0,
        "meta_path": str(mp),
        "mask_path": None,
        "engine": "transfer",
        "model_name": "cross_action_transfer",
        "pinned": False,
        "pinned_at": None,
    }
    return {"ok": True, "candidate": cand_obj}


def delete_applied_part_history(
    atlas_path: Path,
    record_id: str,
    cfg: StudioConfig,
) -> dict[str, Any]:
    rid = str(record_id or "").strip()
    if not rid:
        raise ValueError("Missing history record id")
    hdir = _part_history_dir(cfg, atlas_path)
    removed = False
    with _PART_HISTORY_LOCK:
        idx = _load_part_history_index(hdir)
        kept: list[dict[str, Any]] = []
        for rec in idx["records"]:
            if rec.get("id") == rid:
                _unlink_part_history_files(rec)
                removed = True
            else:
                kept.append(rec)
        if removed:
            idx["records"] = kept
            for pk in list(idx["active_by_part"].keys()):
                if idx["active_by_part"][pk] == rid:
                    idx["active_by_part"].pop(pk, None)
            _save_part_history_index(hdir, idx)
    res = list_applied_part_history(atlas_path, cfg)
    res["deleted"] = removed
    return res


def clear_applied_part_history(
    atlas_path: Path,
    cfg: StudioConfig,
    part_key: str = "",
) -> dict[str, Any]:
    pk_target = str(part_key or "").strip()
    hdir = _part_history_dir(cfg, atlas_path)
    removed_count = 0
    with _PART_HISTORY_LOCK:
        idx = _load_part_history_index(hdir)
        if not pk_target:
            for rec in idx["records"]:
                _unlink_part_history_files(rec)
                removed_count += 1
            idx["records"] = []
            idx["active_by_part"] = {}
        else:
            kept: list[dict[str, Any]] = []
            for rec in idx["records"]:
                if str(rec.get("part_key") or "") == pk_target:
                    _unlink_part_history_files(rec)
                    removed_count += 1
                else:
                    kept.append(rec)
            idx["records"] = kept
            idx["active_by_part"].pop(pk_target, None)
        if (hdir / "index.json").is_file() or removed_count > 0:
            _save_part_history_index(hdir, idx)
    res = list_applied_part_history(atlas_path, cfg)
    res["cleared_count"] = removed_count
    return res


def _next_backup_ts_ms() -> int:
    global _LAST_BACKUP_TS_MS
    with _BACKUP_TS_LOCK:
        now_ms = int(time.time() * 1000)
        if now_ms <= _LAST_BACKUP_TS_MS:
            now_ms = _LAST_BACKUP_TS_MS + 1
        _LAST_BACKUP_TS_MS = now_ms
        return now_ms


def _snapshot_page_backup(
    page_name: str,
    cfg: StudioConfig,
    batch_id: str | None = None,
    batch_pages: list[str] | None = None,
    action: str = "edit",
    regions: list[str] | None = None,
    atlas_name: str = "",
    seed: Any = None,
    summary: str = "",
    ts_ms: int | None = None,
) -> Path:
    clean_name = Path(page_name).name
    target = (cfg.mods_dir / clean_name).resolve()
    if not is_inside(target, cfg.mods_dir):
        raise ValueError("Target mod path escapes mods directory")

    backup_dir = _backup_dir_for(cfg, clean_name)
    backup_dir.mkdir(parents=True, exist_ok=True)
    eff_ts = int(ts_ms) if ts_ms is not None else _next_backup_ts_ms()
    ts = f"{eff_ts}_{os.getpid()}"
    eff_batch_id = batch_id or f"b_{eff_ts}_{os.getpid()}"
    eff_batch_pages = list(dict.fromkeys([Path(p).name for p in (batch_pages or [clean_name]) if p]))
    if target.is_file():
        bak_png = backup_dir / f"{ts}_prev.png"
        shutil.copy2(target, bak_png)
        bak_meta: dict[str, Any] = {"had_mod": True, "backup_file": str(bak_png), "page_name": clean_name}
    else:
        bak_meta = {"had_mod": False, "backup_file": None, "page_name": clean_name}
    bak_meta["batch_id"] = eff_batch_id
    bak_meta["batch_pages"] = eff_batch_pages
    bak_meta["action"] = action or "edit"
    bak_meta["regions"] = [str(r) for r in (regions or []) if r]
    bak_meta["atlas_name"] = str(atlas_name or "")
    bak_meta["seed"] = seed
    bak_meta["summary"] = str(summary or "")
    bak_meta["ts_ms"] = eff_ts
    bak_meta["created_at"] = round(eff_ts / 1000.0, 3)
    (backup_dir / f"{ts}_meta.json").write_text(
        json.dumps(bak_meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # 限制保留最近 20 份撤销记录
    all_metas = sorted(backup_dir.glob("*_meta.json"))
    if len(all_metas) > 20:
        for old_meta in all_metas[:-20]:
            try:
                old_info = json.loads(old_meta.read_text(encoding="utf-8"))
                if old_info.get("backup_file") and Path(old_info["backup_file"]).is_file():
                    Path(old_info["backup_file"]).unlink()
                old_meta.unlink()
            except Exception:
                pass
        try:
            (backup_dir / "_pruned.flag").write_text("1", encoding="utf-8")
        except OSError:
            pass
    return target


def apply_mod_with_backup(
    meta_path: Path,
    edited_path: Path,
    cfg: StudioConfig,
    mask_path: Path | None = None,
    action: str = "apply",
    summary: str = "",
    source_history_id: str | None = None,
) -> dict[str, Any]:
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    page_name = Path(meta["page_name"]).name
    if not page_name.lower().endswith(".png"):
        raise ValueError(f"Unexpected page_name: {page_name!r}")

    # 校验候选图归属（若存在 sidecar JSON 则核对 meta_path 并自动带出局部画笔掩码）
    sidecar_file = edited_path.with_suffix(".json")
    sc: dict[str, Any] = {}
    effective_mask = mask_path
    if sidecar_file.is_file():
        sc = json.loads(sidecar_file.read_text(encoding="utf-8"))
        sc_meta = sc.get("meta_path")
        if sc_meta and Path(sc_meta).resolve() != meta_path.resolve():
            raise ValueError("候选图与当前选中的部件不匹配，已拒绝应用以避免覆盖错误部件")
        if effective_mask is None and sc.get("mask_path"):
            cand_m = Path(sc["mask_path"]).resolve()
            if cand_m.is_file() and is_inside(cand_m, cfg.work_dir):
                effective_mask = cand_m

    reg_name = str(meta.get("region_name") or "").strip()
    atlas_path_obj = Path(meta["atlas_path"]) if meta.get("atlas_path") else None
    atlas_nm = _atlas_stem(atlas_path_obj) if atlas_path_obj is not None else ""
    seed_val = sc.get("seed")
    seed_note = f" (seed={seed_val})" if seed_val not in (None, "", "-") else ""
    eff_summary = summary or f"单部件改图 · {reg_name or page_name}{seed_note}"

    target = _snapshot_page_backup(
        page_name,
        cfg,
        action=action,
        regions=[reg_name] if reg_name else [],
        atlas_name=atlas_nm,
        seed=seed_val,
        summary=eff_summary,
    )

    sat.pack_region(
        meta_path=meta_path,
        edited_path=edited_path,
        out_path=target,
        stack_on_out=True,
        mask_path=effective_mask,
    )
    history_record: dict[str, Any] | None = None
    if action == "apply" and atlas_path_obj is not None:
        history_record = _record_applied_part_history(
            cfg=cfg,
            atlas_path=atlas_path_obj,
            regions=[reg_name] if reg_name else [page_name],
            mode="single",
            edited_path=edited_path,
            mask_path=effective_mask,
            meta_path=meta_path,
            sidecar=sc,
            source_history_id=source_history_id,
        )
    _MOD_DIFF_CACHE.clear()
    return {
        "ok": True,
        "page_name": page_name,
        "applied_to": str(target),
        "has_active_mod": True,
        "can_undo": True,
        "history_record": history_record,
    }


def hide_region_with_backup(atlas_path: Path, region_name: str, cfg: StudioConfig) -> dict[str, Any]:
    """一键将指定部件在 mods/ 中置为透明（保留撤销历史与多边形安全边界）。"""
    atlas_stem = sat.sanitize_filename(atlas_path.stem.replace(".atlas", ""))
    reg_dir = cfg.work_dir / atlas_stem / sat.sanitize_filename(region_name)
    meta_path = sat.unpack_region(atlas_path, region_name, reg_dir, isolate=True)
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    w, h = int(meta["w"]), int(meta["h"])

    blank_png = reg_dir / "_hide_transparent.png"
    Image.new("RGBA", (w, h), (0, 0, 0, 0)).save(blank_png, "PNG")
    boundary = sat._resolve_pack_boundary_mask(meta, w, h)
    hide_mask_png = reg_dir / "_hide_poly_mask.png"
    if boundary is not None:
        boundary.save(hide_mask_png, "PNG")
        eff_mask: Path | None = hide_mask_png
    else:
        eff_mask = Path(meta["mask_file"])

    res = apply_mod_with_backup(
        meta_path,
        blank_png,
        cfg,
        mask_path=eff_mask,
        action="hide",
        summary=f"隐藏部件 · {meta['region_name']}",
    )
    res["region_name"] = meta["region_name"]
    return res


def restore_region_with_backup(atlas_path: Path, region_name: str, cfg: StudioConfig) -> dict[str, Any]:
    """仅将指定部件在 mods/ 中逐像素无损恢复为官方原图（保留透明区原生 RGB；整页无差异时自动清理 mods 文件）。"""
    pages = sat.parse_atlas(atlas_path)
    reg = sat.find_region(pages, region_name)
    page_name = Path(reg.page_name).name
    target = (cfg.mods_dir / page_name).resolve()
    if not is_inside(target, cfg.mods_dir):
        raise ValueError("Target mod path escapes mods directory")

    if not target.is_file():
        bdir = _backup_dir_for(cfg, page_name)
        has_undo = bdir.is_dir() and any(bdir.glob("*_meta.json"))
        return {
            "ok": True,
            "already_original": True,
            "region_name": reg.name,
            "page_name": page_name,
            "has_active_mod": False,
            "page_cleaned": False,
            "can_undo": has_undo,
        }

    if not reg.page_path.is_file():
        raise FileNotFoundError(f"Original page PNG not found: {reg.page_path}")

    _snapshot_page_backup(
        page_name,
        cfg,
        action="restore",
        regions=[reg.name],
        atlas_name=_atlas_stem(atlas_path),
        summary=f"还原部件 · {reg.name}",
    )

    with Image.open(reg.page_path) as o_f, Image.open(target) as m_f:
        orig_im = o_f.convert("RGBA")
        mod_im = m_f.convert("RGBA")

    poly_m = sat.build_region_polygon_mask(reg, sat.load_atlas_polygons(atlas_path))
    if poly_m is None:
        crop_packed = orig_im.crop(reg.packed_box)
        upright = sat.rotate_to_upright(crop_packed, reg.rotate)
        _, vis_mask = sat.isolate_main_region(upright, alpha_thresh=1)
        if vis_mask.getbbox() is not None:
            poly_m = sat.rotate_to_packed(vis_mask, reg.rotate)
        else:
            poly_m = Image.new("L", (reg.packed_w, reg.packed_h), 255)

    x0 = max(0, min(orig_im.width, reg.x))
    y0 = max(0, min(orig_im.height, reg.y))
    x1 = max(x0, min(orig_im.width, reg.x + reg.packed_w))
    y1 = max(y0, min(orig_im.height, reg.y + reg.packed_h))
    if x1 <= x0 or y1 <= y0:
        raise ValueError(f"Region {reg.name} bounds out of range")
    if (x0, y0, x1, y1) != (reg.x, reg.y, reg.x + reg.packed_w, reg.y + reg.packed_h):
        poly_m = poly_m.crop((x0 - reg.x, y0 - reg.y, x1 - reg.x, y1 - reg.y))
    orig_crop = orig_im.crop((x0, y0, x1, y1))
    if poly_m.size != orig_crop.size:
        poly_m = poly_m.resize(orig_crop.size, Image.Resampling.NEAREST)

    if mod_im.size == orig_im.size:
        tx, ty, tpw, tph = x0, y0, orig_crop.width, orig_crop.height
        src_crop, src_mask = orig_crop, poly_m
    else:
        cw, ch = mod_im.size
        ow, oh = orig_im.size
        if cw * oh != ch * ow or cw < ow:
            raise ValueError(f"Mod atlas size {(cw, ch)} is incompatible with original {(ow, oh)}")
        sx = cw / float(ow)
        sy = ch / float(oh)
        tx = int(round(x0 * sx))
        ty = int(round(y0 * sy))
        tpw = max(1, min(cw - tx, int(round(orig_crop.width * sx))))
        tph = max(1, min(ch - ty, int(round(orig_crop.height * sy))))
        src_crop = orig_crop.resize((tpw, tph), Image.Resampling.LANCZOS)
        src_mask = poly_m.resize((tpw, tph), Image.Resampling.NEAREST)

    mpx = mod_im.load()
    opx = src_crop.load()
    pmpx = src_mask.load()
    for py in range(tph):
        ay = ty + py
        for px_i in range(tpw):
            if pmpx[px_i, py] > 0:
                mpx[tx + px_i, ay] = opx[px_i, py]

    page_cleaned = False
    if mod_im.size == orig_im.size and _rgba_max_diff_channel(orig_im, mod_im).getbbox() is None:
        target.unlink(missing_ok=True)
        page_cleaned = True
    else:
        tmp_file = target.with_name(f"{target.stem}.restore.{int(time.time() * 1000)}_{os.getpid()}.png")
        mod_im.save(tmp_file, "PNG")
        os.replace(tmp_file, target)

    _MOD_DIFF_CACHE.clear()
    _clear_part_history_active(atlas_path, cfg, region_name=reg.name)
    return {
        "ok": True,
        "region_name": reg.name,
        "page_name": page_name,
        "applied_to": str(target),
        "has_active_mod": not page_cleaned,
        "page_cleaned": page_cleaned,
        "can_undo": True,
    }


def _count_hit_pixels_in_box(layout: dict[str, Any], box: list[float]) -> dict[str, int]:
    pw = int(layout.get("preview_width") or 0)
    ph = int(layout.get("preview_height") or 0)
    pal = layout.get("hit_palette") or []
    rle = layout.get("hit_rle") or ""
    if pw <= 0 or ph <= 0 or not pal or not rle:
        return {}

    bx0 = max(0, min(pw - 1, int(box[0])))
    by0 = max(0, min(ph - 1, int(box[1])))
    bx1 = max(0, min(pw - 1, int(round(box[2]))))
    by1 = max(0, min(ph - 1, int(round(box[3]))))
    if bx1 < bx0 or by1 < by0:
        return {}

    counts = [0] * len(pal)
    pos = 0
    for seg in rle.split(","):
        sep = seg.find(":")
        if sep <= 0:
            continue
        rid = int(seg[:sep])
        rlen = int(seg[sep + 1 :])
        if rlen <= 0:
            continue
        end = pos + rlen
        if rid >= 0 and rid < len(pal):
            y_start = max(by0, pos // pw)
            y_end = min(by1, (end - 1) // pw)
            for yy in range(y_start, y_end + 1):
                row_s = yy * pw
                xs = max(bx0, pos - row_s)
                xe = min(bx1, end - 1 - row_s)
                if xe >= xs:
                    counts[rid] += (xe - xs + 1)
        pos = end
        if pos >= pw * ph:
            break
    return {pal[i]: counts[i] for i in range(len(pal)) if counts[i] > 0}


def prepare_composite_box_workspace(
    atlas_path: Path,
    box: list[float] | None,
    cfg: StudioConfig,
    anim: str = "",
    use_mods: bool = True,
    selected_regions: list[str] | None = None,
    expand_empty: bool = False,
    explicit_only: bool = False,
    reference_regions: list[str] | None = None,
    staged_items: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    skel_path = _find_skel_for_atlas(atlas_path)
    if skel_path is None or not cfg.dump_exe_path.is_file():
        raise RuntimeError("该图集缺少骨骼或渲染工具")

    layout = get_atlas_preview_and_layout(atlas_path, cfg, anim=anim, use_mods=use_mods)
    if not layout.get("has_preview"):
        raise RuntimeError("无法获取合成参考图")

    vr = layout.get("visible_regions") or {}
    pal = layout.get("hit_palette") or []
    z_map = {n.lower(): idx for idx, n in enumerate(pal)}
    vr_low = {k.lower(): (k, v) for k, v in vr.items()}

    if not box:
        req_names = list(dict.fromkeys(str(s).strip() for s in (selected_regions or []) if str(s).strip()))
        if not req_names:
            raise ValueError("请先至少选择 1 个部件")
        missing = [n for n in req_names if n.lower() not in vr_low]
        if missing:
            raise ValueError(
                f"部件 {', '.join(missing)} 在当前动作「{layout.get('anim') or 'default'}」中未出现，无法联合重绘"
            )
        pw = float(layout.get("preview_width") or PREVIEW_MAX_SIZE)
        ph = float(layout.get("preview_height") or PREVIEW_MAX_SIZE)
        boxes = [vr_low[n.lower()][1] for n in req_names]
        x0 = max(0.0, min(b[0] for b in boxes) - 4.0)
        y0 = max(0.0, min(b[1] for b in boxes) - 4.0)
        x1 = min(pw, max(b[2] for b in boxes) + 4.0)
        y1 = min(ph, max(b[3] for b in boxes) + 4.0)
        if (x1 - x0) < 4 or (y1 - y0) < 4:
            raise ValueError("所选部件渲染范围过小，无法构建重绘区域")
        explicit_only = True
    else:
        if len(box) != 4:
            raise ValueError("Invalid box coordinates")
        x0 = min(float(box[0]), float(box[2]))
        y0 = min(float(box[1]), float(box[3]))
        x1 = max(float(box[0]), float(box[2]))
        y1 = max(float(box[1]), float(box[3]))
        if (x1 - x0) < 4 or (y1 - y0) < 4:
            raise ValueError("框选区域太小，请拉大一些")

    hit_counts = _count_hit_pixels_in_box(layout, [x0, y0, x1, y1])

    ref_low = {str(s).strip().lower() for s in (reference_regions or []) if str(s).strip()}
    overlapping: list[dict[str, Any]] = []
    if explicit_only:
        req_names = list(dict.fromkeys(str(s).strip() for s in (selected_regions or []) if str(s).strip()))
        seen_low: set[str] = set()
        for req in req_names:
            low = req.lower()
            if low in seen_low:
                continue
            seen_low.add(low)
            canon, rbox = vr_low.get(low, (req, [x0, y0, x1, y1]))
            overlapping.append(
                {
                    "name": canon,
                    "z": z_map.get(low, -1),
                    "visible_px": hit_counts.get(canon, 0),
                    "box": rbox,
                    "selected": True,
                    "reference": low in ref_low,
                }
            )
        if not overlapping:
            raise ValueError("请先至少选择 1 个部件")
        overlapping.sort(key=lambda d: (-d["z"], -d["visible_px"], d["name"].lower()))
        chosen_names = [d["name"] for d in overlapping]
    else:
        for name, rbox in vr.items():
            if rbox[2] < x0 or rbox[0] > x1 or rbox[3] < y0 or rbox[1] > y1:
                continue
            vis_px = hit_counts.get(name, 0)
            z_idx = z_map.get(name.lower(), -1)
            overlapping.append({"name": name, "z": z_idx, "visible_px": vis_px, "box": rbox})

        if not overlapping:
            raise ValueError("框选区域内没有检测到任何可见/隐藏部件")

        overlapping.sort(key=lambda d: (-d["z"], -d["visible_px"], d["name"].lower()))
        if selected_regions is not None:
            sel_low = {s.strip().lower() for s in selected_regions if s.strip()}
        else:
            sel_low = {d["name"].lower() for d in overlapping if d["visible_px"] > 25}
            if not sel_low:
                sel_low = {d["name"].lower() for d in overlapping}

        chosen_names = [d["name"] for d in overlapping if d["name"].lower() in sel_low]
        if not chosen_names:
            chosen_names = [overlapping[0]["name"]]
            sel_low = {chosen_names[0].lower()}

        for d in overlapping:
            is_sel = d["name"].lower() in sel_low
            d["selected"] = is_sel
            d["reference"] = is_sel and (d["name"].lower() in ref_low)

    editable_names = [d["name"] for d in overlapping if d["selected"] and not d.get("reference")]
    ref_names = [d["name"] for d in overlapping if d["selected"] and d.get("reference")]
    if not editable_names:
        raise ValueError("至少需要保留 1 个可修改部件（不能全部设为仅参考）")

    staged_info = _resolve_staged_preview_items(
        staged_items or [],
        cfg,
        expected_atlas=atlas_path,
        exclude_regions={n.lower() for n in editable_names},
        ignore_missing=True,
    )
    resolved_staged = staged_info["items"]
    staged_sig = staged_info["staged_sig"]
    staged_regions = staged_info["staged_regions"]
    staged_part = f"|staged:{staged_sig}" if staged_sig else ""

    mods_sig = _mods_signature_for_atlas(atlas_path, cfg.mods_dir, use_mods)
    atlas_stem = sat.sanitize_filename(_atlas_stem(atlas_path))
    box_key = hashlib.sha1(
        (
            f"{PREVIEW_CACHE_VERSION}|{atlas_path.resolve()}|{anim}|{round(x0,1)},{round(y0,1)},{round(x1,1)},{round(y1,1)}|"
            f"edit:{','.join(sorted(editable_names))}|ref:{','.join(sorted(ref_names))}|{int(bool(expand_empty))}|{int(bool(explicit_only))}|{mods_sig}{staged_part}"
        ).encode("utf-8")
    ).hexdigest()[:12]
    box_dir = cfg.work_dir / "_composite" / atlas_stem / box_key
    box_dir.mkdir(parents=True, exist_ok=True)
    img_out = box_dir / "box_input.png"
    mask_out = box_dir / "box_mask.png"
    meta_out = box_dir / "box_meta.json"
    ref_out = box_dir / "box_ref.png"
    ref_crop_out = box_dir / "box_ref_crop.png"
    regions_file = box_dir / "regions.txt"
    regions_file.write_text("\n".join(editable_names), encoding="utf-8")

    with _staged_mods_context(atlas_path, skel_path, resolved_staged, cfg, use_mods=use_mods) as eff_mods_dir:
        cmd = [
            str(cfg.dump_exe_path),
            "--render-box",
            str(atlas_path),
            str(skel_path),
            "--box",
            f"{x0:.2f},{y0:.2f},{x1:.2f},{y1:.2f}",
            "--regions-file",
            str(regions_file),
            "--out-img",
            str(img_out),
            "--out-mask",
            str(mask_out),
            "--out-meta",
            str(meta_out),
            "--canvas",
            "1024",
            "--pad-ratio",
            "0.28",
            "--expand-empty",
            "1" if expand_empty else "0",
            "--preview-size",
            str(PREVIEW_MAX_SIZE),
        ]
        if ref_names:
            ref_regions_file = box_dir / "ref_regions.txt"
            ref_regions_file.write_text("\n".join(ref_names), encoding="utf-8")
            cmd.extend(["--ref-regions-file", str(ref_regions_file), "--out-ref", str(ref_out)])
        if anim:
            cmd.extend(["--anim", anim])
        if eff_mods_dir is not None:
            cmd.extend(["--mods-dir", str(eff_mods_dir)])
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run(cmd, capture_output=True, text=True, creationflags=flags, timeout=30)
    if proc.returncode == 3:
        if not meta_out.is_file():
            shutil.rmtree(box_dir, ignore_errors=True)
        raise ValueError("当前勾选的可修改图层在框内没有有效像素（可能被前层完全挡住或需勾选「填补网格内透明空洞」）")
    if proc.returncode != 0 or not img_out.is_file() or not meta_out.is_file():
        raise RuntimeError(f"Render box failed: {proc.stderr or proc.stdout}")

    has_ref_img = False
    has_ref_crop = False
    if ref_names and ref_out.is_file():
        has_ref_img = True
        try:
            with Image.open(ref_out) as rf_im:
                rf_rgba = rf_im.convert("RGBA")
                rb = rf_rgba.getchannel("A").getbbox()
                if rb:
                    pad = 8
                    cw, ch = rf_rgba.size
                    crop_box = (
                        max(0, rb[0] - pad),
                        max(0, rb[1] - pad),
                        min(cw, rb[2] + pad),
                        min(ch, rb[3] + pad),
                    )
                    rf_rgba.crop(crop_box).save(ref_crop_out, "PNG")
                    has_ref_crop = True
        except Exception:
            has_ref_crop = False

    bmeta = json.loads(meta_out.read_text(encoding="utf-8"))
    bmeta["preview_box"] = [round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2)]
    bmeta["use_mods"] = bool(use_mods)
    bmeta["image_file"] = str(img_out.resolve())
    bmeta["mask_file"] = str(mask_out.resolve())
    bmeta["editable_regions"] = editable_names
    bmeta["reference_regions"] = ref_names
    bmeta["selected_regions"] = chosen_names
    bmeta["ref_image_file"] = str(ref_out.resolve()) if has_ref_img else ""
    bmeta["ref_crop_file"] = str(ref_crop_out.resolve()) if has_ref_crop else ""
    bmeta["layers"] = overlapping
    bmeta["staged_count"] = len(resolved_staged)
    bmeta["staged_regions"] = staged_regions
    meta_out.write_text(json.dumps(bmeta, ensure_ascii=False, indent=2), encoding="utf-8")

    # 复合预览 Overlay 图（青色标注可重绘区，琥珀色标注仅参考锁定区）
    overlay_out = box_dir / "box_preview_overlay.png"
    with Image.open(img_out) as im, Image.open(mask_out) as mk:
        base = im.convert("RGBA")
        ml = mk.convert("L")
        tint = Image.new("RGBA", base.size, (56, 217, 255, 0))
        t_alpha = ml.point(lambda v: 75 if v > 8 else 0, mode="L")
        tint.putalpha(t_alpha)
        comp = Image.alpha_composite(base, tint)
        if has_ref_img:
            with Image.open(ref_out) as rfi:
                ra = rfi.convert("RGBA").getchannel("A")
                if ra.size != base.size:
                    ra = ra.resize(base.size, Image.Resampling.BILINEAR)
                # 仅在非重绘区叠加暖琥珀色以直观区分「修改区 vs 参考区」
                non_mask = ml.point(lambda v: 0 if v > 8 else 255, mode="L")
                ref_only_a = ImageChops.darker(ra.point(lambda v: 48 if v > 8 else 0, mode="L"), non_mask)
                ref_tint = Image.new("RGBA", base.size, (245, 185, 66, 0))
                ref_tint.putalpha(ref_only_a)
                comp = Image.alpha_composite(comp, ref_tint)
        comp.save(overlay_out, "PNG")

    pages_list = bmeta.get("page_names") or []
    active_mods = _active_mod_names(cfg.mods_dir)
    has_active = any(Path(pn).name.lower() in active_mods for pn in pages_list)
    can_undo = any(
        _backup_dir_for(cfg, Path(pn).name).is_dir()
        and any(_backup_dir_for(cfg, Path(pn).name).glob("*_meta.json"))
        for pn in pages_list
    )

    recent_runs = _list_composite_box_candidates(meta_out, default_mask_path=mask_out)

    return {
        "mode": "box",
        "box_meta_path": str(meta_out.resolve()),
        "atlas_path": bmeta["atlas_path"],
        "anim": bmeta.get("anim", ""),
        "page_names": pages_list,
        "page_name": pages_list[0] if pages_list else "",
        "canvas_size": int(bmeta.get("canvas_size") or 1024),
        "crop_preview": bmeta.get("crop_preview"),
        "mask_pixels": int(bmeta.get("mask_pixels") or 0),
        "expand_empty": bool(bmeta.get("expand_empty")),
        "image_path": str(img_out.resolve()),
        "image_url": _file_url(overlay_out),
        "raw_image_url": _file_url(img_out),
        "mask_path": str(mask_out.resolve()),
        "mask_url": _file_url(mask_out),
        "layers": overlapping,
        "selected_regions": chosen_names,
        "editable_regions": editable_names,
        "reference_regions": ref_names,
        "ref_image_file": bmeta.get("ref_image_file", ""),
        "ref_crop_file": bmeta.get("ref_crop_file", ""),
        "ref_crop_url": _file_url(ref_crop_out) if has_ref_crop else "",
        "has_active_mod": has_active,
        "can_undo": can_undo,
        "staged_count": len(resolved_staged),
        "staged_regions": staged_regions,
        "recent_runs": recent_runs,
    }


def apply_composite_box_with_backup(
    box_meta_path: Path,
    edited_path: Path,
    cfg: StudioConfig,
    mask_path: Path | None = None,
    source_history_id: str | None = None,
) -> dict[str, Any]:
    bmeta = json.loads(box_meta_path.read_text(encoding="utf-8"))
    sidecar_file = edited_path.with_suffix(".json")
    sc: dict[str, Any] = {}
    effective_mask = mask_path
    if sidecar_file.is_file():
        sc = json.loads(sidecar_file.read_text(encoding="utf-8"))
        sc_meta = sc.get("box_meta_path")
        if sc_meta and Path(sc_meta).resolve() != box_meta_path.resolve():
            part_hist_root = cfg.work_dir / "_part_history"
            is_hist_compat = False
            if is_inside(edited_path, part_hist_root):
                try:
                    same_atlas = Path(sc.get("atlas_path") or "").resolve() == Path(bmeta.get("atlas_path") or "").resolve()
                    sc_regs = {str(r).strip().lower() for r in (sc.get("regions") or []) if str(r).strip()}
                    bm_regs = {str(r).strip().lower() for r in (bmeta.get("regions") or []) if str(r).strip()}
                    is_hist_compat = bool(same_atlas and sc_regs and sc_regs == bm_regs and sc.get("crop") == bmeta.get("crop"))
                except Exception:
                    is_hist_compat = False
            if not is_hist_compat:
                raise ValueError("候选图与当前框选区域不匹配，已拒绝应用以避免覆盖错误部件")
        if effective_mask is None and sc.get("mask_path"):
            cand_m = Path(sc["mask_path"]).resolve()
            if cand_m.is_file() and is_inside(cand_m, cfg.work_dir):
                effective_mask = cand_m

    if effective_mask is None:
        effective_mask = Path(bmeta["mask_file"]).resolve()

    pages = list(dict.fromkeys([Path(pn).name for pn in (bmeta.get("page_names") or []) if Path(pn).name.lower().endswith(".png")]))
    if not pages:
        raise ValueError("框选元数据缺少目标图集页信息")
    ts_ms = _next_backup_ts_ms()
    batch_id = f"b_{ts_ms}_{os.getpid()}"
    batch_pages = pages
    regions_list = [str(r) for r in (bmeta.get("regions") or []) if r]
    ref_regions_list = [str(r) for r in (bmeta.get("ref_regions") or bmeta.get("reference_regions") or []) if r]
    atlas_path_obj = Path(bmeta["atlas_path"]) if bmeta.get("atlas_path") else None
    atlas_nm = _atlas_stem(atlas_path_obj) if atlas_path_obj is not None else ""
    seed_val = sc.get("seed")
    seed_note = f" (seed={seed_val})" if seed_val not in (None, "", "-") else ""
    reg_preview = "+".join(regions_list[:3]) + (f" 等{len(regions_list)}个" if len(regions_list) > 3 else "")
    eff_summary = f"多选改图 · {reg_preview or pages[0]}{seed_note}"
    for pn in pages:
        _snapshot_page_backup(
            pn,
            cfg,
            batch_id=batch_id,
            batch_pages=batch_pages,
            action="composite_apply",
            regions=regions_list,
            atlas_name=atlas_nm,
            seed=seed_val,
            summary=eff_summary,
            ts_ms=ts_ms,
        )

    crop_str = ",".join(str(v) for v in bmeta["crop"])
    regions_file = box_meta_path.parent / "regions.txt"
    regions_file.write_text("\n".join(bmeta["regions"]), encoding="utf-8")
    cmd = [
        str(cfg.dump_exe_path),
        "--backproject",
        str(bmeta["atlas_path"]),
        str(bmeta["skel_path"]),
        "--crop",
        crop_str,
        "--regions-file",
        str(regions_file),
        "--edited",
        str(edited_path),
        "--mask",
        str(effective_mask),
        "--out-dir",
        str(cfg.mods_dir),
        "--base-dir",
        str(cfg.mods_dir),
        "--expand-empty",
        "1" if bmeta.get("expand_empty") else "0",
    ]
    if bmeta.get("anim"):
        cmd.extend(["--anim", str(bmeta["anim"])])
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.run(cmd, capture_output=True, text=True, creationflags=flags, timeout=30)
    if proc.returncode != 0:
        raise RuntimeError(f"Backproject failed: {proc.stderr or proc.stdout}")

    history_record: dict[str, Any] | None = None
    if atlas_path_obj is not None:
        history_record = _record_applied_part_history(
            cfg=cfg,
            atlas_path=atlas_path_obj,
            regions=regions_list,
            mode="composite",
            edited_path=edited_path,
            mask_path=effective_mask,
            box_meta_path=box_meta_path,
            sidecar=sc,
            source_history_id=source_history_id,
            anim=str(bmeta.get("anim") or ""),
            crop=bmeta.get("crop"),
            canvas_size=int(bmeta.get("canvas_size") or 1024),
            reference_regions=ref_regions_list,
        )

    _MOD_DIFF_CACHE.clear()
    return {
        "ok": True,
        "page_name": pages[0],
        "page_names": pages,
        "applied_regions": bmeta["regions"],
        "has_active_mod": True,
        "can_undo": True,
        "history_record": history_record,
    }


def _resolve_staged_preview_items(
    items: list[dict[str, Any]],
    cfg: StudioConfig,
    *,
    expected_atlas: Path | None = None,
    exclude_regions: set[str] | None = None,
    ignore_missing: bool = False,
) -> dict[str, Any]:
    if not isinstance(items, list):
        if ignore_missing:
            return {
                "items": [],
                "common_atlas": expected_atlas.resolve() if expected_atlas is not None else None,
                "common_skel": None,
                "fallback_anim": "",
                "staged_sig": "",
                "staged_regions": [],
            }
        raise ValueError("Missing candidate preview items")
    if not items:
        if ignore_missing:
            return {
                "items": [],
                "common_atlas": expected_atlas.resolve() if expected_atlas is not None else None,
                "common_skel": None,
                "fallback_anim": "",
                "staged_sig": "",
                "staged_regions": [],
            }
        raise ValueError("Missing candidate preview items")
    if len(items) > 24:
        raise ValueError("Too many candidate preview items (max 24)")

    part_hist_root = cfg.work_dir / "_part_history"
    expected_atlas_res = expected_atlas.resolve() if expected_atlas is not None else None
    ex_low = {str(r).strip().lower() for r in (exclude_regions or set()) if str(r).strip()}
    resolved_items: list[dict[str, Any]] = []
    common_atlas: Path | None = expected_atlas_res
    common_skel: Path | None = None
    fallback_anim = ""
    staged_regions: list[str] = []
    staged_regions_seen: set[str] = set()
    sig_parts: list[str] = []

    for idx, raw_item in enumerate(items):
        if not isinstance(raw_item, dict):
            if ignore_missing:
                continue
            raise ValueError(f"Invalid item at index {idx}")
        edited_raw = raw_item.get("edited_path")
        if not edited_raw:
            if ignore_missing:
                continue
            raise ValueError(f"Missing edited_path at index {idx}")
        edited_path = Path(str(edited_raw)).resolve()
        if not is_allowed_path(edited_path, cfg):
            raise PermissionError(f"Disallowed edited_path: {edited_path}")

        raw_meta = raw_item.get("meta_path")
        raw_bmeta = raw_item.get("box_meta_path")
        raw_mask = raw_item.get("mask_path")
        meta_path: Path | None = Path(str(raw_meta)).resolve() if raw_meta else None
        box_meta_path: Path | None = Path(str(raw_bmeta)).resolve() if raw_bmeta else None
        effective_mask: Path | None = Path(str(raw_mask)).resolve() if raw_mask else None
        if meta_path is not None and not is_inside(meta_path, cfg.work_dir):
            raise PermissionError(f"Disallowed meta_path: {meta_path}")
        if box_meta_path is not None and not is_inside(box_meta_path, cfg.work_dir):
            raise PermissionError(f"Disallowed box_meta_path: {box_meta_path}")
        if effective_mask is not None and not is_inside(effective_mask, cfg.work_dir):
            raise PermissionError(f"Disallowed mask_path: {effective_mask}")

        if not edited_path.is_file():
            if ignore_missing:
                continue
            raise FileNotFoundError(f"Candidate image not found: {edited_path}")

        sidecar_file = edited_path.with_suffix(".json")
        sc: dict[str, Any] = {}
        if sidecar_file.is_file():
            try:
                sc = json.loads(sidecar_file.read_text(encoding="utf-8"))
            except Exception:
                sc = {}

        bmeta: dict[str, Any] | None = None
        meta: dict[str, Any] | None = None
        item_regions: list[str] = []
        if box_meta_path is not None:
            if not box_meta_path.is_file():
                if ignore_missing:
                    continue
                raise FileNotFoundError(f"box_meta_path not found: {box_meta_path}")
            try:
                bmeta = json.loads(box_meta_path.read_text(encoding="utf-8"))
            except Exception:
                if ignore_missing:
                    continue
                raise
            sc_meta = sc.get("box_meta_path")
            if sc_meta and Path(sc_meta).resolve() != box_meta_path.resolve():
                is_hist_compat = False
                if is_inside(edited_path, part_hist_root):
                    try:
                        same_atlas = Path(sc.get("atlas_path") or "").resolve() == Path(bmeta.get("atlas_path") or "").resolve()
                        sc_regs = {str(r).strip().lower() for r in (sc.get("regions") or []) if str(r).strip()}
                        bm_regs = {str(r).strip().lower() for r in (bmeta.get("regions") or []) if str(r).strip()}
                        sc_refs = {str(r).strip().lower() for r in (sc.get("ref_regions") or sc.get("reference_regions") or []) if str(r).strip()}
                        bm_refs = {str(r).strip().lower() for r in (bmeta.get("ref_regions") or []) if str(r).strip()}
                        is_hist_compat = bool(
                            same_atlas
                            and sc_regs
                            and sc_regs == bm_regs
                            and sc_refs == bm_refs
                            and sc.get("crop") == bmeta.get("crop")
                        )
                    except Exception:
                        is_hist_compat = False
                if not is_hist_compat:
                    if ignore_missing:
                        continue
                    raise ValueError("候选图与当前多选区域不匹配")
            if effective_mask is None and sc.get("mask_path"):
                cand_m = Path(sc["mask_path"]).resolve()
                if cand_m.is_file() and is_inside(cand_m, cfg.work_dir):
                    effective_mask = cand_m
            if effective_mask is None:
                effective_mask = Path(bmeta["mask_file"]).resolve()
            if ignore_missing and (effective_mask is None or not effective_mask.is_file()):
                continue
            item_atlas = Path(bmeta["atlas_path"]).resolve()
            item_skel: Path | None = Path(bmeta["skel_path"]).resolve()
            if not fallback_anim and bmeta.get("anim"):
                fallback_anim = str(bmeta.get("anim") or "")
            meta_identity = f"box:{box_meta_path.resolve()}"
            item_regions = [
                str(r).strip()
                for r in (bmeta.get("editable_regions") or bmeta.get("regions") or [])
                if str(r).strip()
            ]
        elif meta_path is not None:
            if not meta_path.is_file():
                if ignore_missing:
                    continue
                raise FileNotFoundError(f"meta_path not found: {meta_path}")
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except Exception:
                if ignore_missing:
                    continue
                raise
            sc_meta = sc.get("meta_path")
            if sc_meta and Path(sc_meta).resolve() != meta_path.resolve():
                is_hist_single = False
                if is_inside(edited_path, part_hist_root):
                    try:
                        same_atlas = Path(sc.get("atlas_path") or "").resolve() == Path(meta.get("atlas_path") or "").resolve()
                        sc_regs = [str(r).strip().lower() for r in (sc.get("regions") or []) if str(r).strip()]
                        m_reg = str(meta.get("region_name") or "").strip().lower()
                        is_hist_single = bool(same_atlas and m_reg and m_reg in sc_regs)
                    except Exception:
                        is_hist_single = False
                if not is_hist_single:
                    if ignore_missing:
                        continue
                    raise ValueError("候选图与当前部件不匹配")
            if effective_mask is None and sc.get("mask_path"):
                cand_m = Path(sc["mask_path"]).resolve()
                if cand_m.is_file() and is_inside(cand_m, cfg.work_dir):
                    effective_mask = cand_m
            item_atlas = Path(meta["atlas_path"]).resolve()
            item_skel = _find_skel_for_atlas(item_atlas)
            meta_identity = f"reg:{meta_path.resolve()}"
            rname = str(meta.get("region_name") or "").strip()
            if rname:
                item_regions = [rname]
        else:
            if ignore_missing:
                continue
            raise ValueError("Missing meta_path or box_meta_path")

        if expected_atlas_res is not None and item_atlas != expected_atlas_res:
            if ignore_missing:
                continue
            raise ValueError("所有待预览候选图必须属于同一图集")

        if common_atlas is None:
            common_atlas = item_atlas
            common_skel = item_skel
        elif item_atlas != common_atlas:
            if ignore_missing:
                continue
            raise ValueError("所有待预览候选图必须属于同一图集")
        elif common_skel is None and item_skel is not None:
            common_skel = item_skel

        item_reg_low = {r.lower() for r in item_regions}
        if ex_low and (item_reg_low & ex_low):
            continue

        mask_sig = (
            f"{effective_mask.resolve()}:{effective_mask.stat().st_mtime_ns}"
            if (effective_mask is not None and effective_mask.is_file())
            else "none"
        )
        sig_parts.extend([meta_identity, str(edited_path), str(edited_path.stat().st_mtime_ns), mask_sig])
        for rn in item_regions:
            rl = rn.lower()
            if rl not in staged_regions_seen:
                staged_regions_seen.add(rl)
                staged_regions.append(rn)

        resolved_items.append(
            {
                "edited_path": edited_path,
                "meta_path": meta_path,
                "box_meta_path": box_meta_path,
                "mask_path": effective_mask,
                "bmeta": bmeta,
                "meta": meta,
                "meta_identity": meta_identity,
                "target_regions": item_regions,
            }
        )

    staged_sig = hashlib.sha1("|".join(sig_parts).encode("utf-8")).hexdigest()[:16] if resolved_items else ""
    return {
        "items": resolved_items,
        "common_atlas": common_atlas,
        "common_skel": common_skel,
        "fallback_anim": fallback_anim,
        "staged_sig": staged_sig,
        "staged_regions": staged_regions,
    }


@contextlib.contextmanager
def _staged_mods_context(
    atlas_path: Path,
    skel_path: Path | None,
    resolved_items: list[dict[str, Any]],
    cfg: StudioConfig,
    *,
    use_mods: bool = True,
):
    """在临时目录中叠加本地暂存预览到图集副本（绝不改动 cfg.mods_dir），退出时自动清理。"""
    if not resolved_items:
        yield (cfg.mods_dir if use_mods else None)
        return

    staging = Path(tempfile.mkdtemp(prefix="bd2_staged_mods_"))
    try:
        if use_mods and cfg.mods_dir.is_dir():
            for pg in sat.parse_atlas(atlas_path):
                pn = Path(pg.name).name
                src_mod = (cfg.mods_dir / pn).resolve()
                if is_inside(src_mod, cfg.mods_dir) and src_mod.is_file():
                    shutil.copy2(src_mod, staging / pn)

        eff_skel = skel_path if (skel_path is not None and skel_path.is_file()) else _find_skel_for_atlas(atlas_path)
        for idx, item in enumerate(resolved_items):
            bmeta = item["bmeta"]
            meta = item["meta"]
            eff_m = item["mask_path"]
            ed_p = item["edited_path"]
            if bmeta is not None:
                if eff_m is None or not eff_m.is_file():
                    raise FileNotFoundError("Mask image not found for composite candidate preview")
                item_skel = Path(bmeta["skel_path"]).resolve() if bmeta.get("skel_path") else eff_skel
                if item_skel is None or not item_skel.is_file():
                    raise RuntimeError("Missing skeleton for composite staged preview")
                regions_file = staging / f"regions_{idx}.txt"
                regions_file.write_text("\n".join(bmeta["regions"]), encoding="utf-8")
                crop_str = ",".join(str(v) for v in bmeta["crop"])
                bp_cmd = [
                    str(cfg.dump_exe_path),
                    "--backproject",
                    str(atlas_path),
                    str(item_skel),
                    "--crop",
                    crop_str,
                    "--regions-file",
                    str(regions_file),
                    "--edited",
                    str(ed_p),
                    "--mask",
                    str(eff_m),
                    "--out-dir",
                    str(staging),
                    "--base-dir",
                    str(staging),
                    "--expand-empty",
                    "1" if bmeta.get("expand_empty") else "0",
                ]
                if bmeta.get("anim"):
                    bp_cmd.extend(["--anim", str(bmeta["anim"])])
                flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                bp_proc = subprocess.run(bp_cmd, capture_output=True, text=True, creationflags=flags, timeout=30)
                if bp_proc.returncode != 0:
                    raise RuntimeError(f"Backproject preview failed: {bp_proc.stderr or bp_proc.stdout}")
            elif meta is not None:
                page_name = Path(meta["page_name"]).name
                sat.pack_region(
                    meta_path=item["meta_path"],
                    edited_path=ed_p,
                    out_path=staging / page_name,
                    stack_on_out=True,
                    mask_path=eff_m,
                )
        yield staging
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def render_candidates_composite_preview(
    items: list[dict[str, Any]],
    cfg: StudioConfig,
    anim: str = "",
    use_mods: bool = True,
) -> dict[str, Any]:
    resolved_info = _resolve_staged_preview_items(items, cfg, ignore_missing=False)
    resolved_items: list[dict[str, Any]] = resolved_info["items"]
    common_atlas: Path | None = resolved_info["common_atlas"]
    common_skel: Path | None = resolved_info["common_skel"]
    fallback_anim: str = resolved_info["fallback_anim"]

    assert common_atlas is not None
    if common_skel is None or not common_skel.is_file() or not cfg.dump_exe_path.is_file():
        raise RuntimeError("该图集缺少骨骼或渲染工具，无法生成合成图预览")

    anim_eff = (anim or "").strip() or fallback_anim
    cand_prev_dir = cfg.previews_dir / "_cand_previews"
    cand_prev_dir.mkdir(parents=True, exist_ok=True)
    mods_sig = _mods_signature_for_atlas(common_atlas, cfg.mods_dir, use_mods)

    key_parts = [
        PREVIEW_CACHE_VERSION,
        str(common_atlas),
        anim_eff,
        str(bool(use_mods)),
        mods_sig,
    ]
    for item in resolved_items:
        eff_m = item["mask_path"]
        mask_sig = (
            f"{eff_m.resolve()}:{eff_m.stat().st_mtime_ns}"
            if (eff_m is not None and eff_m.is_file())
            else "none"
        )
        ed_p = item["edited_path"]
        key_parts.extend([item["meta_identity"], str(ed_p), str(ed_p.stat().st_mtime_ns), mask_sig])

    key = hashlib.sha1("|".join(key_parts).encode("utf-8")).hexdigest()[:20]
    out_png = cand_prev_dir / f"cand_{key}.png"
    if out_png.is_file():
        return {
            "ok": True,
            "preview_url": _file_url(out_png),
            "preview_path": str(out_png.resolve()),
            "cached": True,
            "item_count": len(resolved_items),
        }

    tmp_out = cand_prev_dir / f".cand_{key}_{os.getpid()}.tmp.png"
    try:
        with _staged_mods_context(common_atlas, common_skel, resolved_items, cfg, use_mods=use_mods) as staging:
            render_cmd = [
                str(cfg.dump_exe_path),
                "--render",
                str(common_atlas),
                str(common_skel),
                "--out",
                str(tmp_out),
                "--mods-dir",
                str(staging),
                "--size",
                str(PREVIEW_MAX_SIZE),
            ]
            if anim_eff:
                render_cmd.extend(["--anim", anim_eff])
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            r_proc = subprocess.run(render_cmd, capture_output=True, text=True, creationflags=flags, timeout=30)
            if r_proc.returncode != 0 or not tmp_out.is_file():
                raise RuntimeError(f"Render candidate preview failed: {r_proc.stderr or r_proc.stdout}")
            os.replace(tmp_out, out_png)
    finally:
        if tmp_out.is_file():
            try:
                tmp_out.unlink()
            except OSError:
                pass

    # Keep only the newest 40 cached candidate previews
    try:
        cached_files = sorted(cand_prev_dir.glob("cand_*.png"), key=lambda p: p.stat().st_mtime, reverse=True)
        for old_p in cached_files[40:]:
            try:
                old_p.unlink()
            except OSError:
                pass
    except Exception:
        pass

    return {
        "ok": True,
        "preview_url": _file_url(out_png),
        "preview_path": str(out_png.resolve()),
        "cached": False,
        "item_count": len(resolved_items),
    }


def render_candidate_composite_preview(
    edited_path: Path,
    cfg: StudioConfig,
    meta_path: Path | None = None,
    box_meta_path: Path | None = None,
    mask_path: Path | None = None,
    anim: str = "",
    use_mods: bool = True,
) -> dict[str, Any]:
    return render_candidates_composite_preview(
        [
            {
                "edited_path": str(edited_path),
                "meta_path": str(meta_path) if meta_path is not None else "",
                "box_meta_path": str(box_meta_path) if box_meta_path is not None else "",
                "mask_path": str(mask_path) if mask_path is not None else "",
            }
        ],
        cfg=cfg,
        anim=anim,
        use_mods=use_mods,
    )


def _restore_backup_entry(clean_name: str, latest_meta: Path, cfg: StudioConfig) -> None:
    target = (cfg.mods_dir / clean_name).resolve()
    if not is_inside(target, cfg.mods_dir):
        raise ValueError("Invalid page_name")
    info = json.loads(latest_meta.read_text(encoding="utf-8"))
    if info.get("had_mod") and info.get("backup_file") and Path(info["backup_file"]).is_file():
        cfg.mods_dir.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(f"{target.stem}.undo.{int(time.time() * 1000)}.png")
        shutil.copy2(info["backup_file"], tmp)
        os.replace(tmp, target)
        Path(info["backup_file"]).unlink(missing_ok=True)
    else:
        if target.is_file():
            target.unlink()
    latest_meta.unlink(missing_ok=True)


def undo_last_apply(page_name: str, cfg: StudioConfig, page_names: list[str] | None = None) -> dict[str, Any]:
    pages_to_check = list(dict.fromkeys([Path(p).name for p in (page_names or [page_name]) if p]))
    if not pages_to_check:
        raise ValueError("Invalid page_name")
    for pn in pages_to_check:
        target = (cfg.mods_dir / pn).resolve()
        if not is_inside(target, cfg.mods_dir):
            raise ValueError("Invalid page_name")

    latest_entries: list[tuple[int, str, Path, dict[str, Any]]] = []
    for pn in pages_to_check:
        backup_dir = _backup_dir_for(cfg, pn)
        metas = sorted(backup_dir.glob("*_meta.json")) if backup_dir.is_dir() else []
        if metas:
            lm = metas[-1]
            try:
                ts_val = int(lm.name.split("_", 1)[0])
            except Exception:
                ts_val = int(lm.stat().st_mtime * 1000)
            info = json.loads(lm.read_text(encoding="utf-8"))
            latest_entries.append((ts_val, pn, lm, info))

    if not latest_entries:
        has_active = any((cfg.mods_dir / pn).is_file() for pn in pages_to_check)
        return {
            "ok": False,
            "message": "没有可撤销的历史记录",
            "page_name": pages_to_check[0],
            "page_names": pages_to_check,
            "has_active_mod": has_active,
            "can_undo": False,
        }

    latest_entries.sort(key=lambda item: item[0], reverse=True)
    _, top_pn, top_meta, top_info = latest_entries[0]
    undone_pages: list[str] = []
    batch_id = top_info.get("batch_id")
    batch_pages = [Path(p).name for p in (top_info.get("batch_pages") or []) if p]
    if batch_id and batch_pages:
        for bp in dict.fromkeys(batch_pages):
            bdir = _backup_dir_for(cfg, bp)
            bmetas = sorted(bdir.glob("*_meta.json")) if bdir.is_dir() else []
            if not bmetas:
                continue
            bm = bmetas[-1]
            binfo = json.loads(bm.read_text(encoding="utf-8"))
            if binfo.get("batch_id") == batch_id:
                _restore_backup_entry(bp, bm, cfg)
                undone_pages.append(bp)
    if not undone_pages:
        _restore_backup_entry(top_pn, top_meta, cfg)
        undone_pages.append(top_pn)

    all_scope = list(dict.fromkeys(pages_to_check + undone_pages))
    _MOD_DIFF_CACHE.clear()
    has_active = any((cfg.mods_dir / pn).is_file() for pn in all_scope)
    can_undo = any(
        _backup_dir_for(cfg, pn).is_dir() and any(_backup_dir_for(cfg, pn).glob("*_meta.json"))
        for pn in all_scope
    )
    return {
        "ok": True,
        "page_name": undone_pages[0],
        "page_names": undone_pages,
        "has_active_mod": has_active,
        "can_undo": can_undo,
    }


def _atlas_page_names(atlas_path: Path) -> list[str]:
    names: list[str] = []
    seen: set[str] = set()
    for pg in sat.parse_atlas(atlas_path):
        pn = Path(pg.name).name
        if pn and pn.lower() not in seen:
            seen.add(pn.lower())
            names.append(pn)
    return names


def _collect_atlas_batches_asc(page_names: list[str], cfg: StudioConfig) -> tuple[list[dict[str, Any]], bool]:
    grouped: dict[str, dict[str, Any]] = {}
    history_truncated = False
    floor_ts = 0
    for pn in page_names:
        bdir = _backup_dir_for(cfg, pn)
        if not bdir.is_dir():
            continue
        metas = sorted(bdir.glob("*_meta.json"))
        pn_pruned = (bdir / "_pruned.flag").is_file()
        if pn_pruned:
            history_truncated = True
        pn_oldest_ts: int | None = None
        for mp in metas:
            try:
                info = json.loads(mp.read_text(encoding="utf-8"))
            except Exception:
                continue
            ts_val = info.get("ts_ms")
            if ts_val is None:
                try:
                    ts_val = int(mp.name.split("_", 1)[0])
                except Exception:
                    ts_val = int(mp.stat().st_mtime * 1000)
            ts_ms = int(ts_val)
            if pn_oldest_ts is None or ts_ms < pn_oldest_ts:
                pn_oldest_ts = ts_ms
            bid = str(info.get("batch_id") or "").strip() or f"legacy_{pn}_{mp.stem}"
            bpages = [Path(p).name for p in (info.get("batch_pages") or [pn]) if p]
            entry = grouped.get(bid)
            if entry is None:
                created_at = float(info.get("created_at") or (ts_ms / 1000.0))
                act = str(info.get("action") or "legacy")
                regs = [str(r) for r in (info.get("regions") or []) if r]
                summary = str(info.get("summary") or "").strip()
                if not summary:
                    summary = f"历史修改 · {', '.join(bpages)}"
                grouped[bid] = {
                    "batch_id": bid,
                    "ts_ms": ts_ms,
                    "created_at": created_at,
                    "time_str": time.strftime("%m-%d %H:%M:%S", time.localtime(created_at)),
                    "action": act,
                    "regions": regs,
                    "atlas_name": str(info.get("atlas_name") or ""),
                    "seed": info.get("seed"),
                    "summary": summary,
                    "batch_pages": list(dict.fromkeys(bpages)),
                    "pages": [pn],
                    "_entries": [(pn, mp)],
                }
            else:
                if pn not in entry["pages"]:
                    entry["pages"].append(pn)
                for bp in bpages:
                    if bp not in entry["batch_pages"]:
                        entry["batch_pages"].append(bp)
                entry["_entries"].append((pn, mp))
        if pn_pruned and pn_oldest_ts is not None and pn_oldest_ts > floor_ts:
            floor_ts = pn_oldest_ts
    batches = sorted(grouped.values(), key=lambda d: (d["ts_ms"], d["batch_id"]))
    total = len(batches)
    for idx, b in enumerate(batches):
        b["seq"] = idx + 1
        b["is_current"] = idx == (total - 1)
        b["rollbackable"] = not (history_truncated and b["ts_ms"] < floor_ts)
    return batches, history_truncated


def list_atlas_history(atlas_path: Path, cfg: StudioConfig) -> dict[str, Any]:
    page_names = _atlas_page_names(atlas_path)
    asc_batches, history_truncated = _collect_atlas_batches_asc(page_names, cfg)
    public_batches: list[dict[str, Any]] = []
    for b in asc_batches:
        pub = {k: v for k, v in b.items() if k != "_entries"}
        public_batches.append(pub)
    has_active = any((cfg.mods_dir / pn).is_file() for pn in page_names)
    return {
        "ok": True,
        "atlas_path": str(atlas_path.resolve()),
        "page_names": page_names,
        "has_active_mod": has_active,
        "can_undo": len(public_batches) > 0,
        "history_truncated": history_truncated,
        "total_batches": len(public_batches),
        "current_batch": public_batches[-1] if public_batches else None,
        "batches": list(reversed(public_batches)),
    }


def rollback_atlas_to_batch(atlas_path: Path, target_batch_id: str, cfg: StudioConfig) -> dict[str, Any]:
    page_names = _atlas_page_names(atlas_path)
    asc_batches, history_truncated = _collect_atlas_batches_asc(page_names, cfg)
    if not asc_batches:
        raise ValueError("当前图集暂无可回退的修改历史")

    target_id = str(target_batch_id or "").strip()
    if target_id == "__before_all__":
        if history_truncated:
            raise ValueError("部分贴图页早期备份已超出 20 步保留上限，请改用「一键还原当前图集」恢复官方原图")
        target_idx = -1
    else:
        target_idx = next((i for i, b in enumerate(asc_batches) if b["batch_id"] == target_id), -2)
        if target_idx < 0:
            raise ValueError("指定的历史批次不存在或已被清理")
        if not asc_batches[target_idx].get("rollbackable", True):
            raise ValueError("该批次之后存在超出单页 20 步保留上限的修改记录已被清理，无法完整回退到此批")

    if target_idx == len(asc_batches) - 1:
        res = list_atlas_history(atlas_path, cfg)
        res["undone_count"] = 0
        res["undone_batches"] = []
        res["undone_pages"] = []
        return res

    undone_batches: list[dict[str, Any]] = []
    undone_pages: list[str] = []
    for idx in range(len(asc_batches) - 1, target_idx, -1):
        b = asc_batches[idx]
        for pn, mp in b["_entries"]:
            if not mp.is_file():
                continue
            bdir = _backup_dir_for(cfg, pn)
            latest_metas = sorted(bdir.glob("*_meta.json")) if bdir.is_dir() else []
            if latest_metas and latest_metas[-1].resolve() == mp.resolve():
                _restore_backup_entry(pn, mp, cfg)
                if pn not in undone_pages:
                    undone_pages.append(pn)
        undone_batches.append({k: v for k, v in b.items() if k != "_entries"})

    _MOD_DIFF_CACHE.clear()
    res = list_atlas_history(atlas_path, cfg)
    res["undone_count"] = len(undone_batches)
    res["undone_batches"] = undone_batches
    res["undone_pages"] = undone_pages
    return res


def revert_mod(page_name: str, cfg: StudioConfig, page_names: list[str] | None = None) -> dict[str, Any]:
    pages_to_revert = list(dict.fromkeys([Path(p).name for p in (page_names or [page_name]) if p]))
    if not pages_to_revert:
        raise ValueError("Invalid page_name")
    removed_pages: list[str] = []
    for clean_name in pages_to_revert:
        target = (cfg.mods_dir / clean_name).resolve()
        if not is_inside(target, cfg.mods_dir):
            raise ValueError("Invalid page_name")
        if target.is_file():
            target.unlink()
            removed_pages.append(clean_name)
    _MOD_DIFF_CACHE.clear()
    return {
        "ok": True,
        "page_name": pages_to_revert[0],
        "page_names": pages_to_revert,
        "removed": len(removed_pages) > 0,
        "removed_pages": removed_pages,
        "has_active_mod": False,
    }


def revert_atlases_with_backup(atlas_paths: list[Path], cfg: StudioConfig) -> dict[str, Any]:
    """一键删除指定图集/角色关联的全部 mods 贴图（附带批量备份，可通过撤销恢复）。"""
    page_names: list[str] = []
    seen: set[str] = set()
    for ap in atlas_paths:
        if not ap.is_file():
            continue
        for pg in sat.parse_atlas(ap):
            pn = Path(pg.name).name
            if pn and pn.lower() not in seen:
                seen.add(pn.lower())
                page_names.append(pn)

    if not page_names:
        raise ValueError("未找到指定图集对应的贴图页")

    existing_pages: list[str] = []
    for pn in page_names:
        target = (cfg.mods_dir / pn).resolve()
        if not is_inside(target, cfg.mods_dir):
            raise ValueError("Invalid page_name")
        if target.is_file():
            existing_pages.append(pn)

    if existing_pages:
        ts_ms = _next_backup_ts_ms()
        batch_id = f"b_{ts_ms}_{os.getpid()}"
        batch_pages = existing_pages
        atlas_label = _atlas_stem(atlas_paths[0]) if len(atlas_paths) == 1 else f"{len(atlas_paths)}套图集"
        eff_summary = f"一键还原 · {atlas_label} ({len(existing_pages)} 页)"
        for pn in existing_pages:
            _snapshot_page_backup(
                pn,
                cfg,
                batch_id=batch_id,
                batch_pages=batch_pages,
                action="revert",
                atlas_name=atlas_label,
                summary=eff_summary,
                ts_ms=ts_ms,
            )
            target = (cfg.mods_dir / pn).resolve()
            if target.is_file():
                target.unlink()

    _MOD_DIFF_CACHE.clear()
    for ap in atlas_paths:
        if ap.is_file():
            _clear_part_history_active(ap, cfg, region_name=None)
    can_undo = bool(existing_pages) or any(
        _backup_dir_for(cfg, pn).is_dir() and any(_backup_dir_for(cfg, pn).glob("*_meta.json"))
        for pn in page_names
    )
    return {
        "ok": True,
        "page_name": existing_pages[0] if existing_pages else page_names[0],
        "page_names": page_names,
        "removed": len(existing_pages) > 0,
        "removed_pages": existing_pages,
        "has_active_mod": False,
        "can_undo": can_undo,
    }


def _decode_custom_mask(data_url: str, silhouette_mask_path: Path, size: tuple[int, int], out_path: Path) -> Path:
    if "," in data_url:
        _hdr, b64 = data_url.split(",", 1)
    else:
        b64 = data_url
    raw = base64.b64decode(b64)
    with Image.open(io.BytesIO(raw)) as cm, Image.open(silhouette_mask_path) as sm:
        rgba = cm.convert("RGBA")
        # 浏览器画布绘制白色/不透明红色表示重绘区域；取 alpha 通道或亮度作为掩码
        alpha = rgba.getchannel("A")
        if rgba.size != size:
            alpha = alpha.resize(size, Image.Resampling.BILINEAR)
        sil = sm.convert("L")
        if sil.size != size:
            sil = sil.resize(size, Image.Resampling.NEAREST)

        # 与部件轮廓相交，防止画笔越界涂到外部透明区
        apx = alpha.load()
        spx = sil.load()
        merged = Image.new("L", size, 0)
        mpx = merged.load()
        has_any = False
        for y in range(size[1]):
            for x in range(size[0]):
                val = apx[x, y]
                if val > 8 and spx[x, y] > 0:
                    mpx[x, y] = min(255, val)
                    has_any = True
        if not has_any:
            raise ValueError("画笔选区为空（或涂抹位置完全在部件透明区域外），请重新涂抹或切换为整块重绘")
        merged.save(out_path, "PNG")
    return out_path


def _decode_rgba_data_url(data_url: str, out_path: Path, max_dim: int = 2048) -> Path | None:
    """将前端导出的 RGBA PNG data URL 落盘；若全透明则视作空画布返回 None。"""
    src = (data_url or "").strip()
    if not src:
        return None
    b64 = src.split(",", 1)[1] if "," in src else src
    if len(b64) > 22 * 1024 * 1024:
        raise ValueError("手绘参考数据过大（超过 16MB 限制）")
    raw = base64.b64decode(b64, validate=True)
    if len(raw) > 16 * 1024 * 1024:
        raise ValueError("手绘参考数据过大（超过 16MB 限制）")
    with Image.open(io.BytesIO(raw)) as im:
        rgba = im.convert("RGBA")
        if rgba.getchannel("A").getbbox() is None:
            return None
        w, h = rgba.size
        if max(w, h) > max_dim:
            sc = max_dim / float(max(w, h))
            nw = max(1, int(round(w * sc)))
            nh = max(1, int(round(h * sc)))
            rgba = rgba.resize((nw, nh), Image.Resampling.LANCZOS)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        rgba.save(out_path, "PNG")
    return out_path


def _resolve_sketch_controlnet(requested_name: str, cfg: StudioConfig) -> str:
    models = _scan_models(cfg.comfy_root / "models" / "controlnet", (".safetensors", ".pth"))
    if requested_name and requested_name in models:
        return requested_name
    for kw in ("union", "scribble", "lineart"):
        for m in models:
            if kw in m.lower():
                return m
    if models:
        return models[0]
    raise FileNotFoundError("未找到 ControlNet 模型，无法启用手绘线条参考")


def _prepare_sketch_guidance(
    body: dict[str, Any],
    cfg: StudioConfig,
    runs_dir: Path,
    ts: int,
    cn_name: str | None,
    cn_strength: float,
    cn_end: float,
    use_controlnet: bool,
    keep_files: set[Path],
    skip_line: bool = False,
) -> tuple[Path | None, Path | None, str | None, float, float, str]:
    sketch_paint_url = (body.get("sketch_paint_data_url") or "").strip()
    sketch_line_url = "" if skip_line else (body.get("sketch_line_data_url") or "").strip()
    sketch_guide_mode = (body.get("sketch_guide_mode") or "scribble").strip().lower()
    sketch_strength = max(
        0.1,
        min(
            1.5,
            float(body.get("sketch_strength") if body.get("sketch_strength") is not None else 0.75),
        ),
    )

    sketch_paint_path: Path | None = None
    if sketch_paint_url:
        sketch_paint_path = _decode_rgba_data_url(
            sketch_paint_url, runs_dir / f"sketch_paint_{ts}_{os.getpid()}.png"
        )
        if sketch_paint_path is not None:
            keep_files.add(sketch_paint_path)

    sketch_line_path: Path | None = None
    if sketch_line_url:
        sketch_line_path = _decode_rgba_data_url(
            sketch_line_url, runs_dir / f"sketch_line_{ts}_{os.getpid()}.png"
        )
        if sketch_line_path is not None:
            keep_files.add(sketch_line_path)

    cn_union_type = "canny/lineart/anime_lineart/mlsd"
    if sketch_line_path is not None:
        req_cn = str(body.get("controlnet_name") or "").strip() if use_controlnet else ""
        cn_name = _resolve_sketch_controlnet(req_cn, cfg)
        cn_strength = sketch_strength
        cn_end = cn_end if use_controlnet else 0.85
        cn_union_type = (
            "canny/lineart/anime_lineart/mlsd"
            if sketch_guide_mode == "lineart"
            else "hed/pidi/scribble/ted"
        )
    return sketch_paint_path, sketch_line_path, cn_name, cn_strength, cn_end, cn_union_type


DEFAULT_NEGATIVE_PROMPT = (
    "worst quality, low quality, blurry, watermark, text, monochrome, greyscale, artifacts, jpeg artifacts"
)


def _detect_fooocus_inpaint_files(cfg: StudioConfig) -> tuple[str | None, str | None]:
    inpaint_dir = cfg.comfy_root / "models" / "inpaint"
    if not inpaint_dir.is_dir():
        return None, None
    pths = _scan_models(inpaint_dir, (".pth",))
    patches = _scan_models(inpaint_dir, (".patch",))
    head = "fooocus_inpaint_head.pth" if "fooocus_inpaint_head.pth" in pths else next(
        (p for p in pths if "head" in p.lower()), None
    )
    patch = "inpaint_v26.fooocus.patch" if "inpaint_v26.fooocus.patch" in patches else next(
        (p for p in patches if "fooocus" in p.lower()), None
    )
    if head and patch:
        return head, patch
    return None, None


def _build_negative_prompt(body: dict[str, Any], allow_online: bool) -> tuple[str, bool]:
    neg_raw = (body.get("negative") or "").strip() or DEFAULT_NEGATIVE_PROMPT
    excl_raw = (body.get("exclude_prompt") or "").strip()
    tr_neg = translate_prompt_to_english(neg_raw, allow_online=allow_online)
    parts = [tr_neg["translated"] or neg_raw]
    used_tr = bool(tr_neg.get("used_translation"))
    if excl_raw:
        tr_excl = translate_prompt_to_english(excl_raw, allow_online=allow_online)
        excl_en = tr_excl["translated"] or excl_raw
        if excl_en:
            parts.append(excl_en)
        used_tr = used_tr or bool(tr_excl.get("used_translation"))
    return ", ".join(p.strip(" ,") for p in parts if p and p.strip(" ,")), used_tr


def _detect_qwen21_assets(cfg: StudioConfig) -> dict[str, Any]:
    models_root = cfg.comfy_root / "models"
    raw_dm = _scan_models(models_root / "diffusion_models", (".safetensors", ".gguf"))
    text_encoders = _scan_models(models_root / "text_encoders", (".safetensors", ".gguf"))
    vaes = _scan_models(models_root / "vae", (".safetensors", ".pt"))
    loras = _scan_models(models_root / "loras", (".safetensors", ".pt"))

    def _dm_rank(name: str) -> tuple[int, str]:
        low = name.lower()
        if "step90000" in low or "omni" in low:
            return (0, low)
        if "noctqa" in low or "noct" in low:
            return (1, low)
        if "qwen" in low:
            return (2, low)
        return (3, low)

    dm_models = sorted(raw_dm, key=_dm_rank)

    clip = next((x for x in text_encoders if x.lower() == sat.DEFAULT_QWEN21_CLIP.lower()), None)
    if not clip:
        clip = next((x for x in text_encoders if "qwen" in x.lower()), "")

    vae = next((x for x in vaes if x.lower() == sat.DEFAULT_QWEN21_VAE.lower()), None)
    if not vae:
        vae = next((x for x in vaes if "qwen_image_2.1_vae" in x.lower()), None)
    if not vae:
        vae = next((x for x in vaes if "qwen" in x.lower()), "")

    turbo_lora = next((x for x in loras if x.lower() == sat.DEFAULT_QWEN21_TURBO_LORA.lower()), None)
    if not turbo_lora:
        turbo_lora = next((x for x in loras if "omni-turbo" in x.lower() or ("qwen" in x.lower() and "turbo" in x.lower())), "")

    ready = bool(dm_models and clip and vae)
    return {
        "ready": ready,
        "models": dm_models,
        "default_model": dm_models[0] if dm_models else "",
        "clip": clip or "",
        "vae": vae or "",
        "turbo_lora": turbo_lora or "",
        "text_encoders": text_encoders,
        "vaes": vaes,
    }


def _read_refine_base_engine(refine_base_p: Path | None) -> str | None:
    if refine_base_p is None:
        return None
    sc_path = refine_base_p.with_suffix(".json")
    if not sc_path.is_file():
        return None
    try:
        eng = str(json.loads(sc_path.read_text(encoding="utf-8")).get("engine") or "").strip().lower()
        return eng or None
    except Exception:
        return None


def _switch_comfy_engine_if_needed(
    target_engine: str,
    cfg: StudioConfig,
    last_engine_ref: dict[str, str | None],
    refine_base_engine: str | None = None,
) -> bool:
    prev = last_engine_ref.get("engine")
    should_free = (
        (prev is not None and prev != target_engine)
        or (prev is None and bool(refine_base_engine) and refine_base_engine != target_engine)
    )
    freed = False
    if should_free:
        sat.free_comfyui_memory(cfg.comfyui_url)
        freed = True
    last_engine_ref["engine"] = target_engine
    return freed


def _resolve_qwen21_generation_params(
    body: dict[str, Any],
    prompt_raw: str,
    cfg: StudioConfig,
    has_cross_ref: bool = False,
) -> dict[str, Any]:
    assets = _detect_qwen21_assets(cfg)
    if not assets["models"]:
        raise FileNotFoundError("未检测到 Qwen-Image-2.1 主模型（请将模型放入 models/diffusion_models/）")
    if not assets["clip"]:
        raise FileNotFoundError("未检测到 Qwen3-VL 文本编码器（请放入 models/text_encoders/）")
    if not assets["vae"]:
        raise FileNotFoundError("未检测到 Qwen-Image-2.1 VAE（请放入 models/vae/）")

    req_model = str(body.get("qwen_model") or "").strip()
    qwen_model = req_model if req_model else str(assets["default_model"])
    if qwen_model not in assets["models"]:
        raise FileNotFoundError(f"未找到指定的 Qwen-Image-2.1 模型：{qwen_model}")

    is_noctqa = "noct" in qwen_model.lower()
    base_prompt = (prompt_raw or "").strip()
    if has_cross_ref and not re.search(r"(<image2>|图\s*2|picture\s*2)", base_prompt, re.IGNORECASE):
        if re.search(r"[\u4e00-\u9fff]", base_prompt):
            final_prompt = (
                f"请严格参考图2(<image2>)中该部位的外观、肤色、光影和形态细节，对图1(<image1>)执行修改：{base_prompt}"
                "；保持图1(<image1>)原有的动作姿态、角度、水滴阴影及周边衔接，使修改结果与图2尽可能接近"
            )
        else:
            final_prompt = (
                f"Closely match the appearance, skin tone, shading, and anatomical details of <image2> "
                f"while editing <image1>: {base_prompt}; preserve <image1>'s pose, perspective, overlays, "
                "and seamless borders with surrounding areas"
            )
    else:
        final_prompt = base_prompt
    anime_prefix = bool(body.get("qwen_anime_prefix")) if "qwen_anime_prefix" in body else is_noctqa
    if anime_prefix and not any(k in final_prompt.lower() for k in ("anime", "二次元", "动漫", "插画")):
        final_prompt = f"An anime illustration, {final_prompt}"

    use_turbo = bool(body.get("qwen_use_turbo", False)) and bool(assets.get("turbo_lora"))
    if use_turbo:
        lora_name: str | None = assets["turbo_lora"]
        steps = max(4, min(20, int(body.get("qwen_steps") or 8)))
        cfg_val = 1.0
        use_flux_sampling = True
    elif is_noctqa:
        lora_name = None
        steps = max(8, min(60, int(body.get("qwen_steps") or 25)))
        cfg_val = float(body.get("qwen_cfg") if body.get("qwen_cfg") is not None else 3.0)
        use_flux_sampling = False
    else:
        lora_name = None
        steps = max(8, min(60, int(body.get("qwen_steps") or 28)))
        cfg_val = float(body.get("qwen_cfg") if body.get("qwen_cfg") is not None else 4.5)
        use_flux_sampling = True

    exclude_raw = (body.get("exclude_prompt") or "").strip()
    neg_raw = str((body.get("qwen_negative") if "qwen_negative" in body else body.get("negative")) or "").strip()
    if cfg_val <= 1.0:
        if exclude_raw:
            if re.search(r"[\u4e00-\u9fff]", final_prompt + exclude_raw):
                final_prompt = f"{final_prompt}，完全去除且不要保留：{exclude_raw}"
            else:
                final_prompt = f"{final_prompt}, completely remove and do not include: {exclude_raw}"
        negative = ""
    else:
        parts = [p for p in (neg_raw, exclude_raw) if p]
        merged_neg = ", ".join(parts)
        negative = merged_neg if merged_neg.strip() else " "

    return {
        "prompt_text": final_prompt,
        "negative_text": negative,
        "qwen_model": qwen_model,
        "qwen_clip": assets["clip"],
        "qwen_vae": assets["vae"],
        "lora_name": lora_name,
        "lora_strength": 1.0,
        "steps": steps,
        "cfg": cfg_val,
        "sampler": "euler",
        "scheduler": "simple",
        "use_flux_sampling": use_flux_sampling,
        "use_turbo": use_turbo,
        "is_noctqa": is_noctqa,
    }


def _prepare_generation_params(
    body: dict[str, Any],
    prompt_raw: str,
    cfg: StudioConfig,
    default_erode: int,
    default_feather: int,
) -> dict[str, Any]:
    engine = str(body.get("engine") or "sdxl").strip().lower()
    if engine not in ("sdxl", "qwen21"):
        raise ValueError(f"不支持的生成引擎：{engine}")

    batch_count = max(1, min(MAX_BATCH_COUNT, int(body.get("batch_count") or 4)))
    color_match = bool(body.get("color_match", True))
    has_cross_ref = bool(str(body.get("ref_image_path") or "").strip())
    erode_px = int(body.get("erode_px") if body.get("erode_px") is not None else default_erode)
    feather_px = int(body.get("feather_px") if body.get("feather_px") is not None else default_feather)
    base_seed = int(body.get("seed") if body.get("seed") is not None else -1)
    if base_seed < 0:
        base_seed = random.randint(1, 2_000_000_000)

    if engine == "qwen21":
        try:
            qp = _resolve_qwen21_generation_params(body, prompt_raw, cfg, has_cross_ref=has_cross_ref)
        except FileNotFoundError as exc:
            raise ValueError(str(exc)) from exc
        return {
            "engine": "qwen21",
            "final_prompt": qp["prompt_text"],
            "prompt_en": qp["prompt_text"],
            "negative": qp["negative_text"],
            "used_translation": False,
            "used_neg_translation": False,
            "color_match": color_match,
            "fooocus_head": None,
            "fooocus_patch": None,
            "batch_count": batch_count,
            "denoise": 1.0,
            "steps": qp["steps"],
            "cfg_scale": qp["cfg"],
            "sampler": qp["sampler"],
            "scheduler": qp["scheduler"],
            "erode_px": erode_px,
            "feather_px": feather_px,
            "base_seed": base_seed,
            "checkpoint": sat.DEFAULT_CHECKPOINT,
            "lora_name": qp["lora_name"],
            "lora_strength": qp["lora_strength"],
            "use_controlnet": False,
            "cn_name": None,
            "cn_strength": 0.0,
            "cn_end": 0.0,
            "use_ipadapter": False,
            "ip_model": None,
            "cv_model": sat.DEFAULT_CLIP_VISION,
            "ip_weight": 0.0,
            "qwen_model": qp["qwen_model"],
            "qwen_clip": qp["qwen_clip"],
            "qwen_vae": qp["qwen_vae"],
            "qwen_use_flux_sampling": qp["use_flux_sampling"],
            "model_name": qp["qwen_model"],
        }

    allow_online_translate = bool(body.get("allow_online_translate", True))
    tr = translate_prompt_to_english(prompt_raw, allow_online=allow_online_translate)
    prompt_en = tr["translated"] or prompt_raw
    auto_tags = body.get("auto_quality_tags", True)
    if auto_tags and "masterpiece" not in prompt_en.lower() and "best quality" not in prompt_en.lower():
        final_prompt = f"masterpiece, best quality, anime coloring, soft shading, {prompt_en}"
    else:
        final_prompt = prompt_en

    negative, used_neg_translation = _build_negative_prompt(body, allow_online_translate)
    use_fooocus_inpaint = bool(body.get("use_fooocus_inpaint", True))
    fooocus_head, fooocus_patch = (
        _detect_fooocus_inpaint_files(cfg) if use_fooocus_inpaint else (None, None)
    )
    denoise = float(body.get("denoise") if body.get("denoise") is not None else 0.68)
    steps = int(body.get("steps") or 24)
    cfg_scale = float(body.get("cfg") if body.get("cfg") is not None else 5.5)
    sampler = str(body.get("sampler") or "dpmpp_2m")
    scheduler = str(body.get("scheduler") or "karras")
    checkpoint = str(body.get("checkpoint") or sat.DEFAULT_CHECKPOINT)
    lora_name = str(body.get("lora_name") or "").strip() or None
    lora_strength = float(body.get("lora_strength") if body.get("lora_strength") is not None else 0.8)

    use_controlnet = bool(body.get("use_controlnet", False))
    cn_name = (
        str(body.get("controlnet_name") or "controlnet-union-sdxl-promax.safetensors")
        if use_controlnet
        else None
    )
    cn_strength = float(body.get("controlnet_strength") if body.get("controlnet_strength") is not None else 0.65)
    cn_end = float(body.get("controlnet_end") if body.get("controlnet_end") is not None else 0.80)

    explicit_ipadapter = bool(body.get("use_ipadapter", False))
    use_ipadapter = explicit_ipadapter or has_cross_ref
    ip_model = (
        str(body.get("ipadapter_model") or "ip-adapter-plus_sdxl_vit-h.safetensors")
        if use_ipadapter
        else None
    )
    cv_model = str(body.get("clip_vision_model") or "CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors")
    ip_weight = float(body.get("ipadapter_weight") if body.get("ipadapter_weight") is not None else 0.55)
    if has_cross_ref and not explicit_ipadapter:
        ip_weight = max(ip_weight, 0.65)

    return {
        "engine": "sdxl",
        "final_prompt": final_prompt,
        "prompt_en": prompt_en,
        "negative": negative,
        "used_translation": bool(tr.get("used_translation")) or used_neg_translation,
        "used_neg_translation": used_neg_translation,
        "color_match": color_match,
        "fooocus_head": fooocus_head,
        "fooocus_patch": fooocus_patch,
        "batch_count": batch_count,
        "denoise": denoise,
        "steps": steps,
        "cfg_scale": cfg_scale,
        "sampler": sampler,
        "scheduler": scheduler,
        "erode_px": erode_px,
        "feather_px": feather_px,
        "base_seed": base_seed,
        "checkpoint": checkpoint,
        "lora_name": lora_name,
        "lora_strength": lora_strength,
        "use_controlnet": use_controlnet,
        "cn_name": cn_name,
        "cn_strength": cn_strength,
        "cn_end": cn_end,
        "use_ipadapter": use_ipadapter,
        "ip_model": ip_model,
        "cv_model": cv_model,
        "ip_weight": ip_weight,
        "qwen_model": "",
        "qwen_clip": "",
        "qwen_vae": "",
        "qwen_use_flux_sampling": True,
        "model_name": checkpoint,
    }


class _GenValidationError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = int(status_code)
        self.message = str(message)


def _cleanup_files_quiet(paths: set[Path]) -> None:
    for p in paths:
        try:
            if p.is_file():
                p.unlink()
        except OSError:
            pass


def _read_run_sidecar_mask(run_png: Path | None, cfg: StudioConfig) -> Path | None:
    if run_png is None:
        return None
    sc_path = run_png.with_suffix(".json")
    if not sc_path.is_file():
        return None
    try:
        sc = json.loads(sc_path.read_text(encoding="utf-8"))
        mk_str = str(sc.get("mask_path") or "").strip() if isinstance(sc, dict) else ""
        if mk_str and is_inside(mk_str, cfg.work_dir):
            mk_p = Path(mk_str).resolve()
            if mk_p.is_file():
                return mk_p
    except Exception:
        pass
    return None


def _resolve_cross_ref_image(raw_path: str, cfg: StudioConfig) -> Path | None:
    src = str(raw_path or "").strip()
    if not src:
        return None
    if not is_allowed_path(src, cfg):
        raise _GenValidationError(403, "Invalid ref_image_path")
    rp = Path(src).resolve()
    if not rp.is_file():
        raise _GenValidationError(404, "参考图文件不存在")
    return rp


def _is_active_mod_base_image(base_p: Path | None) -> bool:
    if base_p is None:
        return False
    sc_path = base_p.with_suffix(".json")
    if not sc_path.is_file():
        return False
    try:
        sc = json.loads(sc_path.read_text(encoding="utf-8"))
        return isinstance(sc, dict) and str(sc.get("source") or "").strip().lower() == "active_mod"
    except Exception:
        return False


def _validate_and_prepare_single_gen(body: dict[str, Any], cfg: StudioConfig) -> dict[str, Any]:
    meta_str = body.get("meta_path") or ""
    if not meta_str or not is_inside(meta_str, cfg.work_dir):
        raise _GenValidationError(403, "Invalid meta_path")
    meta_path = Path(meta_str).resolve()
    if not meta_path.is_file():
        raise _GenValidationError(404, "meta_path not found")

    prompt_raw = (body.get("prompt") or "").strip()
    if not prompt_raw:
        raise _GenValidationError(400, "请先输入想要修改的提示词")

    try:
        gp = _prepare_generation_params(body, prompt_raw, cfg, default_erode=2, default_feather=2)
    except ValueError as exc:
        raise _GenValidationError(400, str(exc)) from exc

    cross_ref_p = _resolve_cross_ref_image(str(body.get("ref_image_path") or "").strip(), cfg)

    use_ipadapter = gp["use_ipadapter"]
    ip_ref_meta = (body.get("ipadapter_ref_meta") or "").strip()
    ip_ref_file = (body.get("ipadapter_ref_file") or "").strip()
    ip_ref_mode = (body.get("ipadapter_ref_mode") or "").strip().lower()
    ip_ref_path: str | None = None
    if use_ipadapter and ip_ref_meta:
        if not is_allowed_path(ip_ref_meta, cfg):
            raise _GenValidationError(403, "Invalid ipadapter_ref_meta")
        ref_m = json.loads(Path(ip_ref_meta).read_text(encoding="utf-8"))
        ip_ref_path = ref_m["image_file"]
    elif use_ipadapter and ip_ref_file:
        if not is_allowed_path(ip_ref_file, cfg):
            raise _GenValidationError(403, "Invalid ipadapter_ref_file")
        ip_ref_path = str(Path(ip_ref_file).resolve())

    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    anim = (body.get("anim") or "").strip()
    use_mods_context = bool(body.get("use_mods_context", True))
    use_composite_context = bool(body.get("use_composite_context", True))
    raw_staged = body.get("staged_items") if isinstance(body.get("staged_items"), list) else None

    staged_resolved: list[dict[str, Any]] = []
    if raw_staged and meta.get("atlas_path"):
        try:
            st_info = _resolve_staged_preview_items(
                raw_staged,
                cfg,
                expected_atlas=Path(meta["atlas_path"]),
                exclude_regions={str(meta.get("region_name") or "").strip().lower()},
                ignore_missing=True,
            )
            staged_resolved = st_info["items"]
        except PermissionError as exc:
            raise _GenValidationError(403, str(exc)) from exc
        except ValueError as exc:
            raise _GenValidationError(400, str(exc)) from exc

    context_bg_path: Path | None = None
    if use_composite_context and meta.get("atlas_path") and meta.get("region_name"):
        try:
            context_bg_path = build_region_context_bg(
                Path(meta["atlas_path"]),
                str(meta["region_name"]),
                cfg,
                anim=anim,
                use_mods=use_mods_context,
                staged_items=raw_staged,
            )
        except PermissionError as exc:
            raise _GenValidationError(403, str(exc)) from exc
        except ValueError as exc:
            raise _GenValidationError(400, str(exc)) from exc

    if use_ipadapter and ip_ref_mode != "self" and not ip_ref_path and meta.get("atlas_path"):
        if staged_resolved:
            try:
                filtered_raw = [
                    {
                        "edited_path": str(it["edited_path"]),
                        "meta_path": str(it["meta_path"]) if it["meta_path"] is not None else "",
                        "box_meta_path": str(it["box_meta_path"]) if it["box_meta_path"] is not None else "",
                        "mask_path": str(it["mask_path"]) if it["mask_path"] is not None else "",
                    }
                    for it in staged_resolved
                ]
                prev_res = render_candidates_composite_preview(
                    filtered_raw, cfg=cfg, anim=anim, use_mods=use_mods_context
                )
                if prev_res.get("preview_path"):
                    ip_ref_path = prev_res["preview_path"]
            except Exception:
                pass
        if not ip_ref_path:
            try:
                prev_info = get_atlas_preview_and_layout(
                    Path(meta["atlas_path"]), cfg, anim=anim, use_mods=use_mods_context
                )
                if prev_info.get("has_preview") and prev_info.get("preview_path"):
                    ip_ref_path = prev_info["preview_path"]
            except Exception:
                pass

    if cross_ref_p is not None and gp["engine"] == "sdxl":
        ip_ref_path = str(cross_ref_p)

    runs_dir = meta_path.parent / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    base_image_raw = (body.get("base_image_path") or "").strip()
    if not base_image_raw and bool(body.get("use_mod_base", False)) and meta.get("atlas_path") and meta.get("region_name"):
        try:
            prep_mod = prepare_region_workspace(
                Path(meta["atlas_path"]), str(meta["region_name"]), cfg, use_mods=True
            )
            if prep_mod.get("using_mod_base") and prep_mod.get("mod_image_path"):
                base_image_raw = str(prep_mod["mod_image_path"])
        except Exception:
            pass
    try:
        refine_base_p, refine_prev_mask = _resolve_refine_base_image(
            base_image_raw, "meta_path", meta_path, cfg
        )
    except PermissionError as exc:
        raise _GenValidationError(403, str(exc)) from exc
    except (FileNotFoundError, ValueError) as exc:
        raise _GenValidationError(400, str(exc)) from exc

    used_mod_base = _is_active_mod_base_image(refine_base_p)

    return {
        "mode": "single",
        "body": body,
        "prompt_raw": prompt_raw,
        "meta_path": meta_path,
        "meta": meta,
        "gp": gp,
        "ip_ref_path": ip_ref_path,
        "cross_ref_p": cross_ref_p,
        "context_bg_path": context_bg_path,
        "runs_dir": runs_dir,
        "refine_base_p": refine_base_p,
        "refine_prev_mask": refine_prev_mask,
        "used_mod_base": used_mod_base,
        "expand_to_polygon": bool(body.get("expand_to_polygon", False)),
        "custom_mask_url": body.get("custom_mask_data_url") or "",
    }


def _execute_single_gen_ctx(
    ctx: dict[str, Any],
    cfg: StudioConfig,
    gen_lock: threading.Lock,
    last_engine_ref: dict[str, str | None],
    on_candidate: Callable[[dict[str, Any], int], None] | None = None,
    cancel_event: threading.Event | None = None,
    on_prompt_queued: Callable[[str], None] | None = None,
    on_switched: Callable[[bool], None] | None = None,
) -> dict[str, Any]:
    body = ctx["body"]
    gp = ctx["gp"]
    meta_path: Path = ctx["meta_path"]
    meta: dict[str, Any] = ctx["meta"]
    runs_dir: Path = ctx["runs_dir"]
    refine_base_p: Path | None = ctx["refine_base_p"]
    refine_prev_mask: Path | None = ctx["refine_prev_mask"]
    context_bg_path: Path | None = ctx["context_bg_path"]
    ip_ref_path: str | None = ctx["ip_ref_path"]
    cross_ref_p: Path | None = ctx.get("cross_ref_p")
    expand_to_polygon: bool = ctx["expand_to_polygon"]
    custom_mask_url: str = ctx["custom_mask_url"]

    engine = gp["engine"]
    final_prompt = gp["final_prompt"]
    prompt_en = gp["prompt_en"]
    negative = gp["negative"]
    used_neg_translation = gp["used_neg_translation"]
    color_match = gp["color_match"]
    fooocus_head = gp["fooocus_head"]
    fooocus_patch = gp["fooocus_patch"]
    batch_count = gp["batch_count"]
    denoise = gp["denoise"]
    steps = gp["steps"]
    cfg_scale = gp["cfg_scale"]
    sampler = gp["sampler"]
    scheduler = gp["scheduler"]
    erode_px = gp["erode_px"]
    feather_px = gp["feather_px"]
    base_seed = gp["base_seed"]
    checkpoint = gp["checkpoint"]
    lora_name = gp["lora_name"]
    lora_strength = gp["lora_strength"]
    use_controlnet = gp["use_controlnet"]
    cn_name = gp["cn_name"]
    cn_strength = gp["cn_strength"]
    cn_end = gp["cn_end"]
    ip_model = gp["ip_model"]
    cv_model = gp["cv_model"]
    ip_weight = gp["ip_weight"]

    candidates: list[dict[str, Any]] = []
    t0 = time.monotonic()
    freed_before_switch = False
    cancelled = False
    sketch_paint_path: Path | None = None
    sketch_line_path: Path | None = None
    temp_created_files: set[Path] = set()

    cross_ref_mask_p = _read_run_sidecar_mask(cross_ref_p, cfg)
    pinned_refs = _pin_run_files(
        [
            refine_base_p,
            refine_base_p.with_suffix(".json") if refine_base_p else None,
            refine_prev_mask,
            cross_ref_p,
            cross_ref_p.with_suffix(".json") if cross_ref_p else None,
            cross_ref_mask_p,
        ]
    )
    try:
        if cancel_event is not None and cancel_event.is_set():
            cancelled = True
        else:
            with gen_lock:
                if cancel_event is not None and cancel_event.is_set():
                    cancelled = True
                else:
                    freed_before_switch = _switch_comfy_engine_if_needed(
                        engine,
                        cfg,
                        last_engine_ref,
                        refine_base_engine=_read_refine_base_engine(refine_base_p),
                    )
                    if on_switched is not None:
                        on_switched(freed_before_switch)

                    ts = int(time.time() * 1000)
                    clip_silhouette_path = Path(meta["mask_file"])
                    poly_mask_path: Path | None = None
                    if expand_to_polygon:
                        poly_img = sat._resolve_pack_boundary_mask(meta, int(meta["w"]), int(meta["h"]))
                        if poly_img is not None:
                            poly_mask_path = runs_dir / f"poly_mask_{ts}_{os.getpid()}.png"
                            poly_img.save(poly_mask_path, "PNG")
                            temp_created_files.add(poly_mask_path)
                            clip_silhouette_path = poly_mask_path

                    mask_path: Path | None = poly_mask_path
                    if custom_mask_url:
                        cm_out = runs_dir / f"mask_{ts}_{os.getpid()}.png"
                        mask_path = _decode_custom_mask(
                            custom_mask_url,
                            clip_silhouette_path,
                            (int(meta["w"]), int(meta["h"])),
                            cm_out,
                        )
                        temp_created_files.add(mask_path)
                    elif mask_path is None and refine_base_p is not None and refine_prev_mask is not None:
                        mask_path = refine_prev_mask

                    apply_mask_path: Path | None = mask_path
                    if refine_base_p is not None and mask_path is not None:
                        prev_union_src = refine_prev_mask if (refine_prev_mask and refine_prev_mask.is_file()) else Path(meta["mask_file"])
                        if prev_union_src.is_file() and prev_union_src.resolve() != mask_path.resolve():
                            try:
                                with Image.open(mask_path) as cur_m_im, Image.open(prev_union_src) as prev_m_im:
                                    cur_l = cur_m_im.convert("L")
                                    prev_l = prev_m_im.convert("L")
                                    if prev_l.size != cur_l.size:
                                        prev_l = prev_l.resize(cur_l.size, Image.Resampling.BILINEAR)
                                    merged_m_out = runs_dir / f"mask_{ts}_{os.getpid()}_merged.png"
                                    ImageChops.lighter(cur_l, prev_l).save(merged_m_out, "PNG")
                                    apply_mask_path = merged_m_out
                                    temp_created_files.add(merged_m_out)
                            except Exception:
                                pass

                    if apply_mask_path is not None and not is_inside(apply_mask_path, runs_dir) and apply_mask_path.is_file():
                        snap_mask = runs_dir / f"mask_{ts}_{os.getpid()}_base.png"
                        shutil.copy2(apply_mask_path, snap_mask)
                        apply_mask_path = snap_mask
                        temp_created_files.add(snap_mask)

                    keep_files: set[Path] = set()
                    if mask_path is not None:
                        keep_files.add(mask_path)
                    if apply_mask_path is not None:
                        keep_files.add(apply_mask_path)
                    if poly_mask_path is not None:
                        keep_files.add(poly_mask_path)
                    if refine_base_p is not None:
                        keep_files.add(refine_base_p)
                        keep_files.add(refine_base_p.with_suffix(".json"))
                    if refine_prev_mask is not None:
                        keep_files.add(refine_prev_mask)

                    before_sk = set(keep_files)
                    (
                        sketch_paint_path,
                        sketch_line_path,
                        eff_cn_name,
                        eff_cn_strength,
                        eff_cn_end,
                        eff_cn_union_type,
                    ) = _prepare_sketch_guidance(
                        body=body,
                        cfg=cfg,
                        runs_dir=runs_dir,
                        ts=ts,
                        cn_name=cn_name,
                        cn_strength=cn_strength,
                        cn_end=cn_end,
                        use_controlnet=use_controlnet,
                        keep_files=keep_files,
                        skip_line=(engine == "qwen21"),
                    )
                    temp_created_files.update(keep_files - before_sk)
                    pinned_refs.extend(_pin_run_files(list(temp_created_files)))

                    try:
                        for i in range(batch_count):
                            if cancel_event is not None and cancel_event.is_set():
                                cancelled = True
                                break
                            seed_i = base_seed + i
                            out_png = runs_dir / f"run_{ts}_{i + 1}_s{seed_i}.png"
                            sat.inpaint_region(
                                meta_path=meta_path,
                                prompt_text=final_prompt,
                                negative_text=negative,
                                out_path=out_png,
                                mask_path=mask_path,
                                checkpoint=checkpoint,
                                denoise=denoise,
                                steps=steps,
                                cfg=cfg_scale,
                                sampler_name=sampler,
                                scheduler=scheduler,
                                seed=seed_i,
                                comfyui_url=cfg.comfyui_url,
                                erode_px=erode_px,
                                feather_px=feather_px,
                                lora_name=lora_name,
                                lora_strength=lora_strength,
                                controlnet_name=eff_cn_name,
                                controlnet_strength=eff_cn_strength,
                                controlnet_end=eff_cn_end,
                                ipadapter_name=ip_model,
                                clip_vision_name=cv_model,
                                ipadapter_weight=ip_weight,
                                ipadapter_ref_path=ip_ref_path,
                                context_bg_path=context_bg_path,
                                expand_to_polygon=expand_to_polygon,
                                sketch_paint_path=sketch_paint_path,
                                sketch_line_path=sketch_line_path,
                                controlnet_union_type=eff_cn_union_type,
                                color_match=color_match,
                                fooocus_head_name=fooocus_head,
                                fooocus_patch_name=fooocus_patch,
                                base_image_path=refine_base_p,
                                engine=engine,
                                qwen_model=gp["qwen_model"] or None,
                                qwen_clip=gp["qwen_clip"] or None,
                                qwen_vae=gp["qwen_vae"] or None,
                                qwen_use_flux_sampling=gp["qwen_use_flux_sampling"],
                                cancel_event=cancel_event,
                                on_prompt_queued=on_prompt_queued,
                                qwen_ref_path=cross_ref_p,
                            )
                            sidecar_json = out_png.with_suffix(".json")
                            sidecar_json.write_text(
                                json.dumps(
                                    {
                                        "meta_path": str(meta_path),
                                        "mask_path": str(apply_mask_path.resolve()) if apply_mask_path else None,
                                        "seed": seed_i,
                                        "engine": engine,
                                        "model_name": gp["model_name"],
                                        "prompt": ctx["prompt_raw"][:160],
                                    },
                                    ensure_ascii=False,
                                ),
                                encoding="utf-8",
                            )
                            keep_files.add(out_png)
                            keep_files.add(sidecar_json)
                            cand_obj = {
                                "path": str(out_png.resolve()),
                                "url": _file_url(out_png),
                                "name": out_png.name,
                                "seed": seed_i,
                                "meta_path": str(meta_path),
                                "mask_path": str(apply_mask_path.resolve()) if apply_mask_path else None,
                                "engine": engine,
                                "model_name": gp["model_name"],
                                "pinned": False,
                                "pinned_at": None,
                            }
                            candidates.append(cand_obj)
                            if on_candidate is not None:
                                on_candidate(cand_obj, i + 1)
                    except sat.GenerationCancelled:
                        cancelled = True
                        sat.wait_comfyui_idle(cfg.comfyui_url, timeout_sec=3.0)

                    if candidates:
                        _prune_runs_dir(runs_dir, keep_files)
                    elif cancelled:
                        # 一张都没生成就停止时保留原有旧批次候选，只清本次临时掩码/草图文件
                        _cleanup_files_quiet(temp_created_files)
    finally:
        _unpin_run_files(pinned_refs)

    return {
        "ok": True,
        "cancelled": cancelled,
        "elapsed_sec": round(time.monotonic() - t0, 2),
        "engine": engine,
        "used_qwen21": engine == "qwen21",
        "freed_before_switch": freed_before_switch,
        "qwen_model": gp["qwen_model"],
        "used_prompt": final_prompt,
        "translated_prompt": prompt_en,
        "used_translation": gp["used_translation"],
        "translated_negative": negative if used_neg_translation else "",
        "used_context": context_bg_path is not None,
        "used_sketch_paint": sketch_paint_path is not None,
        "used_sketch_line": sketch_line_path is not None,
        "used_color_match": color_match,
        "used_fooocus_inpaint": bool(fooocus_head and fooocus_patch),
        "used_mod_base": bool(ctx.get("used_mod_base")),
        "used_refine_base": bool(refine_base_p is not None and not ctx.get("used_mod_base")),
        "used_cross_ref": cross_ref_p is not None,
        "candidates": candidates,
    }


def _validate_and_prepare_box_gen(body: dict[str, Any], cfg: StudioConfig) -> dict[str, Any]:
    bmeta_str = body.get("box_meta_path") or ""
    if not bmeta_str or not is_inside(bmeta_str, cfg.work_dir):
        raise _GenValidationError(403, "Invalid box_meta_path")
    bmeta_path = Path(bmeta_str).resolve()
    if not bmeta_path.is_file():
        raise _GenValidationError(404, "box_meta_path not found")
    prompt_raw = (body.get("prompt") or "").strip()
    if not prompt_raw:
        raise _GenValidationError(400, "请先输入想要修改的提示词")

    try:
        gp = _prepare_generation_params(body, prompt_raw, cfg, default_erode=1, default_feather=3)
    except ValueError as exc:
        raise _GenValidationError(400, str(exc)) from exc

    cross_ref_p = _resolve_cross_ref_image(str(body.get("ref_image_path") or "").strip(), cfg)

    use_ipadapter = gp["use_ipadapter"]
    ip_ref_meta = (body.get("ipadapter_ref_meta") or "").strip()
    ip_ref_file = (body.get("ipadapter_ref_file") or "").strip()
    ip_ref_mode = (body.get("ipadapter_ref_mode") or "").strip().lower()
    bmeta = json.loads(bmeta_path.read_text(encoding="utf-8"))
    ref_crop_file = str(bmeta.get("ref_crop_file") or "").strip()
    ref_image_file = str(bmeta.get("ref_image_file") or "").strip()
    raw_staged = body.get("staged_items") if isinstance(body.get("staged_items"), list) else None
    staged_box_resolved: list[dict[str, Any]] = []
    if raw_staged and bmeta.get("atlas_path"):
        try:
            box_ex_regs = {
                str(r).strip().lower()
                for r in (bmeta.get("editable_regions") or bmeta.get("regions") or [])
                if str(r).strip()
            }
            st_info = _resolve_staged_preview_items(
                raw_staged,
                cfg,
                expected_atlas=Path(bmeta["atlas_path"]),
                exclude_regions=box_ex_regs,
                ignore_missing=True,
            )
            staged_box_resolved = st_info["items"]
        except PermissionError as exc:
            raise _GenValidationError(403, str(exc)) from exc
        except ValueError as exc:
            raise _GenValidationError(400, str(exc)) from exc

    ip_ref_path: str | None = None
    if use_ipadapter and ip_ref_meta:
        if not is_allowed_path(ip_ref_meta, cfg):
            raise _GenValidationError(403, "Invalid ipadapter_ref_meta")
        ref_m = json.loads(Path(ip_ref_meta).read_text(encoding="utf-8"))
        ip_ref_path = ref_m["image_file"]
    elif use_ipadapter and ip_ref_file:
        if not is_allowed_path(ip_ref_file, cfg):
            raise _GenValidationError(403, "Invalid ipadapter_ref_file")
        ip_ref_path = str(Path(ip_ref_file).resolve())
    elif use_ipadapter and ip_ref_mode == "box_ref" and ref_crop_file and Path(ref_crop_file).is_file():
        ip_ref_path = ref_crop_file
    elif use_ipadapter and ip_ref_mode == "" and ref_crop_file and Path(ref_crop_file).is_file():
        ip_ref_path = ref_crop_file
    elif use_ipadapter and ip_ref_mode != "self" and bmeta.get("atlas_path"):
        if staged_box_resolved:
            try:
                filtered_raw = [
                    {
                        "edited_path": str(it["edited_path"]),
                        "meta_path": str(it["meta_path"]) if it["meta_path"] is not None else "",
                        "box_meta_path": str(it["box_meta_path"]) if it["box_meta_path"] is not None else "",
                        "mask_path": str(it["mask_path"]) if it["mask_path"] is not None else "",
                    }
                    for it in staged_box_resolved
                ]
                prev_res = render_candidates_composite_preview(
                    filtered_raw,
                    cfg=cfg,
                    anim=str(bmeta.get("anim") or ""),
                    use_mods=bool(bmeta.get("use_mods", True)),
                )
                if prev_res.get("preview_path"):
                    ip_ref_path = prev_res["preview_path"]
            except Exception:
                pass
        if not ip_ref_path:
            try:
                prev_info = get_atlas_preview_and_layout(
                    Path(bmeta["atlas_path"]),
                    cfg,
                    anim=str(bmeta.get("anim") or ""),
                    use_mods=bool(bmeta.get("use_mods", True)),
                )
                if prev_info.get("has_preview") and prev_info.get("preview_path"):
                    ip_ref_path = prev_info["preview_path"]
            except Exception:
                pass

    if cross_ref_p is not None and gp["engine"] == "sdxl":
        ip_ref_path = str(cross_ref_p)

    runs_dir = bmeta_path.parent / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    base_image_raw = (body.get("base_image_path") or "").strip()
    try:
        refine_base_p, refine_prev_mask = _resolve_refine_base_image(
            base_image_raw, "box_meta_path", bmeta_path, cfg
        )
    except PermissionError as exc:
        raise _GenValidationError(403, str(exc)) from exc
    except (FileNotFoundError, ValueError) as exc:
        raise _GenValidationError(400, str(exc)) from exc

    return {
        "mode": "box",
        "body": body,
        "prompt_raw": prompt_raw,
        "bmeta_path": bmeta_path,
        "bmeta": bmeta,
        "gp": gp,
        "ip_ref_path": ip_ref_path,
        "cross_ref_p": cross_ref_p,
        "ref_image_file": ref_image_file,
        "runs_dir": runs_dir,
        "refine_base_p": refine_base_p,
        "refine_prev_mask": refine_prev_mask,
    }


def _execute_box_gen_ctx(
    ctx: dict[str, Any],
    cfg: StudioConfig,
    gen_lock: threading.Lock,
    last_engine_ref: dict[str, str | None],
    on_candidate: Callable[[dict[str, Any], int], None] | None = None,
    cancel_event: threading.Event | None = None,
    on_prompt_queued: Callable[[str], None] | None = None,
    on_switched: Callable[[bool], None] | None = None,
) -> dict[str, Any]:
    body = ctx["body"]
    gp = ctx["gp"]
    bmeta_path: Path = ctx["bmeta_path"]
    bmeta: dict[str, Any] = ctx["bmeta"]
    runs_dir: Path = ctx["runs_dir"]
    refine_base_p: Path | None = ctx["refine_base_p"]
    refine_prev_mask: Path | None = ctx["refine_prev_mask"]
    ip_ref_path: str | None = ctx["ip_ref_path"]
    cross_ref_p: Path | None = ctx.get("cross_ref_p")
    ref_image_file: str = ctx["ref_image_file"]

    engine = gp["engine"]
    final_prompt = gp["final_prompt"]
    prompt_en = gp["prompt_en"]
    negative = gp["negative"]
    used_neg_translation = gp["used_neg_translation"]
    color_match = gp["color_match"]
    fooocus_head = gp["fooocus_head"]
    fooocus_patch = gp["fooocus_patch"]
    batch_count = gp["batch_count"]
    denoise = gp["denoise"]
    steps = gp["steps"]
    cfg_scale = gp["cfg_scale"]
    sampler = gp["sampler"]
    scheduler = gp["scheduler"]
    erode_px = gp["erode_px"]
    feather_px = gp["feather_px"]
    base_seed = gp["base_seed"]
    checkpoint = gp["checkpoint"]
    lora_name = gp["lora_name"]
    lora_strength = gp["lora_strength"]
    use_controlnet = gp["use_controlnet"]
    cn_name = gp["cn_name"]
    cn_strength = gp["cn_strength"]
    cn_end = gp["cn_end"]
    ip_model = gp["ip_model"]
    cv_model = gp["cv_model"]
    ip_weight = gp["ip_weight"]

    candidates: list[dict[str, Any]] = []
    t0 = time.monotonic()
    freed_before_switch = False
    cancelled = False
    sketch_paint_path: Path | None = None
    sketch_line_path: Path | None = None
    temp_created_files: set[Path] = set()

    cross_ref_mask_c = _read_run_sidecar_mask(cross_ref_p, cfg)
    pinned_refs_c = _pin_run_files(
        [
            refine_base_p,
            refine_base_p.with_suffix(".json") if refine_base_p else None,
            refine_prev_mask,
            cross_ref_p,
            cross_ref_p.with_suffix(".json") if cross_ref_p else None,
            cross_ref_mask_c,
        ]
    )
    try:
        if cancel_event is not None and cancel_event.is_set():
            cancelled = True
        else:
            with gen_lock:
                if cancel_event is not None and cancel_event.is_set():
                    cancelled = True
                else:
                    freed_before_switch = _switch_comfy_engine_if_needed(
                        engine,
                        cfg,
                        last_engine_ref,
                        refine_base_engine=_read_refine_base_engine(refine_base_p),
                    )
                    if on_switched is not None:
                        on_switched(freed_before_switch)

                    ts = int(time.time() * 1000)
                    feathered_mask = runs_dir / f"mask_{ts}_{os.getpid()}.png"
                    temp_created_files.add(feathered_mask)
                    keep_files_c: set[Path] = {feathered_mask}
                    if refine_base_p is not None:
                        keep_files_c.add(refine_base_p)
                        keep_files_c.add(refine_base_p.with_suffix(".json"))
                    if refine_prev_mask is not None:
                        keep_files_c.add(refine_prev_mask)
                    before_sk = set(keep_files_c)
                    (
                        sketch_paint_path,
                        sketch_line_path,
                        eff_cn_name,
                        eff_cn_strength,
                        eff_cn_end,
                        eff_cn_union_type,
                    ) = _prepare_sketch_guidance(
                        body=body,
                        cfg=cfg,
                        runs_dir=runs_dir,
                        ts=ts,
                        cn_name=cn_name,
                        cn_strength=cn_strength,
                        cn_end=cn_end,
                        use_controlnet=use_controlnet,
                        keep_files=keep_files_c,
                        skip_line=(engine == "qwen21"),
                    )
                    temp_created_files.update(keep_files_c - before_sk)
                    pinned_refs_c.extend(_pin_run_files(list(temp_created_files)))

                    try:
                        for i in range(batch_count):
                            if cancel_event is not None and cancel_event.is_set():
                                cancelled = True
                                break
                            seed_i = base_seed + i
                            out_png = runs_dir / f"run_{ts}_{i + 1}_s{seed_i}.png"
                            sat.inpaint_canvas_image(
                                src_img_path=str(refine_base_p) if refine_base_p is not None else bmeta["image_file"],
                                mask_img_path=bmeta["mask_file"],
                                prompt_text=final_prompt,
                                negative_text=negative,
                                out_path=out_png,
                                out_mask_path=feathered_mask if i == 0 else None,
                                checkpoint=checkpoint,
                                denoise=denoise,
                                steps=steps,
                                cfg=cfg_scale,
                                sampler_name=sampler,
                                scheduler=scheduler,
                                seed=seed_i,
                                comfyui_url=cfg.comfyui_url,
                                erode_px=erode_px,
                                feather_px=feather_px,
                                lora_name=lora_name,
                                lora_strength=lora_strength,
                                controlnet_name=eff_cn_name,
                                controlnet_strength=eff_cn_strength,
                                controlnet_end=eff_cn_end,
                                ipadapter_name=ip_model,
                                clip_vision_name=cv_model,
                                ipadapter_weight=ip_weight,
                                ipadapter_ref_path=ip_ref_path,
                                sketch_paint_path=sketch_paint_path,
                                sketch_line_path=sketch_line_path,
                                controlnet_union_type=eff_cn_union_type,
                                color_match=color_match,
                                color_match_ref_path=ref_image_file if (ref_image_file and Path(ref_image_file).is_file()) else None,
                                fooocus_head_name=fooocus_head,
                                fooocus_patch_name=fooocus_patch,
                                engine=engine,
                                qwen_model=gp["qwen_model"] or None,
                                qwen_clip=gp["qwen_clip"] or None,
                                qwen_vae=gp["qwen_vae"] or None,
                                qwen_use_flux_sampling=gp["qwen_use_flux_sampling"],
                                cancel_event=cancel_event,
                                on_prompt_queued=on_prompt_queued,
                                qwen_ref_path=cross_ref_p,
                            )
                            if i == 0 and refine_prev_mask is not None and feathered_mask.is_file():
                                try:
                                    with Image.open(feathered_mask) as fm_im, Image.open(refine_prev_mask) as pm_im:
                                        fm_l = fm_im.convert("L")
                                        pm_l = pm_im.convert("L")
                                        if pm_l.size != fm_l.size:
                                            pm_l = pm_l.resize(fm_l.size, Image.Resampling.BILINEAR)
                                        ImageChops.lighter(fm_l, pm_l).save(feathered_mask, "PNG")
                                except Exception:
                                    pass
                            box_editable_regs = [
                                str(r) for r in (bmeta.get("editable_regions") or bmeta.get("regions") or []) if str(r).strip()
                            ]
                            box_ref_regs = [
                                str(r) for r in (bmeta.get("reference_regions") or bmeta.get("ref_regions") or []) if str(r).strip()
                            ]
                            sidecar_json = out_png.with_suffix(".json")
                            sidecar_json.write_text(
                                json.dumps(
                                    {
                                        "box_meta_path": str(bmeta_path),
                                        "mask_path": str(feathered_mask.resolve()),
                                        "seed": seed_i,
                                        "engine": engine,
                                        "model_name": gp["model_name"],
                                        "prompt": ctx["prompt_raw"][:160],
                                        "editable_regions": box_editable_regs,
                                        "reference_regions": box_ref_regs,
                                    },
                                    ensure_ascii=False,
                                ),
                                encoding="utf-8",
                            )
                            keep_files_c.add(out_png)
                            keep_files_c.add(sidecar_json)
                            cand_obj = {
                                "path": str(out_png.resolve()),
                                "url": _file_url(out_png),
                                "name": out_png.name,
                                "seed": seed_i,
                                "box_meta_path": str(bmeta_path),
                                "mask_path": str(feathered_mask.resolve()),
                                "engine": engine,
                                "model_name": gp["model_name"],
                                "editable_regions": box_editable_regs,
                                "reference_regions": box_ref_regs,
                                "pinned": False,
                                "pinned_at": None,
                            }
                            candidates.append(cand_obj)
                            if on_candidate is not None:
                                on_candidate(cand_obj, i + 1)
                    except sat.GenerationCancelled:
                        cancelled = True
                        sat.wait_comfyui_idle(cfg.comfyui_url, timeout_sec=3.0)

                    if candidates:
                        _prune_runs_dir(runs_dir, keep_files_c)
                    elif cancelled:
                        _cleanup_files_quiet(temp_created_files)
    finally:
        _unpin_run_files(pinned_refs_c)

    return {
        "ok": True,
        "cancelled": cancelled,
        "elapsed_sec": round(time.monotonic() - t0, 2),
        "engine": engine,
        "used_qwen21": engine == "qwen21",
        "freed_before_switch": freed_before_switch,
        "qwen_model": gp["qwen_model"],
        "used_prompt": final_prompt,
        "translated_prompt": prompt_en,
        "used_translation": gp["used_translation"],
        "translated_negative": negative if used_neg_translation else "",
        "used_context": True,
        "used_sketch_paint": sketch_paint_path is not None,
        "used_sketch_line": sketch_line_path is not None,
        "used_color_match": color_match,
        "used_fooocus_inpaint": bool(fooocus_head and fooocus_patch),
        "used_refine_base": refine_base_p is not None,
        "used_cross_ref": cross_ref_p is not None,
        "candidates": candidates,
    }


def make_handler(cfg: StudioConfig, gen_lock: threading.Lock, mod_lock: threading.Lock):
    last_engine_ref: dict[str, str | None] = {"engine": None}
    jobs_lock = threading.Lock()
    jobs: dict[str, dict[str, Any]] = {}
    active_job_ref: dict[str, str | None] = {"id": None}

    def _job_snapshot(job: dict[str, Any]) -> dict[str, Any]:
        started = float(job.get("started_at") or time.monotonic())
        finished = job.get("finished_at")
        elapsed = round((float(finished) if finished is not None else time.monotonic()) - started, 2)
        return {
            "ok": True,
            "job_id": job["job_id"],
            "mode": job["mode"],
            "target_meta_path": job.get("target_meta_path", ""),
            "status": job["status"],
            "completed": len(job["candidates"]),
            "total": job["total"],
            "elapsed_sec": elapsed,
            "engine": job["engine"],
            "used_qwen21": job["engine"] == "qwen21",
            "freed_before_switch": bool(job.get("freed_before_switch")),
            "qwen_model": job.get("qwen_model", ""),
            "used_prompt": job.get("used_prompt", ""),
            "translated_prompt": job.get("translated_prompt", ""),
            "used_translation": bool(job.get("used_translation")),
            "translated_negative": job.get("translated_negative", ""),
            "used_context": bool(job.get("used_context")),
            "used_sketch_paint": bool(job.get("used_sketch_paint")),
            "used_sketch_line": bool(job.get("used_sketch_line")),
            "used_color_match": bool(job.get("used_color_match")),
            "used_fooocus_inpaint": bool(job.get("used_fooocus_inpaint")),
            "used_mod_base": bool(job.get("used_mod_base")),
            "used_refine_base": bool(job.get("used_refine_base")),
            "used_cross_ref": bool(job.get("used_cross_ref")),
            "candidates": [dict(c) for c in job["candidates"]],
            "error": job.get("error", ""),
        }

    def _run_async_job(job_id: str, ctx: dict[str, Any]) -> None:
        with jobs_lock:
            job = jobs.get(job_id)
            if not job:
                return
            cancel_ev: threading.Event = job["_cancel_event"]

        def on_cand(cand: dict[str, Any], _idx: int) -> None:
            with jobs_lock:
                j = jobs.get(job_id)
                if j is not None:
                    j["candidates"].append(cand)

        def on_prompt_q(pid: str) -> None:
            with jobs_lock:
                j = jobs.get(job_id)
                if j is not None:
                    j["_active_prompt_id"] = pid

        def on_switched(freed: bool) -> None:
            with jobs_lock:
                j = jobs.get(job_id)
                if j is not None:
                    j["freed_before_switch"] = bool(freed)

        try:
            runner = _execute_box_gen_ctx if ctx["mode"] == "box" else _execute_single_gen_ctx
            res = runner(
                ctx,
                cfg,
                gen_lock,
                last_engine_ref,
                on_candidate=on_cand,
                cancel_event=cancel_ev,
                on_prompt_queued=on_prompt_q,
                on_switched=on_switched,
            )
            with jobs_lock:
                j = jobs.get(job_id)
                if j is not None:
                    j["used_sketch_paint"] = bool(res.get("used_sketch_paint"))
                    j["used_sketch_line"] = bool(res.get("used_sketch_line"))
                    j["freed_before_switch"] = bool(res.get("freed_before_switch"))
                    j["status"] = "cancelled" if (res.get("cancelled") or cancel_ev.is_set()) else "done"
                    j["finished_at"] = time.monotonic()
                    j["_active_prompt_id"] = None
                    if active_job_ref.get("id") == job_id:
                        active_job_ref["id"] = None
        except Exception as exc:
            with jobs_lock:
                j = jobs.get(job_id)
                if j is not None:
                    if cancel_ev.is_set():
                        j["status"] = "cancelled"
                    else:
                        j["status"] = "error"
                        j["error"] = str(exc)
                    j["finished_at"] = time.monotonic()
                    j["_active_prompt_id"] = None
                    if active_job_ref.get("id") == job_id:
                        active_job_ref["id"] = None

    class StudioHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send_bytes(self, code: int, body: bytes, content_type: str, extra_headers: dict[str, str] | None = None) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _send_json(self, code: int, obj: Any) -> None:
            raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self._send_bytes(code, raw, "application/json; charset=utf-8", {"Cache-Control": "no-store"})

        def _read_json(self) -> dict[str, Any]:
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0:
                return {}
            if n > 32 * 1024 * 1024:
                raise ValueError("Request body too large")
            raw = self.rfile.read(n)
            return json.loads(raw.decode("utf-8"))

        def do_GET(self) -> None:
            parsed = urllib.parse.urlsplit(self.path)
            qs = urllib.parse.parse_qs(parsed.query)
            try:
                if parsed.path in ("/", "/index.html"):
                    html = cfg.ui_html_path.read_bytes()
                    self._send_bytes(200, html, "text/html; charset=utf-8")
                    return

                if parsed.path == "/api/status":
                    models_root = cfg.comfy_root / "models"
                    checkpoints = _scan_models(models_root / "checkpoints", (".safetensors", ".ckpt"))
                    loras = _scan_models(models_root / "loras", (".safetensors", ".pt"))
                    controlnets = _scan_models(models_root / "controlnet", (".safetensors", ".pth"))
                    ipadapters = _scan_models(models_root / "ipadapter", (".safetensors", ".bin"))
                    clip_visions = _scan_models(models_root / "clip_vision", (".safetensors", ".bin"))
                    qwen_assets = _detect_qwen21_assets(cfg)
                    comfy = _probe_comfyui(cfg.comfyui_url)
                    fooocus_head, fooocus_patch = _detect_fooocus_inpaint_files(cfg)
                    cat_file = cfg.dumped_root / "catalog.json"
                    cat_summary = {}
                    if cat_file.is_file():
                        cat_summary = json.loads(cat_file.read_text(encoding="utf-8")).get("summary", {})
                    self._send_json(
                        200,
                        {
                            "comfyui": comfy,
                            "comfyui_url": cfg.comfyui_url,
                            "models": {
                                "checkpoints": checkpoints,
                                "loras": loras,
                                "controlnet": controlnets,
                                "ipadapter": ipadapters,
                                "clip_vision": clip_visions,
                                "diffusion_models": qwen_assets["models"],
                                "text_encoders": qwen_assets["text_encoders"],
                                "vae": qwen_assets["vaes"],
                            },
                            "qwen21": {
                                "ready": qwen_assets["ready"],
                                "models": qwen_assets["models"],
                                "default_model": qwen_assets["default_model"],
                                "clip": qwen_assets["clip"],
                                "vae": qwen_assets["vae"],
                                "turbo_lora": qwen_assets["turbo_lora"],
                            },
                            "fooocus_inpaint": {
                                "ready": bool(fooocus_head and fooocus_patch),
                                "head": fooocus_head,
                                "patch": fooocus_patch,
                            },
                            "catalog_summary": cat_summary,
                            "active_mods": sorted(_active_mod_names(cfg.mods_dir)),
                        },
                    )
                    return

                if parsed.path == "/api/catalog":
                    q = (qs.get("q") or [""])[0]
                    self._send_json(200, load_merged_catalog(cfg, query=q))
                    return

                if parsed.path == "/api/atlas/regions":
                    atlas_str = (qs.get("atlas") or [""])[0]
                    q = (qs.get("q") or [""])[0]
                    if not atlas_str or not is_allowed_path(atlas_str, cfg):
                        self._send_json(403, {"error": "Invalid or disallowed atlas path"})
                        return
                    ap = Path(atlas_str).resolve()
                    if not ap.is_file():
                        self._send_json(404, {"error": "Atlas file not found"})
                        return
                    regs = list_atlas_regions(ap, cfg, query=q)
                    self._send_json(
                        200,
                        {
                            "regions": regs,
                            "modified_count": sum(1 for r in regs if r.get("is_modified")),
                        },
                    )
                    return

                if parsed.path == "/api/atlas/history":
                    atlas_str = (qs.get("atlas") or [""])[0]
                    if not atlas_str or not is_allowed_path(atlas_str, cfg):
                        self._send_json(403, {"error": "Invalid or disallowed atlas path"})
                        return
                    ap = Path(atlas_str).resolve()
                    if not ap.is_file():
                        self._send_json(404, {"error": "Atlas file not found"})
                        return
                    self._send_json(200, list_atlas_history(ap, cfg))
                    return

                if parsed.path == "/api/atlas/part_history":
                    atlas_str = (qs.get("atlas") or [""])[0]
                    region = (qs.get("region") or [""])[0]
                    if not atlas_str or not is_allowed_path(atlas_str, cfg):
                        self._send_json(403, {"error": "Invalid or disallowed atlas path"})
                        return
                    ap = Path(atlas_str).resolve()
                    if not ap.is_file():
                        self._send_json(404, {"error": "Atlas file not found"})
                        return
                    self._send_json(200, list_applied_part_history(ap, cfg, region=region))
                    return

                if parsed.path == "/api/atlas/ref_candidates":
                    atlas_str = (qs.get("atlas") or [""])[0]
                    if not atlas_str or not is_allowed_path(atlas_str, cfg):
                        self._send_json(403, {"error": "Invalid or disallowed atlas path"})
                        return
                    ap = Path(atlas_str).resolve()
                    if not ap.is_file():
                        self._send_json(404, {"error": "Atlas file not found"})
                        return
                    self._send_json(200, list_atlas_reference_candidates(ap, cfg))
                    return

                if parsed.path == "/api/project":
                    self._send_json(200, load_studio_project(cfg))
                    return

                if parsed.path == "/api/generate/job":
                    jid = (qs.get("id") or [""])[0].strip()
                    with jobs_lock:
                        if not jid:
                            cur_id = active_job_ref.get("id")
                            if not cur_id or cur_id not in jobs:
                                self._send_json(200, {"ok": True, "active": False})
                                return
                            snap = _job_snapshot(jobs[cur_id])
                            snap["active"] = snap["status"] in ("running", "cancelling")
                            self._send_json(200, snap)
                            return
                        job = jobs.get(jid)
                        if job is None:
                            self._send_json(404, {"error": "Job not found"})
                            return
                        snap = _job_snapshot(job)
                        snap["active"] = snap["status"] in ("running", "cancelling")
                    self._send_json(200, snap)
                    return

                if parsed.path == "/api/atlas/layout":
                    atlas_str = (qs.get("atlas") or [""])[0]
                    anim = (qs.get("anim") or [""])[0]
                    use_mods = (qs.get("use_mods") or ["0"])[0] in ("1", "true", "yes")
                    if not atlas_str or not is_allowed_path(atlas_str, cfg):
                        self._send_json(403, {"error": "Invalid or disallowed atlas path"})
                        return
                    ap = Path(atlas_str).resolve()
                    if not ap.is_file():
                        self._send_json(404, {"error": "Atlas file not found"})
                        return
                    self._send_json(200, get_atlas_preview_and_layout(ap, cfg, anim=anim, use_mods=use_mods))
                    return

                if parsed.path == "/api/atlas/preview":
                    atlas_str = (qs.get("atlas") or [""])[0]
                    anim = (qs.get("anim") or [""])[0]
                    use_mods = (qs.get("use_mods") or ["0"])[0] in ("1", "true", "yes")
                    if not atlas_str or not is_allowed_path(atlas_str, cfg):
                        self._send_json(403, {"error": "Invalid or disallowed atlas path"})
                        return
                    ap = Path(atlas_str).resolve()
                    if not ap.is_file():
                        self._send_json(404, {"error": "Atlas file not found"})
                        return
                    info = get_atlas_preview_and_layout(ap, cfg, anim=anim, use_mods=use_mods)
                    if not info.get("has_preview") or not Path(info["preview_path"]).is_file():
                        self._send_json(404, {"error": "Preview not available"})
                        return
                    hdr = {"Cache-Control": "no-store" if use_mods else "public, max-age=3600"}
                    self._send_bytes(200, Path(info["preview_path"]).read_bytes(), "image/png", hdr)
                    return

                if parsed.path == "/api/region/context":
                    atlas_str = (qs.get("atlas") or [""])[0]
                    region = (qs.get("region") or [""])[0]
                    anim = (qs.get("anim") or [""])[0]
                    use_mods = (qs.get("use_mods") or ["1"])[0] in ("1", "true", "yes")
                    if not atlas_str or not region or not is_allowed_path(atlas_str, cfg):
                        self._send_json(403, {"error": "Invalid or disallowed atlas path"})
                        return
                    ap = Path(atlas_str).resolve()
                    ctx_png = build_region_context_bg(ap, region, cfg, anim=anim, use_mods=use_mods)
                    self._send_json(
                        200,
                        {
                            "has_context": ctx_png is not None,
                            "context_url": _file_url(ctx_png) if ctx_png else "",
                        },
                    )
                    return

                if parsed.path == "/api/thumb":
                    atlas_str = (qs.get("atlas") or [""])[0]
                    region = (qs.get("region") or [""])[0]
                    if not atlas_str or not region or not is_allowed_path(atlas_str, cfg):
                        self._send_json(403, {"error": "Disallowed path"})
                        return
                    thumb = get_or_build_thumbnail(Path(atlas_str).resolve(), region, cfg)
                    self._send_bytes(
                        200,
                        thumb.read_bytes(),
                        "image/png",
                        {"Cache-Control": "public, max-age=86400"},
                    )
                    return

                if parsed.path == "/api/file":
                    fpath = (qs.get("path") or [""])[0]
                    if not fpath or not is_allowed_path(fpath, cfg):
                        self._send_json(403, {"error": "Disallowed file path"})
                        return
                    rp = Path(fpath).resolve()
                    if not rp.is_file():
                        self._send_json(404, {"error": "File not found"})
                        return
                    ctype = mimetypes.guess_type(rp.name)[0] or "application/octet-stream"
                    self._send_bytes(200, rp.read_bytes(), ctype, {"Cache-Control": "no-store"})
                    return

                self._send_json(404, {"error": "Not found"})
            except Exception as e:
                self._send_json(500, {"error": str(e)})

        def do_POST(self) -> None:
            parsed = urllib.parse.urlsplit(self.path)
            try:
                body = self._read_json()
                if parsed.path == "/api/comfyui/start":
                    st = _probe_comfyui(cfg.comfyui_url)
                    if st.get("online"):
                        self._send_json(200, {"ok": True, "already_running": True, "comfyui": st})
                        return
                    comfy_py = cfg.comfy_root.parent / "python_embeded" / "python.exe"
                    comfy_main = cfg.comfy_root / "main.py"
                    if not comfy_py.is_file() or not comfy_main.is_file():
                        self._send_json(404, {"error": "ComfyUI portable executable not found"})
                        return
                    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                    subprocess.Popen(
                        [
                            str(comfy_py),
                            "-s",
                            str(comfy_main),
                            "--windows-standalone-build",
                            "--listen",
                            "127.0.0.1",
                            "--port",
                            "8188",
                            "--disable-auto-launch",
                        ],
                        cwd=str(cfg.comfy_root.parent),
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        creationflags=flags,
                    )
                    self._send_json(200, {"ok": True, "started": True})
                    return

                if parsed.path == "/api/comfyui/free":
                    if not gen_lock.acquire(blocking=False):
                        self._send_json(409, {"error": "当前正在生成候选图，请稍后再释放显存"})
                        return
                    try:
                        freed = sat.free_comfyui_memory(cfg.comfyui_url)
                        last_engine_ref["engine"] = None
                    finally:
                        gen_lock.release()
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "freed": freed,
                            "comfyui": _probe_comfyui(cfg.comfyui_url),
                        },
                    )
                    return

                if parsed.path == "/api/translate":
                    prompt_raw = (body.get("prompt") or "").strip()
                    allow_online = bool(body.get("allow_online", False))
                    self._send_json(200, translate_prompt_to_english(prompt_raw, allow_online=allow_online))
                    return

                if parsed.path == "/api/region/prepare":
                    atlas_str = body.get("atlas") or ""
                    region = body.get("region") or ""
                    if not atlas_str or not region or not is_allowed_path(atlas_str, cfg):
                        self._send_json(403, {"error": "Invalid or disallowed atlas path"})
                        return
                    info = prepare_region_workspace(
                        Path(atlas_str).resolve(),
                        region,
                        cfg,
                        use_mods=bool(body.get("use_mods", True)),
                    )
                    self._send_json(200, info)
                    return

                if parsed.path == "/api/project":
                    try:
                        res = save_studio_project(body, cfg)
                    except ValueError as ve:
                        self._send_json(400, {"error": str(ve)})
                        return
                    self._send_json(200, res)
                    return

                if parsed.path == "/api/region/transfer_base":
                    meta_str = str(body.get("meta_path") or "").strip()
                    ref_str = str(body.get("ref_image_path") or "").strip()
                    if not meta_str or not ref_str:
                        self._send_json(400, {"error": "Missing meta_path or ref_image_path"})
                        return
                    try:
                        res = transfer_reference_as_refine_base(Path(meta_str), Path(ref_str), cfg)
                    except PermissionError as pe:
                        self._send_json(403, {"error": str(pe)})
                        return
                    except FileNotFoundError as fe:
                        self._send_json(404, {"error": str(fe)})
                        return
                    except ValueError as ve:
                        self._send_json(400, {"error": str(ve)})
                        return
                    self._send_json(200, res)
                    return

                if parsed.path == "/api/ref/upload":
                    data_url = str(body.get("data_url") or "")
                    filename = str(body.get("filename") or "local_ref.png")
                    try:
                        res = save_uploaded_reference_image(data_url, filename, cfg)
                    except ValueError as ve:
                        self._send_json(400, {"error": str(ve)})
                        return
                    self._send_json(200, res)
                    return

                if parsed.path == "/api/generate":
                    try:
                        ctx = _validate_and_prepare_single_gen(body, cfg)
                    except _GenValidationError as gve:
                        self._send_json(gve.status_code, {"error": gve.message})
                        return
                    res = _execute_single_gen_ctx(ctx, cfg, gen_lock, last_engine_ref)
                    self._send_json(200, res)
                    return

                if parsed.path == "/api/generate/job":
                    is_box = bool((body.get("box_meta_path") or "").strip())
                    try:
                        ctx = _validate_and_prepare_box_gen(body, cfg) if is_box else _validate_and_prepare_single_gen(body, cfg)
                    except _GenValidationError as gve:
                        self._send_json(gve.status_code, {"error": gve.message})
                        return

                    gp = ctx["gp"]
                    job_id = f"job_{int(time.time() * 1000)}_{uuid.uuid4().hex[:6]}"
                    cancel_ev = threading.Event()
                    job_obj: dict[str, Any] = {
                        "job_id": job_id,
                        "mode": ctx["mode"],
                        "target_meta_path": str(ctx["bmeta_path"] if is_box else ctx["meta_path"]),
                        "status": "running",
                        "total": int(gp["batch_count"]),
                        "started_at": time.monotonic(),
                        "finished_at": None,
                        "engine": gp["engine"],
                        "qwen_model": gp["qwen_model"],
                        "used_prompt": gp["final_prompt"],
                        "translated_prompt": gp["prompt_en"],
                        "used_translation": gp["used_translation"],
                        "translated_negative": gp["negative"] if gp["used_neg_translation"] else "",
                        "used_context": True if is_box else (ctx.get("context_bg_path") is not None),
                        "used_sketch_paint": False,
                        "used_sketch_line": False,
                        "used_color_match": gp["color_match"],
                        "used_fooocus_inpaint": bool(gp["fooocus_head"] and gp["fooocus_patch"]),
                        "used_mod_base": bool(ctx.get("used_mod_base")),
                        "used_refine_base": (ctx.get("refine_base_p") is not None) if is_box else bool(ctx.get("refine_base_p") is not None and not ctx.get("used_mod_base")),
                        "used_cross_ref": ctx.get("cross_ref_p") is not None,
                        "freed_before_switch": False,
                        "candidates": [],
                        "error": "",
                        "_cancel_event": cancel_ev,
                        "_active_prompt_id": None,
                    }
                    with jobs_lock:
                        cur_id = active_job_ref.get("id")
                        cur_job = jobs.get(cur_id) if cur_id else None
                        if cur_job is not None and cur_job["status"] in ("running", "cancelling"):
                            self._send_json(409, {"error": "当前已有正在运行的生成任务，请等待完成或先点击停止"})
                            return
                        jobs[job_id] = job_obj
                        active_job_ref["id"] = job_id
                        # 仅保留最近 32 条已完成任务记录
                        if len(jobs) > 32:
                            finished_ids = [
                                k for k, v in jobs.items() if k != job_id and v["status"] not in ("running", "cancelling")
                            ]
                            for old_id in finished_ids[:-24]:
                                jobs.pop(old_id, None)
                        snap = _job_snapshot(job_obj)

                    t = threading.Thread(target=_run_async_job, args=(job_id, ctx), daemon=True)
                    t.start()
                    self._send_json(200, snap)
                    return

                if parsed.path == "/api/generate/cancel":
                    req_jid = str(body.get("job_id") or "").strip()
                    prompt_to_interrupt: str | None = None
                    with jobs_lock:
                        target_id = req_jid or (active_job_ref.get("id") or "")
                        job = jobs.get(target_id) if target_id else None
                        if job is None:
                            self._send_json(200, {"ok": True, "no_active_job": True})
                            return
                        job["_cancel_event"].set()
                        if job["status"] == "running":
                            job["status"] = "cancelling"
                        prompt_to_interrupt = job.get("_active_prompt_id")
                        snap = _job_snapshot(job)
                    int_res = sat.interrupt_comfyui(cfg.comfyui_url, prompt_id=prompt_to_interrupt)
                    snap["interrupt_result"] = int_res
                    self._send_json(200, snap)
                    return

                if parsed.path == "/api/apply":
                    meta_str = body.get("meta_path") or ""
                    edited_str = body.get("edited_path") or ""
                    mask_str = body.get("mask_path") or ""
                    source_history_id = str(body.get("source_history_id") or "").strip() or None
                    if not meta_str or not edited_str or not is_inside(meta_str, cfg.work_dir) or not is_allowed_path(edited_str, cfg):
                        self._send_json(403, {"error": "Disallowed path"})
                        return
                    explicit_mask: Path | None = None
                    if mask_str:
                        if not is_inside(mask_str, cfg.work_dir):
                            self._send_json(403, {"error": "Disallowed mask_path"})
                            return
                        explicit_mask = Path(mask_str).resolve()
                    with mod_lock:
                        res = apply_mod_with_backup(
                            Path(meta_str).resolve(),
                            Path(edited_str).resolve(),
                            cfg,
                            mask_path=explicit_mask,
                            source_history_id=source_history_id,
                        )
                    self._send_json(200, res)
                    return

                if parsed.path == "/api/candidate/preview":
                    anim_str = (body.get("anim") or "").strip()
                    use_mods_flag = bool(body.get("use_mods", True))
                    if "items" in body:
                        raw_items = body.get("items")
                        if not isinstance(raw_items, list) or not raw_items:
                            self._send_json(400, {"error": "items must be a non-empty list"})
                            return
                        if len(raw_items) > 24:
                            self._send_json(400, {"error": "Too many items (max 24)"})
                            return
                        parsed_items: list[dict[str, Any]] = []
                        for item in raw_items:
                            if not isinstance(item, dict):
                                self._send_json(400, {"error": "Each preview item must be an object"})
                                return
                            ed_s = item.get("edited_path") or ""
                            m_s = item.get("meta_path") or ""
                            bm_s = item.get("box_meta_path") or ""
                            mk_s = item.get("mask_path") or ""
                            if not ed_s or not is_allowed_path(ed_s, cfg):
                                self._send_json(403, {"error": "Disallowed edited_path"})
                                return
                            if bm_s:
                                if not is_inside(bm_s, cfg.work_dir):
                                    self._send_json(403, {"error": "Disallowed box_meta_path"})
                                    return
                            elif m_s:
                                if not is_inside(m_s, cfg.work_dir):
                                    self._send_json(403, {"error": "Disallowed meta_path"})
                                    return
                            else:
                                self._send_json(400, {"error": "Missing meta_path or box_meta_path"})
                                return
                            if mk_s and not is_inside(mk_s, cfg.work_dir):
                                self._send_json(403, {"error": "Disallowed mask_path"})
                                return
                            parsed_items.append(
                                {
                                    "edited_path": str(Path(ed_s).resolve()),
                                    "meta_path": str(Path(m_s).resolve()) if (m_s and not bm_s) else "",
                                    "box_meta_path": str(Path(bm_s).resolve()) if bm_s else "",
                                    "mask_path": str(Path(mk_s).resolve()) if mk_s else "",
                                }
                            )
                        try:
                            res = render_candidates_composite_preview(
                                parsed_items,
                                cfg=cfg,
                                anim=anim_str,
                                use_mods=use_mods_flag,
                            )
                        except PermissionError as pe:
                            self._send_json(403, {"error": str(pe)})
                            return
                        except FileNotFoundError as fe:
                            self._send_json(404, {"error": str(fe)})
                            return
                        self._send_json(200, res)
                        return

                    edited_str = body.get("edited_path") or ""
                    meta_str = body.get("meta_path") or ""
                    bmeta_str = body.get("box_meta_path") or ""
                    mask_str = body.get("mask_path") or ""
                    if not edited_str or not is_allowed_path(edited_str, cfg):
                        self._send_json(403, {"error": "Disallowed edited_path"})
                        return
                    meta_p: Path | None = None
                    bmeta_p: Path | None = None
                    if bmeta_str:
                        if not is_inside(bmeta_str, cfg.work_dir):
                            self._send_json(403, {"error": "Disallowed box_meta_path"})
                            return
                        bmeta_p = Path(bmeta_str).resolve()
                    elif meta_str:
                        if not is_inside(meta_str, cfg.work_dir):
                            self._send_json(403, {"error": "Disallowed meta_path"})
                            return
                        meta_p = Path(meta_str).resolve()
                    else:
                        self._send_json(400, {"error": "Missing meta_path or box_meta_path"})
                        return
                    explicit_mask: Path | None = None
                    if mask_str:
                        if not is_inside(mask_str, cfg.work_dir):
                            self._send_json(403, {"error": "Disallowed mask_path"})
                            return
                        explicit_mask = Path(mask_str).resolve()
                    try:
                        res = render_candidate_composite_preview(
                            Path(edited_str).resolve(),
                            cfg=cfg,
                            meta_path=meta_p,
                            box_meta_path=bmeta_p,
                            mask_path=explicit_mask,
                            anim=anim_str,
                            use_mods=use_mods_flag,
                        )
                    except PermissionError as pe:
                        self._send_json(403, {"error": str(pe)})
                        return
                    except FileNotFoundError as fe:
                        self._send_json(404, {"error": str(fe)})
                        return
                    self._send_json(200, res)
                    return

                if parsed.path == "/api/candidate/pin":
                    cand_str = body.get("path") or ""
                    pinned_flag = bool(body.get("pinned", True))
                    try:
                        res = set_candidate_pinned(cand_str, pinned_flag, cfg)
                    except PermissionError as pe:
                        self._send_json(403, {"error": str(pe)})
                        return
                    except FileNotFoundError as fe:
                        self._send_json(404, {"error": str(fe)})
                        return
                    self._send_json(200, res)
                    return

                if parsed.path == "/api/candidate/unpin_all":
                    target_str = body.get("box_meta_path") or body.get("meta_path") or ""
                    if not target_str:
                        self._send_json(400, {"error": "Missing meta_path or box_meta_path"})
                        return
                    if not is_inside(target_str, cfg.work_dir):
                        self._send_json(403, {"error": "Disallowed meta path"})
                        return
                    self._send_json(200, unpin_all_candidates(Path(target_str).resolve(), cfg))
                    return

                if parsed.path == "/api/candidate/delete":
                    cand_str = body.get("path") or ""
                    try:
                        res = delete_candidate_run(cand_str, cfg)
                    except PermissionError as pe:
                        self._send_json(403, {"error": str(pe)})
                        return
                    except _CandidateInUseError as ce:
                        self._send_json(409, {"error": str(ce)})
                        return
                    self._send_json(200, res)
                    return

                if parsed.path == "/api/hide":
                    atlas_str = body.get("atlas") or ""
                    region = body.get("region") or ""
                    meta_str = body.get("meta_path") or ""
                    if meta_str:
                        if not is_inside(meta_str, cfg.work_dir):
                            self._send_json(403, {"error": "Invalid meta_path"})
                            return
                        m_obj = json.loads(Path(meta_str).read_text(encoding="utf-8"))
                        atlas_str = atlas_str or m_obj.get("atlas_path", "")
                        region = region or m_obj.get("region_name", "")
                    if not atlas_str or not region or not is_allowed_path(atlas_str, cfg):
                        self._send_json(403, {"error": "Invalid or disallowed atlas path"})
                        return
                    with mod_lock:
                        res = hide_region_with_backup(Path(atlas_str).resolve(), region, cfg)
                    self._send_json(200, res)
                    return

                if parsed.path == "/api/region/restore":
                    atlas_str = body.get("atlas") or ""
                    region = body.get("region") or ""
                    meta_str = body.get("meta_path") or ""
                    if meta_str:
                        if not is_inside(meta_str, cfg.work_dir):
                            self._send_json(403, {"error": "Invalid meta_path"})
                            return
                        m_obj = json.loads(Path(meta_str).read_text(encoding="utf-8"))
                        atlas_str = atlas_str or m_obj.get("atlas_path", "")
                        region = region or m_obj.get("region_name", "")
                    if not atlas_str or not region or not is_allowed_path(atlas_str, cfg):
                        self._send_json(403, {"error": "Invalid or disallowed atlas path"})
                        return
                    with mod_lock:
                        res = restore_region_with_backup(Path(atlas_str).resolve(), region, cfg)
                    self._send_json(200, res)
                    return

                if parsed.path == "/api/composite/box_prepare":
                    atlas_str = body.get("atlas") or ""
                    box = body.get("box") or None
                    if not atlas_str or not is_allowed_path(atlas_str, cfg):
                        self._send_json(403, {"error": "Invalid or disallowed atlas path"})
                        return
                    raw_staged_items = body.get("staged_items") if isinstance(body.get("staged_items"), list) else None
                    try:
                        info = prepare_composite_box_workspace(
                            Path(atlas_str).resolve(),
                            box=box,
                            cfg=cfg,
                            anim=(body.get("anim") or "").strip(),
                            use_mods=bool(body.get("use_mods", True)),
                            selected_regions=body.get("regions"),
                            expand_empty=bool(body.get("expand_empty", False)),
                            explicit_only=bool(body.get("explicit_only", False)),
                            reference_regions=body.get("reference_regions"),
                            staged_items=raw_staged_items,
                        )
                    except PermissionError as pe:
                        self._send_json(403, {"error": str(pe)})
                        return
                    except ValueError as ve:
                        self._send_json(400, {"error": str(ve)})
                        return
                    self._send_json(200, info)
                    return

                if parsed.path == "/api/composite/generate":
                    try:
                        ctx = _validate_and_prepare_box_gen(body, cfg)
                    except _GenValidationError as gve:
                        self._send_json(gve.status_code, {"error": gve.message})
                        return
                    res = _execute_box_gen_ctx(ctx, cfg, gen_lock, last_engine_ref)
                    self._send_json(200, res)
                    return

                if parsed.path == "/api/composite/apply":
                    bmeta_str = body.get("box_meta_path") or ""
                    edited_str = body.get("edited_path") or ""
                    mask_str = body.get("mask_path") or ""
                    source_history_id = str(body.get("source_history_id") or "").strip() or None
                    if not bmeta_str or not edited_str or not is_inside(bmeta_str, cfg.work_dir) or not is_allowed_path(edited_str, cfg):
                        self._send_json(403, {"error": "Disallowed path"})
                        return
                    explicit_mask: Path | None = None
                    if mask_str:
                        if not is_inside(mask_str, cfg.work_dir):
                            self._send_json(403, {"error": "Disallowed mask_path"})
                            return
                        explicit_mask = Path(mask_str).resolve()
                    with mod_lock:
                        res = apply_composite_box_with_backup(
                            Path(bmeta_str).resolve(),
                            Path(edited_str).resolve(),
                            cfg,
                            mask_path=explicit_mask,
                            source_history_id=source_history_id,
                        )
                    self._send_json(200, res)
                    return

                if parsed.path == "/api/atlas/part_history/delete":
                    atlas_str = body.get("atlas") or ""
                    rec_id = str(body.get("id") or "").strip()
                    if not atlas_str or not is_allowed_path(str(atlas_str), cfg):
                        self._send_json(403, {"error": "Invalid or disallowed atlas path"})
                        return
                    ap = Path(str(atlas_str)).resolve()
                    if not ap.is_file():
                        self._send_json(404, {"error": "Atlas file not found"})
                        return
                    self._send_json(200, delete_applied_part_history(ap, rec_id, cfg))
                    return

                if parsed.path == "/api/atlas/part_history/clear":
                    atlas_str = body.get("atlas") or ""
                    part_key = str(body.get("part_key") or "").strip()
                    if not atlas_str or not is_allowed_path(str(atlas_str), cfg):
                        self._send_json(403, {"error": "Invalid or disallowed atlas path"})
                        return
                    ap = Path(str(atlas_str)).resolve()
                    if not ap.is_file():
                        self._send_json(404, {"error": "Atlas file not found"})
                        return
                    self._send_json(200, clear_applied_part_history(ap, cfg, part_key=part_key))
                    return

                if parsed.path == "/api/undo":
                    page_name = body.get("page_name") or ""
                    page_names = body.get("page_names")
                    atlas_str = body.get("atlas") or ""
                    if not page_name and not page_names and atlas_str:
                        if not is_allowed_path(str(atlas_str), cfg):
                            self._send_json(403, {"error": "Invalid or disallowed atlas path"})
                            return
                        ap = Path(str(atlas_str)).resolve()
                        if not ap.is_file():
                            self._send_json(404, {"error": "Atlas file not found"})
                            return
                        page_names = _atlas_page_names(ap)
                    if not page_name and not page_names:
                        self._send_json(400, {"error": "Missing page_name"})
                        return
                    with mod_lock:
                        res = undo_last_apply(page_name or page_names[0], cfg, page_names=page_names)
                    self._send_json(200, res)
                    return

                if parsed.path == "/api/atlas/history/rollback":
                    atlas_str = body.get("atlas") or ""
                    target_batch_id = str(body.get("target_batch_id") or "").strip()
                    if not atlas_str or not is_allowed_path(str(atlas_str), cfg):
                        self._send_json(403, {"error": "Invalid or disallowed atlas path"})
                        return
                    ap = Path(str(atlas_str)).resolve()
                    if not ap.is_file():
                        self._send_json(404, {"error": "Atlas file not found"})
                        return
                    if not target_batch_id:
                        self._send_json(400, {"error": "Missing target_batch_id"})
                        return
                    try:
                        with mod_lock:
                            res = rollback_atlas_to_batch(ap, target_batch_id, cfg)
                    except ValueError as exc:
                        self._send_json(400, {"error": str(exc)})
                        return
                    self._send_json(200, res)
                    return

                if parsed.path == "/api/revert":
                    page_name = body.get("page_name") or ""
                    page_names = body.get("page_names")
                    if not page_name and not page_names:
                        self._send_json(400, {"error": "Missing page_name"})
                        return
                    with mod_lock:
                        res = revert_mod(page_name or page_names[0], cfg, page_names=page_names)
                    self._send_json(200, res)
                    return

                if parsed.path == "/api/revert/atlas":
                    raw_list = body.get("atlas_paths")
                    if not raw_list and body.get("atlas"):
                        raw_list = [body.get("atlas")]
                    if not isinstance(raw_list, list) or not raw_list:
                        self._send_json(400, {"error": "Missing atlas or atlas_paths"})
                        return
                    atlas_paths: list[Path] = []
                    for ap_str in raw_list:
                        if not ap_str or not is_allowed_path(str(ap_str), cfg):
                            self._send_json(403, {"error": "Invalid or disallowed atlas path"})
                            return
                        ap = Path(str(ap_str)).resolve()
                        if not ap.is_file():
                            self._send_json(404, {"error": f"Atlas file not found: {ap.name}"})
                            return
                        atlas_paths.append(ap)
                    with mod_lock:
                        res = revert_atlases_with_backup(atlas_paths, cfg)
                    self._send_json(200, res)
                    return

                self._send_json(404, {"error": "Not found"})
            except ValueError as ve:
                self._send_json(400, {"error": str(ve)})
            except Exception as e:
                self._send_json(500, {"error": str(e)})

    return StudioHandler


def create_server(host: str = "127.0.0.1", port: int = 8199, cfg: StudioConfig | None = None) -> ThreadingHTTPServer:
    config = cfg or StudioConfig()
    config.mods_dir.mkdir(parents=True, exist_ok=True)
    config.work_dir.mkdir(parents=True, exist_ok=True)
    config.thumbs_dir.mkdir(parents=True, exist_ok=True)
    config.previews_dir.mkdir(parents=True, exist_ok=True)
    handler = make_handler(config, threading.Lock(), threading.Lock())
    return ThreadingHTTPServer((host, port), handler)


def main(argv: list[str] | None = None) -> int:
    default_cfg = StudioConfig()
    parser = argparse.ArgumentParser(description="BD2 Mod Studio 本地可视化工作台")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8199)
    parser.add_argument("--comfyui-url", default=default_cfg.comfyui_url)
    parser.add_argument("--dumped-root", default=str(default_cfg.dumped_root))
    parser.add_argument("--work-dir", default=str(default_cfg.work_dir))
    parser.add_argument("--comfy-root", default=str(default_cfg.comfy_root))
    parser.add_argument("--dump-exe", default=str(default_cfg.dump_exe_path))
    parser.add_argument("--mods-dir", default=str(default_cfg.mods_dir))
    args = parser.parse_args(argv)

    cfg = StudioConfig(
        dumped_root=Path(args.dumped_root),
        mods_dir=Path(args.mods_dir),
        work_dir=Path(args.work_dir),
        dump_exe_path=Path(args.dump_exe),
        comfy_root=Path(args.comfy_root),
        comfyui_url=args.comfyui_url,
    )
    srv = create_server(host=args.host, port=args.port, cfg=cfg)
    print(f"BD2 Mod Studio listening on http://{args.host}:{args.port} (ComfyUI={args.comfyui_url})", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
