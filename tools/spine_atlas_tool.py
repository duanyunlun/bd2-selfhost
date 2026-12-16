#!/usr/bin/env python3
"""Spine 4.x .atlas.txt 拆片 / ComfyUI 局部重绘 / Straight-Alpha 精确回贴工具。

用于配合 BD2ModLoader 贴图热替换系统：
1. list   : 列出 .atlas.txt 中的图集与 Region
2. unpack : 将指定 Region 按 rotate 转正拆出，并自动剔除紧凑排版带入的角标杂块
3. inpaint: 调用本地 ComfyUI 对拆出的部件做局部重绘，自动缩回原尺寸并恢复原 Alpha 轮廓
4. pack   : 将改完的部件按原 rotate 转回并以像素级掩码回贴到 2048x2048 原图集（Straight Alpha，原子替换写入 mods/）
5. revert : 删除 mods/ 下对应贴图以触发 BD2ModLoader 立即恢复原版
"""

from __future__ import annotations

import argparse
import collections
import dataclasses
import io
import json
import mimetypes
import os
import random
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Callable

from PIL import Image, ImageChops, ImageDraw, ImageFilter


REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MODS_DIR = REPO_ROOT / "mods"
DEFAULT_WORK_ROOT = Path(r"D:\AI\work")
DEFAULT_COMFYUI_URL = "http://127.0.0.1:8188"
DEFAULT_CHECKPOINT = "NoobAI-XL-v1.0.safetensors"
DEFAULT_CONTROLNET = "controlnet-union-sdxl-promax.safetensors"
DEFAULT_IPADAPTER = "ip-adapter-plus_sdxl_vit-h.safetensors"
DEFAULT_CLIP_VISION = "CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors"
DEFAULT_QWEN21_MODEL = "qwen-image-2.1-step90000-INT8-ConvRot-comfy.safetensors"
DEFAULT_QWEN21_CLIP = "qwen3vl_8b_int8_convrot.safetensors"
DEFAULT_QWEN21_VAE = "texture_fix_vae_for_qwen_image_2.1_bf16.safetensors"
DEFAULT_QWEN21_TURBO_LORA = "chatrlabs-omni-turbo-8step-fp32.safetensors"


@dataclasses.dataclass
class AtlasRegion:
    name: str
    page_name: str
    page_path: Path
    page_width: int
    page_height: int
    x: int
    y: int
    w: int
    h: int
    rotate: int = 0
    offsets: tuple[int, int, int, int] | None = None

    @property
    def packed_w(self) -> int:
        return self.h if self.rotate in (90, 270) else self.w

    @property
    def packed_h(self) -> int:
        return self.w if self.rotate in (90, 270) else self.h

    @property
    def packed_box(self) -> tuple[int, int, int, int]:
        return (self.x, self.y, self.x + self.packed_w, self.y + self.packed_h)


@dataclasses.dataclass
class AtlasPage:
    name: str
    path: Path
    width: int
    height: int
    pma: bool = False
    regions: list[AtlasRegion] = dataclasses.field(default_factory=list)


def _parse_rotate(val: str) -> int:
    s = val.strip().lower()
    if s in ("true", "90"):
        return 90
    if s in ("false", "0", ""):
        return 0
    if s in ("180", "270"):
        return int(s)
    raise ValueError(f"Unsupported rotate value in atlas: {val!r}")


def parse_atlas(atlas_path: str | Path) -> list[AtlasPage]:
    """解析 Spine 4.x .atlas.txt 文件，返回页面与 Region 列表。"""
    ap = Path(atlas_path).resolve()
    base_dir = ap.parent
    text = ap.read_text(encoding="utf-8-sig")
    pages: list[AtlasPage] = []
    cur_page: AtlasPage | None = None
    cur_region: dict[str, Any] | None = None

    def flush_region() -> None:
        nonlocal cur_region
        if cur_page is None or cur_region is None:
            cur_region = None
            return
        if "bounds" not in cur_region:
            raise ValueError(f"Region {cur_region['name']!r} missing bounds in {ap}")
        x, y, w, h = cur_region["bounds"]
        cur_page.regions.append(
            AtlasRegion(
                name=cur_region["name"],
                page_name=cur_page.name,
                page_path=cur_page.path,
                page_width=cur_page.width,
                page_height=cur_page.height,
                x=x,
                y=y,
                w=w,
                h=h,
                rotate=cur_region.get("rotate", 0),
                offsets=cur_region.get("offsets"),
            )
        )
        cur_region = None

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            flush_region()
            continue

        if ":" in line and not line.lower().endswith(".png"):
            key, val = line.split(":", 1)
            key = key.strip().lower()
            val = val.strip()
            if cur_region is not None:
                if key == "bounds":
                    parts = [int(p.strip()) for p in val.split(",")]
                    if len(parts) != 4:
                        raise ValueError(f"Invalid bounds {val!r} for {cur_region['name']}")
                    cur_region["bounds"] = tuple(parts)
                elif key == "offsets":
                    parts = [int(p.strip()) for p in val.split(",")]
                    if len(parts) == 4:
                        cur_region["offsets"] = tuple(parts)
                elif key == "rotate":
                    cur_region["rotate"] = _parse_rotate(val)
            elif cur_page is not None:
                if key == "size":
                    parts = [int(p.strip()) for p in val.split(",")]
                    if len(parts) == 2:
                        cur_page.width, cur_page.height = parts
                elif key == "pma":
                    cur_page.pma = val.lower() == "true"
            continue

        if line.lower().endswith(".png") and cur_region is None:
            flush_region()
            page_path = (base_dir / line).resolve()
            w, h = 2048, 2048
            if page_path.is_file():
                with Image.open(page_path) as im:
                    w, h = im.size
            cur_page = AtlasPage(name=line, path=page_path, width=w, height=h)
            pages.append(cur_page)
            continue

        flush_region()
        if cur_page is None:
            raise ValueError(f"Region {line!r} encountered before any page header in {ap}")
        cur_region = {"name": line}

    flush_region()
    return pages


def find_region(pages: list[AtlasPage], name: str) -> AtlasRegion:
    exact: list[AtlasRegion] = []
    ci: list[AtlasRegion] = []
    for page in pages:
        for reg in page.regions:
            if reg.name == name:
                exact.append(reg)
            elif reg.name.lower() == name.lower():
                ci.append(reg)
    hits = exact or ci
    if not hits:
        raise KeyError(f"Region {name!r} not found in atlas")
    if len(hits) > 1:
        raise ValueError(f"Ambiguous region name {name!r}: found {len(hits)} matches")
    return hits[0]


def rotate_to_upright(img: Image.Image, rotate_deg: int) -> Image.Image:
    """将图集中按 Spine rotate 存放的图像转回正向。"""
    if rotate_deg == 0:
        return img.copy()
    if rotate_deg == 90:
        return img.transpose(Image.Transpose.ROTATE_270)
    if rotate_deg == 180:
        return img.transpose(Image.Transpose.ROTATE_180)
    if rotate_deg == 270:
        return img.transpose(Image.Transpose.ROTATE_90)
    raise ValueError(f"Unsupported rotate={rotate_deg}")


def rotate_to_packed(img: Image.Image, rotate_deg: int) -> Image.Image:
    """将正向图像转回 Spine 图集存放角度。"""
    if rotate_deg == 0:
        return img.copy()
    if rotate_deg == 90:
        return img.transpose(Image.Transpose.ROTATE_90)
    if rotate_deg == 180:
        return img.transpose(Image.Transpose.ROTATE_180)
    if rotate_deg == 270:
        return img.transpose(Image.Transpose.ROTATE_270)
    raise ValueError(f"Unsupported rotate={rotate_deg}")


def clean_straight_alpha(img: Image.Image) -> Image.Image:
    """清理全透明像素残留 RGB，避免线性采样黑/白边。"""
    rgba = img.convert("RGBA")
    px = rgba.load()
    w, h = rgba.size
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a == 0 and (r or g or b):
                px[x, y] = (0, 0, 0, 0)
    return rgba


def isolate_main_region(rgba: Image.Image, alpha_thresh: int = 8) -> tuple[Image.Image, Image.Image]:
    """对正向裁剪框做 8 连通域分析，保留主体并剔除相邻多边形角标碎片。

    返回 (isolated_rgba, binary_mask_L)。
    """
    src = rgba.convert("RGBA")
    w, h = src.size
    px = src.load()

    visited = bytearray(w * h)
    components: list[tuple[list[int], int, int, int, int]] = []
    neighbors = ((-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1))

    for sy in range(h):
        for sx in range(w):
            idx = sy * w + sx
            if visited[idx] or px[sx, sy][3] <= alpha_thresh:
                continue
            q = collections.deque([(sx, sy)])
            visited[idx] = 1
            comp: list[int] = []
            minx = maxx = sx
            miny = maxy = sy
            while q:
                cx, cy = q.popleft()
                comp.append(cy * w + cx)
                if cx < minx:
                    minx = cx
                if cx > maxx:
                    maxx = cx
                if cy < miny:
                    miny = cy
                if cy > maxy:
                    maxy = cy
                for dx, dy in neighbors:
                    nx, ny = cx + dx, cy + dy
                    if 0 <= nx < w and 0 <= ny < h:
                        nidx = ny * w + nx
                        if not visited[nidx] and px[nx, ny][3] > alpha_thresh:
                            visited[nidx] = 1
                            q.append((nx, ny))
            components.append((comp, minx, miny, maxx, maxy))

    if not components:
        empty = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        mask = Image.new("L", (w, h), 0)
        return empty, mask

    max_area = max(len(c[0]) for c in components)
    core_x0, core_x1 = int(w * 0.18), int(w * 0.82)
    core_y0, core_y1 = int(h * 0.18), int(h * 0.82)

    kept_mask = bytearray(w * h)
    for comp, minx, miny, maxx, maxy in components:
        area = len(comp)
        touches_border = (minx == 0 or miny == 0 or maxx == w - 1 or maxy == h - 1)
        overlaps_core = not (maxx < core_x0 or minx > core_x1 or maxy < core_y0 or miny > core_y1)
        keep = (
            area == max_area
            or (overlaps_core and area >= max_area * 0.03)
            or (not touches_border and (area >= max_area * 0.15 or area >= 12))
            or (area >= max_area * 0.45)
        )
        if keep:
            for pix_idx in comp:
                kept_mask[pix_idx] = 255

    isolated = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ipx = isolated.load()
    for y in range(h):
        row = y * w
        for x in range(w):
            if kept_mask[row + x]:
                ipx[x, y] = px[x, y]

    mask_img = Image.frombytes("L", (w, h), bytes(kept_mask))
    return clean_straight_alpha(isolated), mask_img


_POLY_CACHE_LOCK = threading.Lock()
_POLY_CACHE: dict[str, tuple[int, dict[str, Any]]] = {}


def get_polygons_path(atlas_path: str | Path) -> Path:
    ap = Path(atlas_path).resolve()
    stem = ap.name[:-len(".atlas.txt")] if ap.name.lower().endswith(".atlas.txt") else ap.stem
    return ap.with_name(f"{stem}.polygons.json")


def load_atlas_polygons(atlas_path: str | Path) -> dict[str, Any] | None:
    p = get_polygons_path(atlas_path)
    if not p.is_file():
        return None
    key = str(p)
    mtime = int(p.stat().st_mtime_ns)
    with _POLY_CACHE_LOCK:
        cached = _POLY_CACHE.get(key)
        if cached and cached[0] == mtime:
            return cached[1]
    data = json.loads(p.read_text(encoding="utf-8"))
    with _POLY_CACHE_LOCK:
        if len(_POLY_CACHE) > 64:
            _POLY_CACHE.clear()
        _POLY_CACHE[key] = (mtime, data)
    return data


def build_region_polygon_mask(reg: AtlasRegion, poly_data: dict[str, Any] | None) -> Image.Image | None:
    """根据 Spine 网格三角形 UV 数据光栅化精准的 packed 区域掩码，剔除矩形框内的相邻碎片。"""
    if not poly_data:
        return None
    regions = poly_data.get("regions") or {}
    meshes = regions.get(reg.name)
    if meshes is None:
        low = reg.name.lower()
        for k, v in regions.items():
            if k.lower() == low:
                meshes = v
                break
    if not meshes:
        return None

    pages = poly_data.get("pages") or {}
    pw, ph = reg.packed_w, reg.packed_h
    mask = Image.new("L", (pw, ph), 0)
    draw = ImageDraw.Draw(mask)
    drawn = 0

    for m in meshes:
        mpage = str(m.get("page") or "")
        if mpage and Path(mpage).name.lower() != Path(reg.page_name).name.lower():
            continue
        pts = m.get("pts") or []
        tris = m.get("tris") or []
        if len(pts) < 6 or len(tris) < 3:
            continue
        psize = pages.get(mpage) or [reg.page_width, reg.page_height]
        sx = reg.page_width / float(psize[0] or reg.page_width)
        sy = reg.page_height / float(psize[1] or reg.page_height)
        n_pts = len(pts) // 2
        for t in range(0, len(tris) - 2, 3):
            i0, i1, i2 = int(tris[t]), int(tris[t + 1]), int(tris[t + 2])
            if i0 >= n_pts or i1 >= n_pts or i2 >= n_pts or i0 < 0 or i1 < 0 or i2 < 0:
                continue
            tri_xy = [
                (pts[i0 * 2] * sx - reg.x, pts[i0 * 2 + 1] * sy - reg.y),
                (pts[i1 * 2] * sx - reg.x, pts[i1 * 2 + 1] * sy - reg.y),
                (pts[i2 * 2] * sx - reg.x, pts[i2 * 2 + 1] * sy - reg.y),
            ]
            draw.polygon(tri_xy, fill=255, outline=255)
            drawn += 1

    return mask if drawn > 0 else None


def extract_upright_region(
    reg: AtlasRegion,
    page_rgba: Image.Image,
    poly_data: dict[str, Any] | None = None,
    isolate: bool = True,
) -> tuple[Image.Image, Image.Image, bool]:
    """从图集页面裁出指定 Region 并转正，优先使用 Spine 精准多边形掩码剔除相邻碎片。"""
    crop_packed = page_rgba.crop(reg.packed_box)
    poly_mask_packed = build_region_polygon_mask(reg, poly_data)

    if poly_mask_packed is not None:
        cpx = crop_packed.load()
        mpx = poly_mask_packed.load()
        for py in range(reg.packed_h):
            for px_i in range(reg.packed_w):
                if mpx[px_i, py] == 0:
                    cpx[px_i, py] = (0, 0, 0, 0)
        upright = rotate_to_upright(crop_packed, reg.rotate)
        poly_upright = rotate_to_upright(poly_mask_packed, reg.rotate)
        if upright.size != (reg.w, reg.h):
            raise RuntimeError(
                f"Unpacked size mismatch for {reg.name}: got {upright.size}, expected {(reg.w, reg.h)}"
            )
        clean_upright = clean_straight_alpha(upright)
        apx = clean_upright.getchannel("A").load()
        pupx = poly_upright.load()
        vis_mask = Image.new("L", (reg.w, reg.h), 0)
        vmpx = vis_mask.load()
        for y in range(reg.h):
            for x in range(reg.w):
                if apx[x, y] > 8 and pupx[x, y] > 0:
                    vmpx[x, y] = 255
        return clean_upright, vis_mask, True

    upright = rotate_to_upright(crop_packed, reg.rotate)
    if upright.size != (reg.w, reg.h):
        raise RuntimeError(
            f"Unpacked size mismatch for {reg.name}: got {upright.size}, expected {(reg.w, reg.h)}"
        )
    if isolate:
        clean_upright, mask_img = isolate_main_region(upright)
    else:
        clean_upright = clean_straight_alpha(upright)
        alpha = clean_upright.getchannel("A")
        mask_img = alpha.point(lambda a: 255 if a > 8 else 0, mode="L")
    return clean_upright, mask_img, False


def sanitize_filename(name: str) -> str:
    return re.sub(r'[<>:"/\\|?*]+', "_", name).strip() or "region"


def unpack_region(
    atlas_path: str | Path,
    region_name: str,
    out_dir: str | Path,
    isolate: bool = True,
) -> Path:
    """拆出单个 Region（转正 RGBA + 掩码 + meta JSON），返回 meta JSON 路径。"""
    pages = parse_atlas(atlas_path)
    reg = find_region(pages, region_name)
    if not reg.page_path.is_file():
        raise FileNotFoundError(f"Page PNG not found: {reg.page_path}")

    out_path = Path(out_dir).resolve()
    out_path.mkdir(parents=True, exist_ok=True)
    stem = sanitize_filename(reg.name)

    poly_data = load_atlas_polygons(atlas_path)
    with Image.open(reg.page_path) as page_img:
        rgba = page_img.convert("RGBA")
        clean_upright, mask_img, used_polygon = extract_upright_region(
            reg, rgba, poly_data=poly_data, isolate=isolate
        )

    img_file = out_path / f"{stem}.png"
    mask_file = out_path / f"{stem}_mask.png"
    meta_file = out_path / f"{stem}_meta.json"

    clean_upright.save(img_file, "PNG")
    mask_img.save(mask_file, "PNG")
    meta = {
        "atlas_path": str(Path(atlas_path).resolve()),
        "page_name": reg.page_name,
        "page_path": str(reg.page_path),
        "page_width": reg.page_width,
        "page_height": reg.page_height,
        "region_name": reg.name,
        "x": reg.x,
        "y": reg.y,
        "w": reg.w,
        "h": reg.h,
        "packed_w": reg.packed_w,
        "packed_h": reg.packed_h,
        "rotate": reg.rotate,
        "offsets": list(reg.offsets) if reg.offsets else None,
        "isolate": isolate,
        "polygon_mask": used_polygon,
        "image_file": str(img_file),
        "mask_file": str(mask_file),
    }
    meta_file.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return meta_file


def _resolve_pack_boundary_mask(meta: dict[str, Any], w: int, h: int) -> Image.Image | None:
    """获取用于限制 pack 回贴范围的安全边界掩码（优先精确多边形边界，回退至 unpack 轮廓掩码）。"""
    atlas_str = meta.get("atlas_path")
    region_name = meta.get("region_name")
    rotate = int(meta.get("rotate") or 0)
    if atlas_str and region_name:
        try:
            ap = Path(atlas_str)
            if ap.is_file():
                poly_data = load_atlas_polygons(ap)
                if poly_data:
                    reg = find_region(parse_atlas(ap), str(region_name))
                    poly_packed = build_region_polygon_mask(reg, poly_data)
                    if poly_packed is not None:
                        poly_up = rotate_to_upright(poly_packed, rotate)
                        if poly_up.size != (w, h):
                            poly_up = poly_up.resize((w, h), Image.Resampling.NEAREST)
                        return poly_up
        except Exception:
            pass
    mf_str = meta.get("mask_file")
    if mf_str and Path(mf_str).is_file():
        with Image.open(mf_str) as bm:
            b_up = bm.convert("L")
        if b_up.size != (w, h):
            b_up = b_up.resize((w, h), Image.Resampling.NEAREST)
        return b_up
    return None


def pack_region(
    meta_path: str | Path,
    edited_path: str | Path,
    out_path: str | Path,
    base_path: str | Path | None = None,
    stack_on_out: bool = False,
    mask_path: str | Path | None = None,
) -> Path:
    """将编辑后的正向部件图按原 rotate 和隔离掩码回贴到原图集并原子写入 out_path。"""
    mp = Path(meta_path).resolve()
    meta = json.loads(mp.read_text(encoding="utf-8"))
    out_file = Path(out_path).resolve()
    out_file.parent.mkdir(parents=True, exist_ok=True)

    if base_path is not None:
        src_atlas = Path(base_path).resolve()
    elif stack_on_out and out_file.is_file():
        src_atlas = out_file
    else:
        src_atlas = Path(meta["page_path"]).resolve()

    if not src_atlas.is_file():
        raise FileNotFoundError(f"Base atlas PNG not found: {src_atlas}")

    w = int(meta["w"])
    h = int(meta["h"])
    x = int(meta["x"])
    y = int(meta["y"])
    packed_w = int(meta["packed_w"])
    packed_h = int(meta["packed_h"])
    rotate = int(meta["rotate"])

    with Image.open(edited_path) as ed_im:
        edited_rgba = ed_im.convert("RGBA")
    if edited_rgba.size != (w, h):
        edited_rgba = edited_rgba.resize((w, h), Image.Resampling.LANCZOS)
    edited_rgba = clean_straight_alpha(edited_rgba)

    mask_file = Path(mask_path).resolve() if mask_path else Path(meta["mask_file"])
    with Image.open(mask_file) as m_im:
        mask_upright = m_im.convert("L")
    if mask_upright.size != (w, h):
        mask_upright = mask_upright.resize((w, h), Image.Resampling.NEAREST)
    if mask_path:
        boundary = _resolve_pack_boundary_mask(meta, w, h)
        if boundary is not None:
            mask_upright = ImageChops.darker(mask_upright, boundary)

    packed_edited = rotate_to_packed(edited_rgba, rotate)
    packed_mask = rotate_to_packed(mask_upright, rotate)
    if packed_edited.size != (packed_w, packed_h) or packed_mask.size != (packed_w, packed_h):
        raise RuntimeError("Packed size mismatch during rotation")

    with Image.open(src_atlas) as base_im:
        canvas = base_im.convert("RGBA")

    page_w = int(meta.get("page_width") or canvas.width)
    page_h = int(meta.get("page_height") or canvas.height)
    cw, ch = canvas.size
    if (cw, ch) != (page_w, page_h):
        if cw * page_h != ch * page_w or cw < page_w:
            raise ValueError(
                f"Base atlas size {(cw, ch)} is incompatible with metadata page size {(page_w, page_h)}"
            )
        scale_x = cw / float(page_w)
        scale_y = ch / float(page_h)
        tx = int(round(x * scale_x))
        ty = int(round(y * scale_y))
        tpw = max(1, int(round(packed_w * scale_x)))
        tph = max(1, int(round(packed_h * scale_y)))
        packed_edited = packed_edited.resize((tpw, tph), Image.Resampling.LANCZOS)
        packed_mask = packed_mask.resize((tpw, tph), Image.Resampling.NEAREST)
    else:
        tx, ty, tpw, tph = x, y, packed_w, packed_h

    cpx = canvas.load()
    epx = packed_edited.load()
    mpx = packed_mask.load()
    for py in range(tph):
        ay = ty + py
        for px_i in range(tpw):
            if mpx[px_i, py] > 0:
                ax = tx + px_i
                r, g, b, a = epx[px_i, py]
                cpx[ax, ay] = (0, 0, 0, 0) if a == 0 else (r, g, b, a)

    tmp_file = out_file.with_name(f"{out_file.stem}.tmp.{uuid.uuid4().hex[:8]}{out_file.suffix}")
    canvas.save(tmp_file, "PNG")
    os.replace(tmp_file, out_file)
    return out_file


def _mean_edge_color(rgba: Image.Image) -> tuple[int, int, int]:
    px = rgba.load()
    w, h = rgba.size
    rs = gs = bs = cnt = 0
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a > 32:
                rs += r
                gs += g
                bs += b
                cnt += 1
    if cnt == 0:
        return (128, 128, 128)
    return (rs // cnt, gs // cnt, bs // cnt)


def _prepare_inpaint_square(
    upright_rgba: Image.Image,
    silhouette_mask_l: Image.Image,
    inpaint_mask_l: Image.Image | None = None,
    canvas_size: int = 1024,
    erode_px: int = 2,
    feather_px: int = 2,
    context_bg_rgba: Image.Image | None = None,
    target_ratio: float = 0.72,
    sketch_paint_rgba: Image.Image | None = None,
) -> tuple[Image.Image, Image.Image, dict[str, int]]:
    """将任意尺寸正向部件缩放居中贴入 1024x1024 背景/上下文画布，并生成对应白色重绘掩码。"""
    w, h = upright_rgba.size
    active_mask = inpaint_mask_l if inpaint_mask_l is not None else silhouette_mask_l
    target_span = int(canvas_size * target_ratio)
    scale = min(target_span / max(1, w), target_span / max(1, h))
    rw = max(16, int(round(w * scale)))
    rh = max(16, int(round(h * scale)))

    resized_rgba = upright_rgba.resize((rw, rh), Image.Resampling.LANCZOS)
    resized_mask = active_mask.resize((rw, rh), Image.Resampling.BILINEAR)

    if erode_px > 0:
        k = erode_px * 2 + 1
        resized_mask = resized_mask.filter(ImageFilter.MinFilter(k))
    if feather_px > 0:
        resized_mask = resized_mask.filter(ImageFilter.GaussianBlur(feather_px))

    bg_rgb = _mean_edge_color(upright_rgba)
    bg = Image.new("RGB", (canvas_size, canvas_size), bg_rgb)
    if context_bg_rgba is not None:
        ctx_rgba = context_bg_rgba.convert("RGBA")
        if ctx_rgba.size != (canvas_size, canvas_size):
            ctx_rgba = ctx_rgba.resize((canvas_size, canvas_size), Image.Resampling.LANCZOS)
        bg = Image.alpha_composite(bg.convert("RGBA"), ctx_rgba).convert("RGB")
    ox = (canvas_size - rw) // 2
    oy = (canvas_size - rh) // 2

    # 始终使用完整部件轮廓合成底图，保留自定义掩码之外的原始上下文给模型参考
    comp_alpha = silhouette_mask_l.resize((rw, rh), Image.Resampling.BILINEAR)
    bg.paste(resized_rgba.convert("RGB"), (ox, oy), comp_alpha)
    if sketch_paint_rgba is not None:
        sp = sketch_paint_rgba.convert("RGBA").resize((rw, rh), Image.Resampling.LANCZOS)
        sp_alpha = ImageChops.darker(sp.getchannel("A"), comp_alpha)
        bg.paste(sp.convert("RGB"), (ox, oy), sp_alpha)

    full_mask = Image.new("L", (canvas_size, canvas_size), 0)
    full_mask.paste(resized_mask, (ox, oy))

    # ComfyUI LoadImage 会把上传 PNG 的 alpha 通道取反作为 MASK（alpha=0 处为重绘区 mask=1）
    inv_alpha = full_mask.point(lambda m: 255 - m, mode="L")
    upload_rgba = bg.convert("RGBA")
    upload_rgba.putalpha(inv_alpha)

    box = {"ox": ox, "oy": oy, "rw": rw, "rh": rh, "orig_w": w, "orig_h": h}
    return upload_rgba, full_mask, box


def _load_optional_rgba(path: str | Path | None) -> Image.Image | None:
    if not path:
        return None
    p = Path(path)
    if not p.is_file():
        return None
    with Image.open(p) as im:
        return im.convert("RGBA")


def _build_sketch_line_control_image(
    sketch_line_rgba: Image.Image,
    canvas_size: tuple[int, int],
    box: dict[str, int] | None = None,
) -> Image.Image:
    """将手绘线稿图层转为 ControlNet 标准黑底白线 RGB 控制图。"""
    rgba = sketch_line_rgba.convert("RGBA")
    line_l = Image.new("L", canvas_size, 0)
    if box is not None:
        rw = max(1, int(box["rw"]))
        rh = max(1, int(box["rh"]))
        resized = rgba.resize((rw, rh), Image.Resampling.LANCZOS)
        line_l.paste(resized.getchannel("A"), (int(box["ox"]), int(box["oy"])))
    else:
        if rgba.size != canvas_size:
            rgba = rgba.resize(canvas_size, Image.Resampling.LANCZOS)
        line_l = rgba.getchannel("A")
    return line_l.convert("RGB")


def _match_border_color_rgb(
    gen_rgb: Image.Image,
    ref_rgb: Image.Image,
    mask_l: Image.Image,
    ref_valid_l: Image.Image | None = None,
    strength: float = 0.85,
    ref_rgba_override: Image.Image | None = None,
) -> Image.Image:
    """按遮罩外围有效像素环带（或定向锁定参考层）的亮度与色温（BT.601 YCbCr）校准重绘结果，减轻色差与偏白。"""
    import numpy as np

    w, h = gen_rgb.size
    m_im = mask_l.convert("L")
    if m_im.size != (w, h):
        m_im = m_im.resize((w, h), Image.Resampling.BILINEAR)
    ref_im = ref_rgb.convert("RGB")
    if ref_im.size != (w, h):
        ref_im = ref_im.resize((w, h), Image.Resampling.LANCZOS)

    m_high = m_im.point(lambda v: 255 if v > 128 else 0, mode="L")
    m_low = m_im.point(lambda v: 255 if v < 16 else 0, mode="L")
    m_high_dil = m_high.filter(ImageFilter.MaxFilter(37))
    m_low_dil = m_low.filter(ImageFilter.MaxFilter(37))

    m_arr = np.asarray(m_im, dtype=np.uint8)
    outer_ring = (np.asarray(m_high_dil, dtype=np.uint8) > 0) & (m_arr < 16)
    if ref_valid_l is not None:
        rv = ref_valid_l.convert("L")
        if rv.size != (w, h):
            rv = rv.resize((w, h), Image.Resampling.BILINEAR)
        outer_ring &= np.asarray(rv, dtype=np.uint8) > 64

    inner_ring = (m_arr > 200) & (np.asarray(m_low_dil, dtype=np.uint8) > 0)
    if int(inner_ring.sum()) < 64:
        inner_ring = m_arr > 180

    sample_ref_im = ref_im
    sample_mask = outer_ring
    if ref_rgba_override is not None:
        ovr_rgba = ref_rgba_override.convert("RGBA")
        if ovr_rgba.size != (w, h):
            ovr_rgba = ovr_rgba.resize((w, h), Image.Resampling.LANCZOS)
        ref_pix = (np.asarray(ovr_rgba.getchannel("A"), dtype=np.uint8) > 64) & (m_arr < 16)
        near_ref = outer_ring & ref_pix
        if int(near_ref.sum()) >= 64:
            sample_ref_im = ovr_rgba.convert("RGB")
            sample_mask = near_ref
        elif int(ref_pix.sum()) >= 64:
            sample_ref_im = ovr_rgba.convert("RGB")
            sample_mask = ref_pix

    if int(sample_mask.sum()) < 64 or int(inner_ring.sum()) < 64:
        return gen_rgb

    def _to_ycc(rgb_arr: "np.ndarray") -> "np.ndarray":
        r = rgb_arr[..., 0]
        g = rgb_arr[..., 1]
        b = rgb_arr[..., 2]
        y = 0.299 * r + 0.587 * g + 0.114 * b
        cb = -0.168736 * r - 0.331264 * g + 0.5 * b + 128.0
        cr = 0.5 * r - 0.418688 * g - 0.081312 * b + 128.0
        return np.stack([y, cb, cr], axis=-1)

    def _to_rgb(ycc_arr: "np.ndarray") -> "np.ndarray":
        y = ycc_arr[..., 0]
        cb = ycc_arr[..., 1] - 128.0
        cr = ycc_arr[..., 2] - 128.0
        r = y + 1.402 * cr
        g = y - 0.344136 * cb - 0.714136 * cr
        b = y + 1.772 * cb
        return np.clip(np.stack([r, g, b], axis=-1), 0.0, 255.0).astype(np.uint8)

    ref_ycc = _to_ycc(np.asarray(sample_ref_im, dtype=np.float32))
    gen_ycc = _to_ycc(np.asarray(gen_rgb.convert("RGB"), dtype=np.float32))
    st = max(0.0, min(1.0, float(strength)))

    for ch in (0, 1, 2):
        rv_all = ref_ycc[..., ch][sample_mask]
        gv_all = gen_ycc[..., ch][inner_ring]
        r_lo, r_hi = np.percentile(rv_all, [15, 85])
        g_lo, g_hi = np.percentile(gv_all, [15, 85])
        rv_trim = rv_all[(rv_all >= r_lo) & (rv_all <= r_hi)]
        gv_trim = gv_all[(gv_all >= g_lo) & (gv_all <= g_hi)]
        if rv_trim.size < 16:
            rv_trim = rv_all
        if gv_trim.size < 16:
            gv_trim = gv_all
        r_mean, r_std = float(rv_trim.mean()), float(rv_trim.std())
        g_mean, g_std = float(gv_trim.mean()), float(gv_trim.std())
        if ch == 0:
            scale = float(np.clip(r_std / max(g_std, 4.0), 0.80, 1.25)) if r_std > 1.0 else 1.0
        else:
            scale = float(np.clip(r_std / max(g_std, 3.0), 0.85, 1.18)) if r_std > 0.8 else 1.0
        adj = (gen_ycc[..., ch] - g_mean) * scale + r_mean
        gen_ycc[..., ch] = gen_ycc[..., ch] * (1.0 - st) + adj * st

    return Image.fromarray(_to_rgb(gen_ycc), mode="RGB")


def _open_url(req_or_url: urllib.request.Request | str, timeout: int = 60):
    target_url = req_or_url.full_url if isinstance(req_or_url, urllib.request.Request) else req_or_url
    host = (urllib.parse.urlsplit(target_url).hostname or "").lower()
    if host in ("127.0.0.1", "localhost", "::1"):
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        return opener.open(req_or_url, timeout=timeout)
    return urllib.request.urlopen(req_or_url, timeout=timeout)


def _http_multipart_upload(url: str, field_name: str, filename: str, data: bytes) -> dict[str, Any]:
    boundary = "----BD2Boundary" + uuid.uuid4().hex
    ctype = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    body = io.BytesIO()
    body.write(f"--{boundary}\r\n".encode("utf-8"))
    body.write(
        f'Content-Disposition: form-data; name="{field_name}"; filename="{filename}"\r\n'.encode("utf-8")
    )
    body.write(f"Content-Type: {ctype}\r\n\r\n".encode("utf-8"))
    body.write(data)
    body.write(f"\r\n--{boundary}--\r\n".encode("utf-8"))
    req = urllib.request.Request(
        url,
        data=body.getvalue(),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with _open_url(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _http_json(url: str, payload: dict[str, Any] | None = None, timeout: int = 60) -> Any:
    if payload is None:
        req = urllib.request.Request(url, method="GET")
    else:
        raw = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=raw,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
    with _open_url(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _prepare_ipadapter_ref_png(ref_path: str | Path, canvas_size: int = 512) -> bytes:
    with Image.open(ref_path) as im:
        rgba = im.convert("RGBA")
    w, h = rgba.size
    bg_rgb = _mean_edge_color(rgba)
    bg = Image.new("RGB", (canvas_size, canvas_size), bg_rgb)
    scale = min((canvas_size - 32) / max(1, w), (canvas_size - 32) / max(1, h))
    rw = max(16, int(round(w * scale)))
    rh = max(16, int(round(h * scale)))
    resized = rgba.resize((rw, rh), Image.Resampling.LANCZOS)
    ox = (canvas_size - rw) // 2
    oy = (canvas_size - rh) // 2
    bg.paste(resized.convert("RGB"), (ox, oy), resized.getchannel("A"))
    buf = io.BytesIO()
    bg.save(buf, "PNG")
    return buf.getvalue()


def _build_comfy_inpaint_prompt(
    uploaded_image_name: str,
    checkpoint: str,
    prompt_text: str,
    negative_text: str,
    denoise: float,
    steps: int,
    cfg: float,
    sampler_name: str,
    scheduler: str,
    seed: int,
    has_diff_diffusion: bool,
    lora_name: str | None = None,
    lora_strength: float = 0.8,
    controlnet_name: str | None = None,
    controlnet_strength: float = 0.65,
    controlnet_end: float = 0.80,
    ipadapter_name: str | None = None,
    clip_vision_name: str = DEFAULT_CLIP_VISION,
    ipadapter_weight: float = 0.55,
    uploaded_ip_ref_name: str | None = None,
    controlnet_union_type: str = "canny/lineart/anime_lineart/mlsd",
    uploaded_cn_image_name: str | None = None,
    fooocus_head_name: str | None = None,
    fooocus_patch_name: str | None = None,
) -> dict[str, Any]:
    graph: dict[str, Any] = {
        "1": {
            "class_type": "CheckpointLoaderSimple",
            "inputs": {"ckpt_name": checkpoint},
        },
        "4": {
            "class_type": "LoadImage",
            "inputs": {"image": uploaded_image_name},
        },
    }

    cur_model: list[Any] = ["1", 0]
    cur_clip: list[Any] = ["1", 1]
    vae_ref: list[Any] = ["1", 2]

    if lora_name:
        graph["10"] = {
            "class_type": "LoraLoader",
            "inputs": {
                "model": cur_model,
                "clip": cur_clip,
                "lora_name": lora_name,
                "strength_model": float(lora_strength),
                "strength_clip": float(lora_strength),
            },
        }
        cur_model = ["10", 0]
        cur_clip = ["10", 1]

    graph["2"] = {
        "class_type": "CLIPTextEncode",
        "inputs": {"text": prompt_text, "clip": cur_clip},
    }
    graph["3"] = {
        "class_type": "CLIPTextEncode",
        "inputs": {"text": negative_text, "clip": cur_clip},
    }
    if fooocus_head_name and fooocus_patch_name:
        graph["5"] = {
            "class_type": "INPAINT_VAEEncodeInpaintConditioning",
            "inputs": {
                "positive": ["2", 0],
                "negative": ["3", 0],
                "vae": vae_ref,
                "pixels": ["4", 0],
                "mask": ["4", 1],
            },
        }
        graph["20"] = {
            "class_type": "INPAINT_LoadFooocusInpaint",
            "inputs": {
                "head": fooocus_head_name,
                "patch": fooocus_patch_name,
            },
        }
        graph["21"] = {
            "class_type": "INPAINT_ApplyFooocusInpaint",
            "inputs": {
                "model": cur_model,
                "patch": ["20", 0],
                "latent": ["5", 2],
            },
        }
        cur_model = ["21", 0]
        latent_ref: list[Any] = ["5", 3]
    else:
        graph["5"] = {
            "class_type": "InpaintModelConditioning",
            "inputs": {
                "positive": ["2", 0],
                "negative": ["3", 0],
                "vae": vae_ref,
                "pixels": ["4", 0],
                "mask": ["4", 1],
                "noise_mask": True,
            },
        }
        latent_ref = ["5", 2]

    pos_cond: list[Any] = ["5", 0]
    neg_cond: list[Any] = ["5", 1]

    if controlnet_name:
        graph["11"] = {
            "class_type": "ControlNetLoader",
            "inputs": {"control_net_name": controlnet_name},
        }
        cn_ref: list[Any] = ["11", 0]
        if "union" in controlnet_name.lower():
            graph["12"] = {
                "class_type": "SetUnionControlNetType",
                "inputs": {
                    "control_net": cn_ref,
                    "type": controlnet_union_type,
                },
            }
            cn_ref = ["12", 0]
        if uploaded_cn_image_name:
            graph["13"] = {
                "class_type": "LoadImage",
                "inputs": {"image": uploaded_cn_image_name},
            }
        else:
            graph["13"] = {
                "class_type": "Canny",
                "inputs": {
                    "image": ["4", 0],
                    "low_threshold": 0.15,
                    "high_threshold": 0.35,
                },
            }
        graph["14"] = {
            "class_type": "ControlNetApplyAdvanced",
            "inputs": {
                "positive": pos_cond,
                "negative": neg_cond,
                "control_net": cn_ref,
                "image": ["13", 0],
                "strength": float(controlnet_strength),
                "start_percent": 0.0,
                "end_percent": float(controlnet_end),
                "vae": vae_ref,
            },
        }
        pos_cond = ["14", 0]
        neg_cond = ["14", 1]

    if ipadapter_name:
        graph["15"] = {
            "class_type": "IPAdapterModelLoader",
            "inputs": {"ipadapter_file": ipadapter_name},
        }
        graph["16"] = {
            "class_type": "CLIPVisionLoader",
            "inputs": {"clip_name": clip_vision_name},
        }
        ip_img_ref: list[Any] = ["4", 0]
        if uploaded_ip_ref_name:
            graph["17"] = {
                "class_type": "LoadImage",
                "inputs": {"image": uploaded_ip_ref_name},
            }
            ip_img_ref = ["17", 0]
        graph["18"] = {
            "class_type": "IPAdapterAdvanced",
            "inputs": {
                "model": cur_model,
                "ipadapter": ["15", 0],
                "image": ip_img_ref,
                "clip_vision": ["16", 0],
                "weight": float(ipadapter_weight),
                "weight_type": "style transfer",
                "combine_embeds": "concat",
                "start_at": 0.0,
                "end_at": 1.0,
                "embeds_scaling": "V only",
            },
        }
        cur_model = ["18", 0]

    if has_diff_diffusion:
        graph["6"] = {
            "class_type": "DifferentialDiffusion",
            "inputs": {"model": cur_model},
        }
        cur_model = ["6", 0]

    graph["7"] = {
        "class_type": "KSampler",
        "inputs": {
            "model": cur_model,
            "positive": pos_cond,
            "negative": neg_cond,
            "latent_image": latent_ref,
            "seed": seed,
            "steps": steps,
            "cfg": cfg,
            "sampler_name": sampler_name,
            "scheduler": scheduler,
            "denoise": denoise,
        },
    }
    graph["8"] = {
        "class_type": "VAEDecode",
        "inputs": {"samples": ["7", 0], "vae": vae_ref},
    }
    graph["9"] = {
        "class_type": "SaveImage",
        "inputs": {"filename_prefix": "bd2_inpaint", "images": ["8", 0]},
    }
    return graph


def _extract_comfy_choices(spec: Any) -> list[str]:
    if isinstance(spec, (list, tuple)) and spec and isinstance(spec[0], (list, tuple)):
        return [str(x) for x in spec[0]]
    return []


def _resolve_comfy_choice(requested: str, choices: list[str]) -> str | None:
    if not choices:
        return None
    if requested in choices:
        return requested
    req_norm = requested.replace("\\", "/").lower()
    for ch in choices:
        if ch.replace("\\", "/").lower() == req_norm:
            return ch
    return None


def _post_comfy_free(base_url: str) -> tuple[int, bytes]:
    raw = json.dumps({"unload_models": True, "free_memory": True}).encode("utf-8")
    req = urllib.request.Request(
        f"{base_url}/free",
        data=raw,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with _open_url(req, timeout=30) as resp:
        return getattr(resp, "status", 200), resp.read()


class GenerationCancelled(RuntimeError):
    """用户手动停止或外部取消生成任务时抛出的受控异常。"""


def interrupt_comfyui(
    comfyui_url: str = DEFAULT_COMFYUI_URL,
    prompt_id: str | None = None,
) -> dict[str, Any]:
    """尽力从 ComfyUI 队列移除指定任务并立即发送 /interrupt 中断正在采样的执行。"""
    base_url = comfyui_url.rstrip("/")
    errors: list[str] = []
    if prompt_id:
        try:
            q_raw = json.dumps({"delete": [str(prompt_id)]}).encode("utf-8")
            q_req = urllib.request.Request(
                f"{base_url}/queue",
                data=q_raw,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with _open_url(q_req, timeout=5):
                pass
        except Exception as exc:
            errors.append(f"queue_delete:{exc}")

    try:
        int_req = urllib.request.Request(
            f"{base_url}/interrupt",
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with _open_url(int_req, timeout=5) as resp:
            status = getattr(resp, "status", 200)
        return {"ok": True, "status": status, "errors": errors}
    except Exception as exc:
        errors.append(f"interrupt:{exc}")
        return {"ok": False, "error": "; ".join(errors)}


def wait_comfyui_idle(
    comfyui_url: str = DEFAULT_COMFYUI_URL,
    timeout_sec: float = 3.0,
) -> bool:
    """短暂等待 ComfyUI running 队列变为空闲（用于取消或收尾后避免新旧采样撞车）。"""
    base_url = comfyui_url.rstrip("/")
    deadline = time.monotonic() + max(0.2, float(timeout_sec))
    while time.monotonic() < deadline:
        try:
            q_info = _http_json(f"{base_url}/queue", timeout=3)
            q_run = q_info.get("queue_running") or []
            if not q_run:
                return True
        except Exception:
            return False
        time.sleep(0.2)
    return False


def free_comfyui_memory(
    comfyui_url: str = DEFAULT_COMFYUI_URL,
    wait_sec: float = 0.8,
) -> dict[str, Any]:
    """通知 ComfyUI 卸载当前常驻模型并清理显存/内存，并等待在途队列排空以确保卸载生效。"""
    base_url = comfyui_url.rstrip("/")
    status, body = _post_comfy_free(base_url)
    if wait_sec > 0:
        # ComfyUI 主循环优先拉取队列、再处理 running，只有全部空闲后才会执行 /free 标志；
        # 若此前刚发生过超时或任务仍在收尾，先等队列空闲再补发一次 /free。
        had_busy = False
        idle_deadline = time.monotonic() + max(5.0, float(wait_sec) * 6.0)
        while time.monotonic() < idle_deadline:
            try:
                q_info = _http_json(f"{base_url}/queue", timeout=5)
                q_run = q_info.get("queue_running") or []
                q_pend = q_info.get("queue_pending") or []
                if not q_run and not q_pend:
                    break
                had_busy = True
            except Exception:
                break
            time.sleep(0.25)
        if had_busy:
            try:
                status, body = _post_comfy_free(base_url)
            except Exception:
                pass
        time.sleep(float(wait_sec))
    parsed: Any = None
    if body and body.strip():
        try:
            parsed = json.loads(body.decode("utf-8"))
        except Exception:
            parsed = body.decode("utf-8", errors="replace")
    return {"ok": True, "status": status, "response": parsed}


def _is_interrupted_status(status: dict[str, Any]) -> bool:
    if not isinstance(status, dict):
        return False
    for msg in status.get("messages") or []:
        if isinstance(msg, (list, tuple)) and msg and str(msg[0]) == "execution_interrupted":
            return True
    return False


def _submit_and_fetch_comfy_image(
    base_url: str,
    graph: dict[str, Any],
    timeout_sec: int,
    save_node_id: str = "9",
    cancel_event: threading.Event | None = None,
    on_prompt_queued: Callable[[str], None] | None = None,
) -> Image.Image:
    if cancel_event is not None and cancel_event.is_set():
        raise GenerationCancelled("已手动停止生成")

    client_id = uuid.uuid4().hex
    queued = _http_json(f"{base_url}/prompt", {"prompt": graph, "client_id": client_id}, timeout=30)
    prompt_id = queued["prompt_id"]
    if on_prompt_queued is not None:
        try:
            on_prompt_queued(str(prompt_id))
        except Exception:
            pass

    if cancel_event is not None and cancel_event.is_set():
        interrupt_comfyui(base_url, prompt_id=str(prompt_id))
        raise GenerationCancelled("已手动停止生成")

    deadline = time.monotonic() + timeout_sec
    history_entry: dict[str, Any] | None = None
    while time.monotonic() < deadline:
        if cancel_event is not None and cancel_event.is_set():
            interrupt_comfyui(base_url, prompt_id=str(prompt_id))
            raise GenerationCancelled("已手动停止生成")
        hist = _http_json(f"{base_url}/history/{prompt_id}", timeout=15)
        if prompt_id in hist:
            history_entry = hist[prompt_id]
            status = history_entry.get("status", {})
            if _is_interrupted_status(status):
                raise GenerationCancelled("已手动停止生成")
            if status.get("status_str") == "error":
                if cancel_event is not None and cancel_event.is_set():
                    raise GenerationCancelled("已手动停止生成")
                raise RuntimeError(f"ComfyUI execution failed: {status}")
            if history_entry.get("outputs"):
                break
            if cancel_event is not None and cancel_event.is_set():
                interrupt_comfyui(base_url, prompt_id=str(prompt_id))
                raise GenerationCancelled("已手动停止生成")
        if cancel_event is not None:
            if cancel_event.wait(0.35):
                interrupt_comfyui(base_url, prompt_id=str(prompt_id))
                raise GenerationCancelled("已手动停止生成")
        else:
            time.sleep(0.5)

    if cancel_event is not None and cancel_event.is_set():
        interrupt_comfyui(base_url, prompt_id=str(prompt_id))
        raise GenerationCancelled("已手动停止生成")

    if not history_entry or not history_entry.get("outputs"):
        interrupt_comfyui(base_url, prompt_id=str(prompt_id))
        raise TimeoutError(f"ComfyUI prompt {prompt_id} timed out after {timeout_sec}s")

    out_images = history_entry["outputs"].get(save_node_id, {}).get("images", [])
    if not out_images:
        if cancel_event is not None and cancel_event.is_set():
            raise GenerationCancelled("已手动停止生成")
        raise RuntimeError(f"No output images returned by ComfyUI for {prompt_id}")

    img_meta = out_images[0]
    qs = urllib.parse.urlencode(
        {
            "filename": img_meta["filename"],
            "subfolder": img_meta.get("subfolder", ""),
            "type": img_meta.get("type", "output"),
        }
    )
    with _open_url(f"{base_url}/view?{qs}", timeout=30) as resp:
        raw_png = resp.read()

    with Image.open(io.BytesIO(raw_png)) as gen_im:
        return gen_im.convert("RGB")


def _prepare_qwen_reference_rgb(ref_path: str | Path) -> Image.Image:
    """将参考图规范为不透明白底 RGB；透明小部件自动裁剪并白底居中放大至 >=512 边长以便 Qwen 识别细节。"""
    with Image.open(ref_path) as im:
        rgba = im.convert("RGBA")
        alpha = rgba.getchannel("A")
        min_a, _max_a = alpha.getextrema()
        if min_a < 250:
            bbox = alpha.getbbox() or (0, 0, rgba.width, rgba.height)
            cropped = rgba.crop(bbox)
            cw, ch = cropped.size
            pad = max(8, int(round(max(cw, ch) * 0.12)))
            canvas = Image.new("RGBA", (cw + pad * 2, ch + pad * 2), (255, 255, 255, 255))
            canvas.paste(cropped, (pad, pad), cropped)
            rgb = canvas.convert("RGB")
            cur_max = max(rgb.size)
            if 0 < cur_max < 512:
                scale = 512.0 / float(cur_max)
                nw = max(1, int(round(rgb.width * scale)))
                nh = max(1, int(round(rgb.height * scale)))
                rgb = rgb.resize((nw, nh), Image.Resampling.LANCZOS)
            return rgb
        return rgba.convert("RGB")


def _build_comfy_qwen21_edit_prompt(
    uploaded_image_name: str,
    unet_name: str = DEFAULT_QWEN21_MODEL,
    clip_name: str = DEFAULT_QWEN21_CLIP,
    vae_name: str = DEFAULT_QWEN21_VAE,
    prompt_text: str = "",
    negative_text: str = "",
    steps: int = 8,
    cfg: float = 1.0,
    sampler_name: str = "euler",
    scheduler: str = "simple",
    seed: int = 42,
    resolution: int = 1024,
    lora_name: str | None = None,
    lora_strength: float = 1.0,
    use_flux_sampling: bool = True,
    flux_max_shift: float = 0.6935483870967742,
    flux_base_shift: float = 0.5,
    use_cache: bool = True,
    cache_device: str = "auto",
    cache_dtype: str = "default",
    extra_uploaded_image_names: list[str] | None = None,
) -> dict[str, Any]:
    """构建 ComfyUI v0.48.0 原生 Qwen-Image-2.1 指令编辑节点图。"""
    cfg_val = float(cfg)
    eff_neg = negative_text if negative_text is not None else ""
    if cfg_val > 1.0 and not eff_neg.strip():
        eff_neg = " "

    res_val = max(256, min(2048, int(round(int(resolution) / 32) * 32)))
    graph: dict[str, Any] = {
        "1": {
            "class_type": "UNETLoader",
            "inputs": {"unet_name": unet_name, "weight_dtype": "default"},
        },
        "2": {
            "class_type": "CLIPLoader",
            "inputs": {"clip_name": clip_name, "type": "qwen_image", "device": "default"},
        },
        "3": {
            "class_type": "VAELoader",
            "inputs": {"vae_name": vae_name},
        },
        "4": {
            "class_type": "LoadImage",
            "inputs": {"image": uploaded_image_name},
        },
    }

    cur_model: list[Any] = ["1", 0]
    if lora_name:
        graph["10"] = {
            "class_type": "LoraLoaderModelOnly",
            "inputs": {
                "model": cur_model,
                "lora_name": lora_name,
                "strength_model": float(lora_strength),
            },
        }
        cur_model = ["10", 0]

    if use_cache:
        graph["11"] = {
            "class_type": "QwenImage21Cache",
            "inputs": {
                "model": cur_model,
                "device": cache_device,
                "dtype": cache_dtype,
            },
        }
        cur_model = ["11", 0]

    if use_flux_sampling:
        graph["12"] = {
            "class_type": "ModelSamplingFlux",
            "inputs": {
                "model": cur_model,
                "max_shift": float(flux_max_shift),
                "base_shift": float(flux_base_shift),
                "width": res_val,
                "height": res_val,
            },
        }
        cur_model = ["12", 0]

    graph["5"] = {
        "class_type": "TextEncodeQwenImage21",
        "inputs": {
            "clip": ["2", 0],
            "vae": ["3", 0],
            "prompt": prompt_text,
            "negative_prompt": eff_neg,
            "resolution": res_val,
            "images.image_1": ["4", 0],
        },
    }
    for idx, extra_name in enumerate(extra_uploaded_image_names or [], start=2):
        clean_extra = str(extra_name or "").strip()
        if not clean_extra:
            continue
        node_id = str(12 + idx)
        graph[node_id] = {
            "class_type": "LoadImage",
            "inputs": {"image": clean_extra},
        }
        graph["5"]["inputs"][f"images.image_{idx}"] = [node_id, 0]
    graph["7"] = {
        "class_type": "KSampler",
        "inputs": {
            "model": cur_model,
            "positive": ["5", 0],
            "negative": ["5", 1],
            "latent_image": ["5", 2],
            "seed": int(seed),
            "steps": int(steps),
            "cfg": cfg_val,
            "sampler_name": sampler_name,
            "scheduler": scheduler,
            "denoise": 1.0,
        },
    }
    graph["8"] = {
        "class_type": "VAEDecode",
        "inputs": {"samples": ["7", 0], "vae": ["3", 0]},
    }
    graph["9"] = {
        "class_type": "SaveImage",
        "inputs": {"filename_prefix": "bd2_qwen21", "images": ["8", 0]},
    }
    return graph


def _execute_comfy_qwen21_edit_graph(
    source_rgb: Image.Image,
    prompt_text: str,
    negative_text: str = "",
    unet_name: str = DEFAULT_QWEN21_MODEL,
    clip_name: str = DEFAULT_QWEN21_CLIP,
    vae_name: str = DEFAULT_QWEN21_VAE,
    steps: int = 8,
    cfg: float = 1.0,
    sampler_name: str = "euler",
    scheduler: str = "simple",
    seed: int = 42,
    resolution: int = 1024,
    lora_name: str | None = None,
    lora_strength: float = 1.0,
    use_flux_sampling: bool = True,
    comfyui_url: str = DEFAULT_COMFYUI_URL,
    timeout_sec: int = 300,
    cancel_event: threading.Event | None = None,
    on_prompt_queued: Callable[[str], None] | None = None,
    ref_image_path: str | Path | None = None,
) -> Image.Image:
    if cancel_event is not None and cancel_event.is_set():
        raise GenerationCancelled("已手动停止生成")
    base_url = comfyui_url.rstrip("/")
    unet_info = _http_json(f"{base_url}/object_info/UNETLoader", timeout=15)
    clip_info = _http_json(f"{base_url}/object_info/CLIPLoader", timeout=15)
    vae_info = _http_json(f"{base_url}/object_info/VAELoader", timeout=15)
    qwen_enc_info = _http_json(f"{base_url}/object_info/TextEncodeQwenImage21", timeout=15)
    if "TextEncodeQwenImage21" not in qwen_enc_info:
        raise RuntimeError("当前 ComfyUI 缺少 TextEncodeQwenImage21 节点，请先升级 ComfyUI")

    unet_choices = _extract_comfy_choices(
        unet_info.get("UNETLoader", {}).get("input", {}).get("required", {}).get("unet_name")
    )
    resolved_unet = _resolve_comfy_choice(unet_name, unet_choices)
    if not resolved_unet:
        raise RuntimeError(f"ComfyUI 未检测到 Qwen-Image-2.1 主模型：{unet_name}（请确认已放入 models/diffusion_models/ 并刷新/重启 ComfyUI）")

    clip_choices = _extract_comfy_choices(
        clip_info.get("CLIPLoader", {}).get("input", {}).get("required", {}).get("clip_name")
    )
    resolved_clip = _resolve_comfy_choice(clip_name, clip_choices)
    if not resolved_clip:
        raise RuntimeError(f"ComfyUI 未检测到 Qwen3-VL 文本编码器：{clip_name}（请放入 models/text_encoders/）")

    vae_choices = _extract_comfy_choices(
        vae_info.get("VAELoader", {}).get("input", {}).get("required", {}).get("vae_name")
    )
    resolved_vae = _resolve_comfy_choice(vae_name, vae_choices)
    if not resolved_vae:
        raise RuntimeError(f"ComfyUI 未检测到 Qwen-Image-2.1 VAE：{vae_name}（请放入 models/vae/）")

    resolved_lora: str | None = None
    if lora_name:
        lora_info = _http_json(f"{base_url}/object_info/LoraLoaderModelOnly", timeout=15)
        lora_choices = _extract_comfy_choices(
            lora_info.get("LoraLoaderModelOnly", {}).get("input", {}).get("required", {}).get("lora_name")
        )
        resolved_lora = _resolve_comfy_choice(lora_name, lora_choices)
        if not resolved_lora:
            raise RuntimeError(f"ComfyUI 未检测到 Qwen Turbo LoRA：{lora_name}（请放入 models/loras/）")

    use_cache = False
    try:
        cache_info = _http_json(f"{base_url}/object_info/QwenImage21Cache", timeout=10)
        use_cache = "QwenImage21Cache" in cache_info
    except Exception:
        use_cache = False

    # 传给 Qwen-Image-2.1 必须是不透明 RGB 参考图，绝不能把局部重绘掩码当作 Alpha 透明洞传入
    opaque_rgb = source_rgb.convert("RGB")
    buf = io.BytesIO()
    opaque_rgb.save(buf, "PNG")
    upload_name = f"bd2_qwen_{uuid.uuid4().hex[:8]}.png"
    up_res = _http_multipart_upload(f"{base_url}/upload/image", "image", upload_name, buf.getvalue())
    remote_name = up_res.get("name", upload_name)

    extra_names: list[str] = []
    if ref_image_path:
        rp = Path(ref_image_path)
        if rp.is_file():
            ref_rgb = _prepare_qwen_reference_rgb(rp)
            rbuf = io.BytesIO()
            ref_rgb.save(rbuf, "PNG")
            ref_upload_name = f"bd2_qwen_ref_{uuid.uuid4().hex[:8]}.png"
            ref_up_res = _http_multipart_upload(
                f"{base_url}/upload/image", "image", ref_upload_name, rbuf.getvalue()
            )
            extra_names.append(ref_up_res.get("name", ref_upload_name))

    graph = _build_comfy_qwen21_edit_prompt(
        uploaded_image_name=remote_name,
        unet_name=resolved_unet,
        clip_name=resolved_clip,
        vae_name=resolved_vae,
        prompt_text=prompt_text,
        negative_text=negative_text,
        steps=steps,
        cfg=cfg,
        sampler_name=sampler_name,
        scheduler=scheduler,
        seed=seed,
        resolution=resolution,
        lora_name=resolved_lora,
        lora_strength=lora_strength,
        use_flux_sampling=use_flux_sampling,
        use_cache=use_cache,
        extra_uploaded_image_names=extra_names or None,
    )
    return _submit_and_fetch_comfy_image(
        base_url,
        graph,
        timeout_sec=timeout_sec,
        cancel_event=cancel_event,
        on_prompt_queued=on_prompt_queued,
    )


def _execute_comfy_inpaint_graph(
    upload_rgba: Image.Image,
    prompt_text: str,
    negative_text: str,
    checkpoint: str = DEFAULT_CHECKPOINT,
    denoise: float = 0.72,
    steps: int = 24,
    cfg: float = 5.5,
    sampler_name: str = "dpmpp_2m",
    scheduler: str = "karras",
    seed: int = 42,
    comfyui_url: str = DEFAULT_COMFYUI_URL,
    timeout_sec: int = 180,
    lora_name: str | None = None,
    lora_strength: float = 0.8,
    controlnet_name: str | None = None,
    controlnet_strength: float = 0.65,
    controlnet_end: float = 0.80,
    ipadapter_name: str | None = None,
    clip_vision_name: str = DEFAULT_CLIP_VISION,
    ipadapter_weight: float = 0.55,
    ipadapter_ref_path: str | Path | None = None,
    controlnet_union_type: str = "canny/lineart/anime_lineart/mlsd",
    controlnet_guide_img: Image.Image | None = None,
    fooocus_head_name: str | None = None,
    fooocus_patch_name: str | None = None,
    cancel_event: threading.Event | None = None,
    on_prompt_queued: Callable[[str], None] | None = None,
) -> Image.Image:
    if cancel_event is not None and cancel_event.is_set():
        raise GenerationCancelled("已手动停止生成")
    base_url = comfyui_url.rstrip("/")
    obj_info = _http_json(f"{base_url}/object_info/DifferentialDiffusion", timeout=15)
    has_diff_diffusion = "DifferentialDiffusion" in obj_info

    eff_fooocus_head = fooocus_head_name
    eff_fooocus_patch = fooocus_patch_name
    if eff_fooocus_head and eff_fooocus_patch:
        try:
            a_info = _http_json(f"{base_url}/object_info/INPAINT_ApplyFooocusInpaint", timeout=10)
            l_info = _http_json(f"{base_url}/object_info/INPAINT_LoadFooocusInpaint", timeout=10)
            v_info = _http_json(f"{base_url}/object_info/INPAINT_VAEEncodeInpaintConditioning", timeout=10)
            if (
                "INPAINT_ApplyFooocusInpaint" not in a_info
                or "INPAINT_LoadFooocusInpaint" not in l_info
                or "INPAINT_VAEEncodeInpaintConditioning" not in v_info
            ):
                eff_fooocus_head = None
                eff_fooocus_patch = None
            else:
                req_inputs = (
                    l_info["INPAINT_LoadFooocusInpaint"]
                    .get("input", {})
                    .get("required", {})
                )
                head_choices = _extract_comfy_choices(req_inputs.get("head"))
                patch_choices = _extract_comfy_choices(req_inputs.get("patch"))
                resolved_head = _resolve_comfy_choice(eff_fooocus_head, head_choices)
                resolved_patch = _resolve_comfy_choice(eff_fooocus_patch, patch_choices)
                if not resolved_head or not resolved_patch:
                    eff_fooocus_head = None
                    eff_fooocus_patch = None
                else:
                    eff_fooocus_head = resolved_head
                    eff_fooocus_patch = resolved_patch
        except Exception:
            eff_fooocus_head = None
            eff_fooocus_patch = None

    buf = io.BytesIO()
    upload_rgba.save(buf, "PNG")
    upload_name = f"bd2_in_{uuid.uuid4().hex[:8]}.png"
    up_res = _http_multipart_upload(f"{base_url}/upload/image", "image", upload_name, buf.getvalue())
    remote_name = up_res.get("name", upload_name)

    remote_cn_name: str | None = None
    if controlnet_name and controlnet_guide_img is not None:
        cn_buf = io.BytesIO()
        controlnet_guide_img.convert("RGB").save(cn_buf, "PNG")
        cn_up_name = f"bd2_cn_{uuid.uuid4().hex[:8]}.png"
        cn_res = _http_multipart_upload(f"{base_url}/upload/image", "image", cn_up_name, cn_buf.getvalue())
        remote_cn_name = cn_res.get("name", cn_up_name)

    remote_ip_ref_name: str | None = None
    if ipadapter_name and ipadapter_ref_path:
        ref_bytes = _prepare_ipadapter_ref_png(ipadapter_ref_path)
        ref_up_name = f"bd2_ref_{uuid.uuid4().hex[:8]}.png"
        ref_res = _http_multipart_upload(f"{base_url}/upload/image", "image", ref_up_name, ref_bytes)
        remote_ip_ref_name = ref_res.get("name", ref_up_name)

    graph = _build_comfy_inpaint_prompt(
        uploaded_image_name=remote_name,
        checkpoint=checkpoint,
        prompt_text=prompt_text,
        negative_text=negative_text,
        denoise=denoise,
        steps=steps,
        cfg=cfg,
        sampler_name=sampler_name,
        scheduler=scheduler,
        seed=seed,
        has_diff_diffusion=has_diff_diffusion,
        lora_name=lora_name,
        lora_strength=lora_strength,
        controlnet_name=controlnet_name,
        controlnet_strength=controlnet_strength,
        controlnet_end=controlnet_end,
        ipadapter_name=ipadapter_name,
        clip_vision_name=clip_vision_name,
        ipadapter_weight=ipadapter_weight,
        uploaded_ip_ref_name=remote_ip_ref_name,
        controlnet_union_type=controlnet_union_type,
        uploaded_cn_image_name=remote_cn_name,
        fooocus_head_name=eff_fooocus_head,
        fooocus_patch_name=eff_fooocus_patch,
    )
    return _submit_and_fetch_comfy_image(
        base_url,
        graph,
        timeout_sec=timeout_sec,
        cancel_event=cancel_event,
        on_prompt_queued=on_prompt_queued,
    )


def _prepare_canvas_inpaint_pair(
    src_rgba: Image.Image,
    raw_mask_l: Image.Image,
    erode_px: int = 1,
    feather_px: int = 3,
    sketch_paint_rgba: Image.Image | None = None,
) -> tuple[Image.Image, Image.Image, Image.Image]:
    """为整块合成画布（如 1024x1024）生成 ComfyUI 上传图（alpha 取反掩码）与羽化掩码。"""
    w, h = src_rgba.size
    mask_l = raw_mask_l.convert("L")
    if mask_l.size != (w, h):
        mask_l = mask_l.resize((w, h), Image.Resampling.BILINEAR)
    if erode_px > 0:
        mask_l = mask_l.filter(ImageFilter.MinFilter(erode_px * 2 + 1))
    if feather_px > 0:
        mask_l = mask_l.filter(ImageFilter.GaussianBlur(feather_px))
    # 羽化仅做内羽化，不溢出原始多部件外框边界
    mask_l = ImageChops.darker(mask_l, raw_mask_l.convert("L"))

    bg_rgb = _mean_edge_color(src_rgba)
    orig_bg_rgb = Image.new("RGB", (w, h), bg_rgb)
    orig_bg_rgb.paste(src_rgba.convert("RGB"), (0, 0), src_rgba.getchannel("A"))

    inpaint_bg = orig_bg_rgb.copy()
    if sketch_paint_rgba is not None:
        sp = sketch_paint_rgba.convert("RGBA")
        if sp.size != (w, h):
            sp = sp.resize((w, h), Image.Resampling.LANCZOS)
        sp_alpha = ImageChops.darker(sp.getchannel("A"), raw_mask_l.convert("L"))
        inpaint_bg.paste(sp.convert("RGB"), (0, 0), sp_alpha)

    inv_alpha = mask_l.point(lambda m: 255 - m, mode="L")
    upload_rgba = inpaint_bg.convert("RGBA")
    upload_rgba.putalpha(inv_alpha)
    return upload_rgba, mask_l, orig_bg_rgb


def inpaint_canvas_image(
    src_img_path: str | Path,
    mask_img_path: str | Path,
    prompt_text: str,
    negative_text: str = "blurry, lowres, watermark, text, monochrome, greyscale, artifacts, jpeg artifacts",
    out_path: str | Path | None = None,
    out_mask_path: str | Path | None = None,
    checkpoint: str = DEFAULT_CHECKPOINT,
    denoise: float = 0.72,
    steps: int = 24,
    cfg: float = 5.5,
    sampler_name: str = "dpmpp_2m",
    scheduler: str = "karras",
    seed: int = 42,
    comfyui_url: str = DEFAULT_COMFYUI_URL,
    timeout_sec: int = 180,
    erode_px: int = 1,
    feather_px: int = 3,
    lora_name: str | None = None,
    lora_strength: float = 0.8,
    controlnet_name: str | None = None,
    controlnet_strength: float = 0.65,
    controlnet_end: float = 0.80,
    ipadapter_name: str | None = None,
    clip_vision_name: str = DEFAULT_CLIP_VISION,
    ipadapter_weight: float = 0.55,
    ipadapter_ref_path: str | Path | None = None,
    sketch_paint_path: str | Path | None = None,
    sketch_line_path: str | Path | None = None,
    controlnet_union_type: str = "canny/lineart/anime_lineart/mlsd",
    color_match: bool = True,
    color_match_ref_path: str | Path | None = None,
    fooocus_head_name: str | None = None,
    fooocus_patch_name: str | None = None,
    engine: str = "sdxl",
    qwen_model: str | None = None,
    qwen_clip: str | None = None,
    qwen_vae: str | None = None,
    qwen_use_flux_sampling: bool = True,
    cancel_event: threading.Event | None = None,
    on_prompt_queued: Callable[[str], None] | None = None,
    qwen_ref_path: str | Path | None = None,
) -> Path:
    """对已包含周边上下文的 1024x1024 合成画布直接局部重绘并保留羽化混合结果。"""
    if cancel_event is not None and cancel_event.is_set():
        raise GenerationCancelled("已手动停止生成")
    eff_engine = (engine or "sdxl").strip().lower()
    if eff_engine not in ("sdxl", "qwen21"):
        raise ValueError(f"Unsupported generation engine: {engine!r}")
    if seed < 0:
        seed = random.randint(1, 2_000_000_000)
    with Image.open(src_img_path) as sim, Image.open(mask_img_path) as mim:
        src_rgba = sim.convert("RGBA")
        raw_mask_l = mim.convert("L")

    sketch_paint_rgba = _load_optional_rgba(sketch_paint_path)
    sketch_line_rgba = None if eff_engine == "qwen21" else _load_optional_rgba(sketch_line_path)
    cn_guide_img = (
        _build_sketch_line_control_image(sketch_line_rgba, src_rgba.size, box=None)
        if sketch_line_rgba is not None
        else None
    )

    upload_rgba, feathered_mask, bg_rgb_img = _prepare_canvas_inpaint_pair(
        src_rgba,
        raw_mask_l,
        erode_px=erode_px,
        feather_px=feather_px,
        sketch_paint_rgba=sketch_paint_rgba,
    )
    if out_mask_path is not None:
        om = Path(out_mask_path).resolve()
        om.parent.mkdir(parents=True, exist_ok=True)
        feathered_mask.save(om, "PNG")

    if eff_engine == "qwen21":
        gen_rgb = _execute_comfy_qwen21_edit_graph(
            source_rgb=upload_rgba.convert("RGB"),
            prompt_text=prompt_text,
            negative_text=negative_text,
            unet_name=qwen_model or DEFAULT_QWEN21_MODEL,
            clip_name=qwen_clip or DEFAULT_QWEN21_CLIP,
            vae_name=qwen_vae or DEFAULT_QWEN21_VAE,
            steps=steps,
            cfg=cfg,
            sampler_name=sampler_name,
            scheduler=scheduler,
            seed=seed,
            resolution=max(src_rgba.size),
            lora_name=lora_name,
            lora_strength=lora_strength,
            use_flux_sampling=qwen_use_flux_sampling,
            comfyui_url=comfyui_url,
            timeout_sec=max(int(timeout_sec), 300),
            cancel_event=cancel_event,
            on_prompt_queued=on_prompt_queued,
            ref_image_path=qwen_ref_path,
        )
    else:
        gen_rgb = _execute_comfy_inpaint_graph(
            upload_rgba=upload_rgba,
            prompt_text=prompt_text,
            negative_text=negative_text,
            checkpoint=checkpoint,
            denoise=denoise,
            steps=steps,
            cfg=cfg,
            sampler_name=sampler_name,
            scheduler=scheduler,
            seed=seed,
            comfyui_url=comfyui_url,
            timeout_sec=timeout_sec,
            lora_name=lora_name,
            lora_strength=lora_strength,
            controlnet_name=controlnet_name,
            controlnet_strength=controlnet_strength,
            controlnet_end=controlnet_end,
            ipadapter_name=ipadapter_name,
            clip_vision_name=clip_vision_name,
            ipadapter_weight=ipadapter_weight,
            ipadapter_ref_path=ipadapter_ref_path,
            controlnet_union_type=controlnet_union_type,
            controlnet_guide_img=cn_guide_img,
            fooocus_head_name=fooocus_head_name,
            fooocus_patch_name=fooocus_patch_name,
            cancel_event=cancel_event,
            on_prompt_queued=on_prompt_queued,
        )
    if gen_rgb.size != src_rgba.size:
        gen_rgb = gen_rgb.resize(src_rgba.size, Image.Resampling.LANCZOS)
    if color_match:
        cm_ref_rgba = _load_optional_rgba(color_match_ref_path)
        gen_rgb = _match_border_color_rgb(
            gen_rgb,
            bg_rgb_img,
            feathered_mask,
            ref_valid_l=src_rgba.getchannel("A"),
            ref_rgba_override=cm_ref_rgba,
        )

    merged_rgb = bg_rgb_img.copy()
    merged_rgb.paste(gen_rgb, (0, 0), feathered_mask)
    final_rgba = merged_rgb.convert("RGBA")
    final_rgba.putalpha(ImageChops.lighter(src_rgba.getchannel("A"), feathered_mask))
    final_rgba = clean_straight_alpha(final_rgba)

    out_file = Path(out_path).resolve() if out_path is not None else Path(src_img_path).with_name("box_edited.png")
    out_file.parent.mkdir(parents=True, exist_ok=True)
    final_rgba.save(out_file, "PNG")
    return out_file


def inpaint_region(
    meta_path: str | Path,
    prompt_text: str,
    negative_text: str = "blurry, lowres, watermark, text, monochrome, greyscale, artifacts, jpeg artifacts",
    out_path: str | Path | None = None,
    mask_path: str | Path | None = None,
    checkpoint: str = DEFAULT_CHECKPOINT,
    denoise: float = 0.72,
    steps: int = 24,
    cfg: float = 5.5,
    sampler_name: str = "dpmpp_2m",
    scheduler: str = "karras",
    seed: int = 42,
    comfyui_url: str = DEFAULT_COMFYUI_URL,
    timeout_sec: int = 180,
    erode_px: int = 2,
    feather_px: int = 2,
    lora_name: str | None = None,
    lora_strength: float = 0.8,
    controlnet_name: str | None = None,
    controlnet_strength: float = 0.65,
    controlnet_end: float = 0.80,
    ipadapter_name: str | None = None,
    clip_vision_name: str = DEFAULT_CLIP_VISION,
    ipadapter_weight: float = 0.55,
    ipadapter_ref_path: str | Path | None = None,
    context_bg_path: str | Path | None = None,
    context_target_ratio: float = 0.62,
    expand_to_polygon: bool = False,
    sketch_paint_path: str | Path | None = None,
    sketch_line_path: str | Path | None = None,
    controlnet_union_type: str = "canny/lineart/anime_lineart/mlsd",
    color_match: bool = True,
    color_match_ref_path: str | Path | None = None,
    fooocus_head_name: str | None = None,
    fooocus_patch_name: str | None = None,
    base_image_path: str | Path | None = None,
    engine: str = "sdxl",
    qwen_model: str | None = None,
    qwen_clip: str | None = None,
    qwen_vae: str | None = None,
    qwen_use_flux_sampling: bool = True,
    cancel_event: threading.Event | None = None,
    on_prompt_queued: Callable[[str], None] | None = None,
    qwen_ref_path: str | Path | None = None,
) -> Path:
    """调用本地 ComfyUI API 对拆出的 Region 执行局部重绘，并还原原图尺寸与 Alpha 轮廓。"""
    if cancel_event is not None and cancel_event.is_set():
        raise GenerationCancelled("已手动停止生成")
    eff_engine = (engine or "sdxl").strip().lower()
    if eff_engine not in ("sdxl", "qwen21"):
        raise ValueError(f"Unsupported generation engine: {engine!r}")
    if seed < 0:
        seed = random.randint(1, 2_000_000_000)

    mp = Path(meta_path).resolve()
    meta = json.loads(mp.read_text(encoding="utf-8"))
    src_img_path = Path(base_image_path).resolve() if base_image_path else Path(meta["image_file"])
    silhouette_mask_path = Path(meta["mask_file"])
    custom_mask_path = Path(mask_path) if mask_path else None

    with Image.open(src_img_path) as im:
        upright_rgba = im.convert("RGBA")
    target_w, target_h = int(meta["w"]), int(meta["h"])
    if upright_rgba.size != (target_w, target_h):
        upright_rgba = upright_rgba.resize((target_w, target_h), Image.Resampling.LANCZOS)
    with Image.open(silhouette_mask_path) as sm:
        silhouette_mask_l = sm.convert("L")
    if silhouette_mask_l.size != upright_rgba.size:
        silhouette_mask_l = silhouette_mask_l.resize(upright_rgba.size, Image.Resampling.NEAREST)
    if base_image_path:
        silhouette_mask_l = ImageChops.lighter(silhouette_mask_l, upright_rgba.getchannel("A"))

    poly_boundary: Image.Image | None = None
    if expand_to_polygon:
        poly_boundary = _resolve_pack_boundary_mask(meta, upright_rgba.width, upright_rgba.height)
        if poly_boundary is not None:
            silhouette_mask_l = ImageChops.lighter(silhouette_mask_l, poly_boundary)

    if custom_mask_path is not None:
        with Image.open(custom_mask_path) as cm:
            inpaint_mask_l = cm.convert("L")
        if inpaint_mask_l.size != upright_rgba.size:
            inpaint_mask_l = inpaint_mask_l.resize(upright_rgba.size, Image.Resampling.BILINEAR)
    else:
        inpaint_mask_l = silhouette_mask_l

    context_bg_rgba: Image.Image | None = None
    target_ratio = 0.72
    if context_bg_path:
        cp = Path(context_bg_path)
        if cp.is_file():
            with Image.open(cp) as cim:
                context_bg_rgba = cim.convert("RGBA")
            target_ratio = float(context_target_ratio)

    sketch_paint_rgba = _load_optional_rgba(sketch_paint_path)
    sketch_line_rgba = None if eff_engine == "qwen21" else _load_optional_rgba(sketch_line_path)

    upload_rgba, debug_mask, box = _prepare_inpaint_square(
        upright_rgba,
        silhouette_mask_l=silhouette_mask_l,
        inpaint_mask_l=inpaint_mask_l,
        erode_px=erode_px,
        feather_px=feather_px,
        context_bg_rgba=context_bg_rgba,
        target_ratio=target_ratio,
        sketch_paint_rgba=sketch_paint_rgba,
    )
    cn_guide_img = (
        _build_sketch_line_control_image(sketch_line_rgba, upload_rgba.size, box=box)
        if sketch_line_rgba is not None
        else None
    )
    debug_input_path = mp.with_name(f"{mp.stem.replace('_meta', '')}_comfy_input.png")
    debug_mask_path = mp.with_name(f"{mp.stem.replace('_meta', '')}_comfy_mask.png")
    upload_rgba.save(debug_input_path, "PNG")
    debug_mask.save(debug_mask_path, "PNG")

    if eff_engine == "qwen21":
        gen_rgb = _execute_comfy_qwen21_edit_graph(
            source_rgb=upload_rgba.convert("RGB"),
            prompt_text=prompt_text,
            negative_text=negative_text,
            unet_name=qwen_model or DEFAULT_QWEN21_MODEL,
            clip_name=qwen_clip or DEFAULT_QWEN21_CLIP,
            vae_name=qwen_vae or DEFAULT_QWEN21_VAE,
            steps=steps,
            cfg=cfg,
            sampler_name=sampler_name,
            scheduler=scheduler,
            seed=seed,
            resolution=max(upload_rgba.size),
            lora_name=lora_name,
            lora_strength=lora_strength,
            use_flux_sampling=qwen_use_flux_sampling,
            comfyui_url=comfyui_url,
            timeout_sec=max(int(timeout_sec), 300),
            cancel_event=cancel_event,
            on_prompt_queued=on_prompt_queued,
            ref_image_path=qwen_ref_path,
        )
    else:
        gen_rgb = _execute_comfy_inpaint_graph(
            upload_rgba=upload_rgba,
            prompt_text=prompt_text,
            negative_text=negative_text,
            checkpoint=checkpoint,
            denoise=denoise,
            steps=steps,
            cfg=cfg,
            sampler_name=sampler_name,
            scheduler=scheduler,
            seed=seed,
            comfyui_url=comfyui_url,
            timeout_sec=timeout_sec,
            lora_name=lora_name,
            lora_strength=lora_strength,
            controlnet_name=controlnet_name,
            controlnet_strength=controlnet_strength,
            controlnet_end=controlnet_end,
            ipadapter_name=ipadapter_name,
            clip_vision_name=clip_vision_name,
            ipadapter_weight=ipadapter_weight,
            ipadapter_ref_path=ipadapter_ref_path,
            controlnet_union_type=controlnet_union_type,
            controlnet_guide_img=cn_guide_img,
            fooocus_head_name=fooocus_head_name,
            fooocus_patch_name=fooocus_patch_name,
            cancel_event=cancel_event,
            on_prompt_queued=on_prompt_queued,
        )

    if color_match:
        ref_valid_l = Image.new("L", upload_rgba.size, 0)
        if context_bg_rgba is not None:
            ctx_a = context_bg_rgba.getchannel("A")
            if ctx_a.size != upload_rgba.size:
                ctx_a = ctx_a.resize(upload_rgba.size, Image.Resampling.LANCZOS)
            ref_valid_l = ImageChops.lighter(ref_valid_l, ctx_a)
        sil_resized = silhouette_mask_l.resize((box["rw"], box["rh"]), Image.Resampling.BILINEAR)
        sil_layer = Image.new("L", upload_rgba.size, 0)
        sil_layer.paste(sil_resized, (box["ox"], box["oy"]))
        ref_valid_l = ImageChops.lighter(ref_valid_l, sil_layer)
        gen_rgb = _match_border_color_rgb(
            gen_rgb,
            upload_rgba.convert("RGB"),
            debug_mask,
            ref_valid_l=ref_valid_l,
        )

    cropped = gen_rgb.crop((box["ox"], box["oy"], box["ox"] + box["rw"], box["oy"] + box["rh"]))
    restored_rgb = cropped.resize((box["orig_w"], box["orig_h"]), Image.Resampling.LANCZOS)

    # 仅按 inpaint_mask_l 写回重绘像素；未选中区域 100% 保持原图 RGB，防止自定义局部掩码被背景覆盖
    merged_rgb = upright_rgba.convert("RGB")
    merged_rgb.paste(restored_rgb, (0, 0), inpaint_mask_l)

    final_rgba = merged_rgb.convert("RGBA")
    out_alpha = upright_rgba.getchannel("A")
    if expand_to_polygon and poly_boundary is not None:
        out_alpha = ImageChops.lighter(out_alpha, ImageChops.darker(inpaint_mask_l, poly_boundary))
    final_rgba.putalpha(out_alpha)
    final_rgba = clean_straight_alpha(final_rgba)

    if out_path is None:
        base_stem = mp.stem[:-5] if mp.stem.endswith("_meta") else mp.stem
        out_file = mp.with_name(f"{base_stem}_edited.png")
    else:
        out_file = Path(out_path).resolve()
    out_file.parent.mkdir(parents=True, exist_ok=True)
    final_rgba.save(out_file, "PNG")
    return out_file


def cmd_list(args: argparse.Namespace) -> int:
    pages = parse_atlas(args.atlas)
    pat = re.compile(args.filter, re.IGNORECASE) if args.filter else None
    for page in pages:
        print(f"[Page] {page.name} ({page.width}x{page.height}, pma={page.pma}, path={page.path})")
        for reg in page.regions:
            if pat and not pat.search(reg.name):
                continue
            print(
                f"  {reg.name:<32} rect=({reg.x},{reg.y},{reg.w}x{reg.h}) rotate={reg.rotate}"
            )
    return 0


def cmd_unpack(args: argparse.Namespace) -> int:
    for region_name in args.region:
        meta_file = unpack_region(
            atlas_path=args.atlas,
            region_name=region_name,
            out_dir=args.out_dir,
            isolate=not args.no_isolate,
        )
        print(f"UNPACKED {region_name} -> {meta_file}")
    return 0


def cmd_inpaint(args: argparse.Namespace) -> int:
    out_file = inpaint_region(
        meta_path=args.meta,
        prompt_text=args.prompt,
        negative_text=args.negative,
        out_path=args.out,
        mask_path=args.mask,
        checkpoint=args.checkpoint,
        denoise=args.denoise,
        steps=args.steps,
        cfg=args.cfg,
        sampler_name=args.sampler,
        scheduler=args.scheduler,
        seed=args.seed,
        comfyui_url=args.comfyui_url,
        timeout_sec=args.timeout,
        erode_px=args.erode,
        feather_px=args.feather,
        lora_name=args.lora,
        lora_strength=args.lora_strength,
        controlnet_name=args.controlnet,
        controlnet_strength=args.controlnet_strength,
        controlnet_end=args.controlnet_end,
        ipadapter_name=args.ipadapter,
        clip_vision_name=args.clip_vision,
        ipadapter_weight=args.ipadapter_weight,
        ipadapter_ref_path=args.ipadapter_ref,
    )
    print(f"INPAINTED -> {out_file}")
    return 0


def cmd_pack(args: argparse.Namespace) -> int:
    out_file = pack_region(
        meta_path=args.meta,
        edited_path=args.edited,
        out_path=args.out,
        base_path=args.base,
        stack_on_out=args.stack,
        mask_path=args.mask,
    )
    print(f"PACKED -> {out_file}")
    return 0


def cmd_revert(args: argparse.Namespace) -> int:
    target = Path(args.target)
    if not target.is_absolute():
        target = DEFAULT_MODS_DIR / target
    if target.is_file():
        target.unlink()
        print(f"REVERTED removed {target}")
    else:
        print(f"REVERTED nothing to remove ({target})")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="BD2 Spine 4.x 图集拆片/局部重绘/精确回贴工具")
    sub = p.add_subparsers(dest="command", required=True)

    sp_list = sub.add_parser("list", help="列出 atlas 中的 Page 与 Region")
    sp_list.add_argument("--atlas", required=True, help=".atlas.txt 文件路径")
    sp_list.add_argument("--filter", default=None, help="正则过滤 Region 名称")
    sp_list.set_defaults(func=cmd_list)

    sp_unpack = sub.add_parser("unpack", help="按 rotate 转正拆出 Region 并隔离角标杂块")
    sp_unpack.add_argument("--atlas", required=True, help=".atlas.txt 文件路径")
    sp_unpack.add_argument("--region", required=True, nargs="+", help="要拆出的 Region 名称")
    sp_unpack.add_argument("--out-dir", required=True, help="输出工作目录（请勿直接放在 mods/ 下）")
    sp_unpack.add_argument("--no-isolate", action="store_true", help="关闭连通域角标碎片剔除")
    sp_unpack.set_defaults(func=cmd_unpack)

    sp_inpaint = sub.add_parser("inpaint", help="调用本地 ComfyUI 对拆出的部件图进行局部重绘")
    sp_inpaint.add_argument("--meta", required=True, help="unpack 生成的 *_meta.json 路径")
    sp_inpaint.add_argument("--prompt", required=True, help="正向提示词")
    sp_inpaint.add_argument(
        "--negative",
        default="blurry, lowres, watermark, text, monochrome, greyscale, artifacts, jpeg artifacts",
        help="负向提示词",
    )
    sp_inpaint.add_argument("--mask", default=None, help="自定义灰度掩码 PNG（白色表示重绘区）")
    sp_inpaint.add_argument("--out", default=None, help="输出正向 PNG 路径")
    sp_inpaint.add_argument("--checkpoint", default=DEFAULT_CHECKPOINT, help="ComfyUI checkpoint 文件名")
    sp_inpaint.add_argument("--denoise", type=float, default=0.72, help="重绘强度 (0.0~1.0)")
    sp_inpaint.add_argument("--steps", type=int, default=24, help="采样步数")
    sp_inpaint.add_argument("--cfg", type=float, default=5.5, help="CFG 引导系数")
    sp_inpaint.add_argument("--sampler", default="dpmpp_2m", help="采样器")
    sp_inpaint.add_argument("--scheduler", default="karras", help="调度器")
    sp_inpaint.add_argument("--seed", type=int, default=42, help="随机种子 (-1=随机)")
    sp_inpaint.add_argument("--erode", type=int, default=2, help="掩码内缩像素")
    sp_inpaint.add_argument("--feather", type=int, default=2, help="掩码羽化像素")
    sp_inpaint.add_argument("--lora", default=None, help="可选 LoRA 文件名")
    sp_inpaint.add_argument("--lora-strength", type=float, default=0.8, help="LoRA 权重")
    sp_inpaint.add_argument("--controlnet", default=None, help="可选 ControlNet 文件名")
    sp_inpaint.add_argument("--controlnet-strength", type=float, default=0.65, help="ControlNet 强度")
    sp_inpaint.add_argument("--controlnet-end", type=float, default=0.80, help="ControlNet 结束时机")
    sp_inpaint.add_argument("--ipadapter", default=None, help="可选 IP-Adapter 文件名")
    sp_inpaint.add_argument("--clip-vision", default=DEFAULT_CLIP_VISION, help="CLIP-Vision 文件名")
    sp_inpaint.add_argument("--ipadapter-weight", type=float, default=0.55, help="IP-Adapter 权重")
    sp_inpaint.add_argument("--ipadapter-ref", default=None, help="可选 IP-Adapter 参考图路径")
    sp_inpaint.add_argument("--comfyui-url", default=DEFAULT_COMFYUI_URL, help="ComfyUI API 地址")
    sp_inpaint.add_argument("--timeout", type=int, default=180, help="超时秒数")
    sp_inpaint.set_defaults(func=cmd_inpaint)

    sp_pack = sub.add_parser("pack", help="将编辑后的部件图按原角度和掩码回贴到原图集 PNG")
    sp_pack.add_argument("--meta", required=True, help="unpack 生成的 *_meta.json 路径")
    sp_pack.add_argument("--edited", required=True, help="改图后的正向 PNG 路径")
    sp_pack.add_argument("--out", required=True, help="目标 mods/*.png 路径")
    sp_pack.add_argument("--base", default=None, help="底图 PNG（默认使用原版导出图）")
    sp_pack.add_argument("--stack", action="store_true", help="若 out 已存在则在 out 上叠加当前部件修改")
    sp_pack.add_argument("--mask", default=None, help="可选自定义掩码 PNG（仅回贴掩码非零像素）")
    sp_pack.set_defaults(func=cmd_pack)

    sp_rev = sub.add_parser("revert", help="移除 mods/ 下的替换贴图以恢复游戏原图")
    sp_rev.add_argument("--target", required=True, help="mods/ 下的文件名或绝对路径（如 char065193.png）")
    sp_rev.set_defaults(func=cmd_revert)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
