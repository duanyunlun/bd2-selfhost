import json
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools import spine_atlas_tool as sat


class TestSpineAtlasTool(unittest.TestCase):
    def test_parse_real_yuri_atlas(self):
        atlas = REPO_ROOT / "mods" / "_dumped" / "yuri_65193" / "1_立绘站姿" / "char065193.atlas.txt"
        if not atlas.is_file():
            self.skipTest("char065193.atlas.txt not present")
        pages = sat.parse_atlas(atlas)
        self.assertEqual(len(pages), 1)
        self.assertEqual(pages[0].width, 2048)
        self.assertEqual(pages[0].height, 2048)

        r0 = sat.find_region(pages, "doll_normal8")
        self.assertEqual((r0.x, r0.y, r0.w, r0.h, r0.rotate), (701, 765, 247, 205, 0))

        r90 = sat.find_region(pages, "Clothes_L_normal_all")
        self.assertEqual((r90.x, r90.y, r90.w, r90.h, r90.rotate), (579, 505, 315, 760, 90))
        self.assertEqual((r90.packed_w, r90.packed_h), (760, 315))

        r180 = sat.find_region(pages, "Clothes_L_down_all_2")
        self.assertEqual(r180.rotate, 180)

        r270 = sat.find_region(pages, "Clothes_R_normal_all")
        self.assertEqual((r270.x, r270.y, r270.w, r270.h, r270.rotate), (1300, 363, 199, 593, 270))
        self.assertEqual((r270.packed_w, r270.packed_h), (593, 199))

    def test_unpack_pack_all_rotations_and_corner_scrap_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            page_path = tdir / "test_page.png"
            atlas_path = tdir / "test_page.atlas.txt"
            work_dir = tdir / "work"
            out_path = tdir / "out_page.png"

            atlas_img = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
            apx = atlas_img.load()

            # Build 4 upright 40x24 sprites with directional marker at top-left (R=250) and semi-transparent center
            # Region 0: rotate=0 at (10, 10), size 40x24
            # Region 90: rotate=90 at (70, 10), upright 40x24 -> packed 24x40 (rotated 90 CCW: upright top-left -> packed bottom-left!)
            # Region 180: rotate=180 at (110, 10), size 40x24 (upright top-left -> packed bottom-right!)
            # Region 270: rotate=270 at (170, 10), upright 40x24 -> packed 24x40 (upright top-left -> packed top-right!)
            def make_upright(tag_r: int) -> Image.Image:
                im = Image.new("RGBA", (40, 24), (0, 0, 0, 0))
                px = im.load()
                for y in range(4, 20):
                    for x in range(4, 36):
                        px[x, y] = (tag_r, 120, 80, 128 if (x + y) % 2 == 0 else 255)
                # Asymmetric directional marker near upright top-left (inside sprite core)
                for y in range(5, 9):
                    for x in range(6, 12):
                        px[x, y] = (10, 250, 20, 255)
                return im

            specs = [
                ("reg_0", 10, 10, 40, 24, 0, 200),
                ("reg_90", 70, 10, 40, 24, 90, 210),
                ("reg_180", 110, 10, 40, 24, 180, 220),
                ("reg_270", 170, 10, 40, 24, 270, 230),
            ]

            atlas_lines = [
                "test_page.png",
                "size:256,256",
                "filter:Linear,Linear",
            ]
            scrap_coords = []
            for name, x, y, w, h, rot, tag_r in specs:
                up = make_upright(tag_r)
                packed = sat.rotate_to_packed(up, rot)
                pw, ph = packed.size
                atlas_img.paste(packed, (x, y))
                # Inject deliberate tiny neighboring corner scraps at (x, y) and (x+pw-1, y+ph-1)
                apx[x, y] = (255, 0, 255, 255)
                apx[x + pw - 1, y + ph - 1] = (0, 255, 255, 255)
                scrap_coords.append((x, y, (255, 0, 255, 255)))
                scrap_coords.append((x + pw - 1, y + ph - 1, (0, 255, 255, 255)))

                atlas_lines.append(name)
                atlas_lines.append(f"bounds:{x},{y},{w},{h}")
                if rot:
                    atlas_lines.append(f"rotate:{rot}")

            # Also inject bleed RGB on one fully transparent pixel inside packed box to check clean_straight_alpha
            apx[11, 11] = (123, 45, 67, 0)

            atlas_img.save(page_path, "PNG")
            atlas_path.write_text("\n".join(atlas_lines) + "\n", encoding="utf-8")

            # Unpack all 4, verify directional orientation, corner scrap exclusion, then edit color and stack-pack
            for idx, (name, x, y, w, h, rot, _tag_r) in enumerate(specs):
                meta_path = sat.unpack_region(atlas_path, name, work_dir, isolate=True)
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                with Image.open(meta["image_file"]) as u_im, Image.open(meta["mask_file"]) as m_im:
                    self.assertEqual(u_im.size, (w, h))
                    upx = u_im.load()
                    mpx = m_im.load()
                    # Directional green marker must always be at upright (6..11, 5..8)
                    self.assertEqual(upx[8, 6][:3], (10, 250, 20), f"rotation unpack failed for {name}")
                    # Transparent corner scrap must be isolated out
                    self.assertEqual(mpx[0, 0], 0)
                    self.assertEqual(upx[0, 0], (0, 0, 0, 0))
                    # Straight Alpha exact preservation (not premultiplied)
                    self.assertEqual(upx[14, 10][3], 128)
                    self.assertGreater(upx[14, 10][1], 115)

                    # Edit sprite pixels cleanly (swap R<->B, keep Straight Alpha intact + bleed test on alpha=0)
                    edited = u_im.copy()
                    epx = edited.load()
                    for yy in range(h):
                        for xx in range(w):
                            r, g, b, a = epx[xx, yy]
                            if a == 0:
                                epx[xx, yy] = (99, 88, 77, 0)
                            else:
                                epx[xx, yy] = (min(255, r // 2 + 30), g, 240, a)
                    edited_path = work_dir / f"{name}_edited.png"
                    edited.save(edited_path, "PNG")

                sat.pack_region(
                    meta_path=meta_path,
                    edited_path=edited_path,
                    out_path=out_path,
                    stack_on_out=(idx > 0),
                )

            with Image.open(out_path) as packed_final:
                fpx = packed_final.convert("RGBA").load()
                # Verify EVERY corner scrap outside polygon mask is 100% untouched
                for sx, sy, expected in scrap_coords:
                    self.assertEqual(fpx[sx, sy], expected, f"corner scrap at {(sx, sy)} was overwritten!")

            # Re-unpack reg_90 and reg_270 from out_path by copying atlas over to confirm roundtrip upright image matches edit
            pages_out = sat.parse_atlas(atlas_path)
            with Image.open(out_path) as packed_final:
                pf_rgba = packed_final.convert("RGBA")
                for name, _x, _y, w, h, rot, _t in specs:
                    reg = sat.find_region(pages_out, name)
                    re_up = sat.rotate_to_upright(pf_rgba.crop(reg.packed_box), rot)
                    with Image.open(work_dir / f"{name}_edited.png") as ed_check:
                        epx2 = ed_check.load()
                        rpx = re_up.load()
                        self.assertEqual(rpx[8, 6], epx2[8, 6])
                        self.assertEqual(rpx[14, 10], epx2[14, 10])

    def test_large_border_corner_scrap_isolated_and_hd_pack_scaling(self):
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            page_path = tdir / "page.png"
            atlas_path = tdir / "page.atlas.txt"
            work_dir = tdir / "work"

            # 256x256 atlas with 48x32 box at (20, 20); main sprite 24x16 (384px) in center,
            # plus a 7x8 border corner scrap (56px, ~14.6%) and 8x8 border corner scrap (64px, ~16.7% > 15%)
            atlas_img = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
            apx = atlas_img.load()
            for yy in range(28, 44):
                for xx in range(32, 56):
                    apx[xx, yy] = (40, 180, 90, 255)
            # 8x8 corner scrap hugging top-left corner outside core box
            for yy in range(20, 28):
                for xx in range(20, 28):
                    apx[xx, yy] = (240, 20, 20, 255)

            atlas_img.save(page_path, "PNG")
            atlas_path.write_text("page.png\nsize:256,256\nsprite_a\nbounds:20,20,48,32\n", encoding="utf-8")

            meta_path = sat.unpack_region(atlas_path, "sprite_a", work_dir, isolate=True)
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            with Image.open(meta["image_file"]) as u_im, Image.open(meta["mask_file"]) as m_im:
                self.assertEqual(m_im.load()[2, 2], 0)
                self.assertEqual(u_im.load()[2, 2], (0, 0, 0, 0))
                self.assertEqual(m_im.load()[20, 16], 255)

            # Test 2x HD base scaling (512x512) preserves 2x corner scrap and writes at 2x coordinates (40, 40)
            hd_base = tdir / "hd_base.png"
            hd_out = tdir / "hd_out.png"
            hd_img = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
            hd_px = hd_img.load()
            hd_px[42, 42] = (240, 20, 20, 255)  # 2x corner scrap spot
            hd_img.save(hd_base, "PNG")

            edited_path = work_dir / "edited_solid.png"
            Image.new("RGBA", (48, 32), (10, 20, 250, 255)).save(edited_path, "PNG")
            sat.pack_region(meta_path, edited_path, hd_out, base_path=hd_base)

            with Image.open(hd_out) as res:
                rpx = res.convert("RGBA").load()
                self.assertEqual(rpx[42, 42], (240, 20, 20, 255))
                self.assertEqual(rpx[80, 72], (10, 20, 250, 255))  # scaled center (40*2, 36*2)
                self.assertEqual(rpx[40, 36], (0, 0, 0, 0))  # unscaled 1x spot untouched

            bad_base = tdir / "bad_base.png"
            Image.new("RGBA", (512, 256), (0, 0, 0, 0)).save(bad_base, "PNG")
            with self.assertRaises(ValueError):
                sat.pack_region(meta_path, edited_path, hd_out, base_path=bad_base)

    def test_prepare_inpaint_square_preserves_context_outside_custom_mask(self):
        upright = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        upx = upright.load()
        sil = Image.new("L", (64, 64), 0)
        spx = sil.load()
        custom = Image.new("L", (64, 64), 0)
        cpx = custom.load()
        for y in range(8, 56):
            for x in range(8, 56):
                upx[x, y] = (200, 50, 50, 255) if x < 32 else (50, 50, 200, 255)
                spx[x, y] = 255
                if x >= 32:
                    cpx[x, y] = 255  # inpaint only right half

        upload_rgba, debug_mask, box = sat._prepare_inpaint_square(
            upright, silhouette_mask_l=sil, inpaint_mask_l=custom, canvas_size=256, erode_px=0, feather_px=0
        )
        # Left half of sprite in upload_rgba must still show red context and opaque alpha (255 = keep)
        lx = box["ox"] + box["rw"] // 4
        ly = box["oy"] + box["rh"] // 2
        rx = box["ox"] + (3 * box["rw"]) // 4
        up_px = upload_rgba.load()
        dm_px = debug_mask.load()
        self.assertGreater(up_px[lx, ly][0], 170)
        self.assertEqual(up_px[lx, ly][3], 255)
        self.assertEqual(dm_px[lx, ly], 0)
        # Right half must be masked for inpainting (debug_mask=255, upload alpha=0)
        self.assertEqual(dm_px[rx, ly], 255)
        self.assertEqual(up_px[rx, ly][3], 0)

    def test_build_comfy_inpaint_prompt_lora_controlnet_ipadapter(self):
        graph = sat._build_comfy_inpaint_prompt(
            uploaded_image_name="in.png",
            checkpoint="NoobAI-XL-v1.0.safetensors",
            prompt_text="test prompt",
            negative_text="bad",
            denoise=0.68,
            steps=24,
            cfg=5.5,
            sampler_name="dpmpp_2m",
            scheduler="karras",
            seed=123,
            has_diff_diffusion=True,
            lora_name="style.safetensors",
            lora_strength=0.75,
            controlnet_name="controlnet-union-sdxl-promax.safetensors",
            controlnet_strength=0.65,
            controlnet_end=0.80,
            ipadapter_name="ip-adapter-plus_sdxl_vit-h.safetensors",
            clip_vision_name="CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors",
            ipadapter_weight=0.55,
            uploaded_ip_ref_name="ref.png",
        )
        self.assertEqual(graph["10"]["class_type"], "LoraLoader")
        self.assertEqual(graph["2"]["inputs"]["clip"], ["10", 1])
        self.assertEqual(graph["11"]["class_type"], "ControlNetLoader")
        self.assertEqual(graph["12"]["class_type"], "SetUnionControlNetType")
        self.assertEqual(graph["12"]["inputs"]["type"], "canny/lineart/anime_lineart/mlsd")
        self.assertEqual(graph["14"]["class_type"], "ControlNetApplyAdvanced")
        self.assertEqual(graph["17"]["inputs"]["image"], "ref.png")
        self.assertEqual(graph["18"]["class_type"], "IPAdapterAdvanced")
        self.assertEqual(graph["18"]["inputs"]["model"], ["10", 0])
        self.assertEqual(graph["18"]["inputs"]["image"], ["17", 0])
        self.assertEqual(graph["6"]["class_type"], "DifferentialDiffusion")
        self.assertEqual(graph["6"]["inputs"]["model"], ["18", 0])
        self.assertEqual(graph["7"]["inputs"]["model"], ["6", 0])
        self.assertEqual(graph["7"]["inputs"]["positive"], ["14", 0])
        self.assertEqual(graph["7"]["inputs"]["negative"], ["14", 1])

    def test_extract_upright_region_with_polygon_mask_removes_large_neighbor(self):
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            page_path = tdir / "poly_page.png"
            atlas_path = tdir / "poly_page.atlas.txt"
            poly_path = tdir / "poly_page.polygons.json"

            # 128x128 page; rotated-90 region upright (40x60) -> packed (60x40) at (20, 20)
            # Put a HUGE 25x25 neighboring purple block inside the SAME bounding box corner (top-left of packed rect)
            # while the polygon triangles only cover the right half of the packed rect (x: 50..76, y: 24..56).
            im = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
            px = im.load()
            for y in range(20, 45):
                for x in range(20, 45):
                    px[x, y] = (200, 30, 220, 255)  # Neighbor block inside rect!
            for y in range(24, 56):
                for x in range(50, 76):
                    px[x, y] = (30, 220, 90, 255)  # Target region!
            im.save(page_path, "PNG")

            atlas_path.write_text(
                "poly_page.png\nsize:128,128\ntarget_part\nbounds:20,20,40,60\nrotate:90\n",
                encoding="utf-8",
            )
            poly_path.write_text(
                json.dumps(
                    {
                        "pages": {"poly_page.png": [128, 128]},
                        "regions": {
                            "target_part": [
                                {
                                    "page": "poly_page.png",
                                    "pts": [49.0, 23.0, 77.0, 23.0, 77.0, 57.0, 49.0, 57.0],
                                    "tris": [0, 1, 2, 0, 2, 3],
                                }
                            ]
                        },
                    }
                ),
                encoding="utf-8",
            )

            meta_path = sat.unpack_region(atlas_path, "target_part", tdir / "out", isolate=True)
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            self.assertTrue(meta["polygon_mask"])
            with Image.open(meta["image_file"]) as u_im:
                upx = u_im.load()
                # Check NO purple pixels survived in upright image!
                purple = sum(
                    1
                    for yy in range(u_im.height)
                    for xx in range(u_im.width)
                    if upx[xx, yy][3] > 0 and upx[xx, yy][0] > 150
                )
                green = sum(
                    1
                    for yy in range(u_im.height)
                    for xx in range(u_im.width)
                    if upx[xx, yy][3] > 0 and upx[xx, yy][1] > 150
                )
                self.assertEqual(purple, 0)
                self.assertGreater(green, 500)

            # Custom --mask overlapping the neighbor's purple block must STILL preserve the purple neighbor on pack!
            bad_custom_mask = tdir / "custom_all_white.png"
            Image.new("L", (40, 60), 255).save(bad_custom_mask, "PNG")
            edited_green = Image.new("RGBA", (40, 60), (0, 255, 120, 255))
            edited_path = tdir / "edited_all.png"
            edited_green.save(edited_path, "PNG")
            packed_out = tdir / "packed_out.png"
            sat.pack_region(meta_path, edited_path, packed_out, mask_path=bad_custom_mask)
            with Image.open(packed_out) as pk:
                ppx = pk.load()
                # Purple neighbor at (30, 30) must be untouched!
                self.assertEqual(ppx[30, 30], (200, 30, 220, 255))
                # Target polygon interior at (60, 40) must be updated!
                self.assertEqual(ppx[60, 40], (0, 255, 120, 255))

    def test_prepare_inpaint_square_with_context_bg_embeds_surrounding_pixels(self):
        upright = Image.new("RGBA", (64, 64), (200, 50, 50, 255))
        sil = Image.new("L", (64, 64), 255)
        ctx = Image.new("RGBA", (256, 256), (30, 120, 230, 255))
        upload_rgba, debug_mask, box = sat._prepare_inpaint_square(
            upright,
            silhouette_mask_l=sil,
            canvas_size=256,
            erode_px=0,
            feather_px=0,
            context_bg_rgba=ctx,
            target_ratio=0.62,
        )
        upx = upload_rgba.load()
        mpx = debug_mask.load()
        # Surrounding context outside sprite box must preserve blue context and keep mask=0 (alpha=255)
        self.assertEqual(upx[8, 8], (30, 120, 230, 255))
        self.assertEqual(mpx[8, 8], 0)
        # Center of target sprite must retain red pixel and mask=255 (upload alpha=0)
        cx = box["ox"] + box["rw"] // 2
        cy = box["oy"] + box["rh"] // 2
        self.assertGreater(upx[cx, cy][0], 180)
        self.assertEqual(mpx[cx, cy], 255)
        self.assertEqual(upx[cx, cy][3], 0)

    def test_prepare_canvas_inpaint_pair_and_expand_to_polygon(self):
        src = Image.new("RGBA", (128, 128), (180, 140, 120, 255))
        raw_mask = Image.new("L", (128, 128), 0)
        mpx = raw_mask.load()
        for y in range(32, 96):
            for x in range(32, 96):
                mpx[x, y] = 255
        upload_rgba, feathered, _ = sat._prepare_canvas_inpaint_pair(src, raw_mask, erode_px=1, feather_px=2)
        fpx = feathered.load()
        upx = upload_rgba.load()
        self.assertEqual(fpx[10, 10], 0)
        self.assertEqual(upx[10, 10][3], 255)
        self.assertGreater(fpx[64, 64], 200)
        self.assertEqual(upx[64, 64][3], 255 - fpx[64, 64])

        # expand_to_polygon=True must fill originally transparent pixels inside the polygon mesh
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            page_path = tdir / "exp.png"
            atlas_path = tdir / "exp.atlas.txt"
            poly_path = tdir / "exp.polygons.json"
            im = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
            px = im.load()
            for y in range(16, 48):
                for x in range(16, 32):
                    px[x, y] = (100, 120, 140, 255)
            im.save(page_path, "PNG")
            atlas_path.write_text("exp.png\nsize:64,64\npart_exp\nbounds:16,16,32,32\nrotate:0\n", encoding="utf-8")
            poly_path.write_text(
                json.dumps(
                    {
                        "pages": {"exp.png": [64, 64]},
                        "regions": {
                            "part_exp": [{"page": "exp.png", "pts": [16, 16, 48, 16, 48, 48, 16, 48], "tris": [0, 1, 2, 0, 2, 3]}]
                        },
                    }
                ),
                encoding="utf-8",
            )
            meta_p = sat.unpack_region(atlas_path, "part_exp", tdir / "work", isolate=True)
            out_p = tdir / "edited.png"
            fake_gen = Image.new("RGB", (1024, 1024), (245, 200, 180))
            with mock.patch.object(sat, "_execute_comfy_inpaint_graph", return_value=fake_gen):
                sat.inpaint_region(meta_p, "skin", out_path=out_p, expand_to_polygon=True, erode_px=0, feather_px=0)
            with Image.open(out_p) as res:
                # Right half (x=24, y=16 in 32x32 upright) was originally alpha=0, now filled inside polygon!
                self.assertEqual(res.load()[24, 16], (245, 200, 180, 255))

            meta_obj = json.loads(meta_p.read_text(encoding="utf-8"))
            poly_img = sat._resolve_pack_boundary_mask(meta_obj, int(meta_obj["w"]), int(meta_obj["h"]))
            self.assertIsNotNone(poly_img)
            poly_mask_p = tdir / "poly_mask.png"
            poly_img.save(poly_mask_p, "PNG")
            packed_out = tdir / "packed.png"
            packed_out.write_bytes(page_path.read_bytes())
            sat.pack_region(meta_p, out_p, packed_out, mask_path=poly_mask_p)
            with Image.open(packed_out) as packed_im:
                self.assertEqual(packed_im.load()[40, 32], (245, 200, 180, 255))

    def test_sketch_paint_and_line_helpers(self):
        # 1. _prepare_inpaint_square clips sketch_paint_rgba to comp_alpha and never mutates upright_rgba
        upright = Image.new("RGBA", (64, 64), (40, 80, 120, 255))
        sil = Image.new("L", (64, 64), 0)
        spx = sil.load()
        for y in range(16, 48):
            for x in range(16, 48):
                spx[x, y] = 255
        sketch_paint = Image.new("RGBA", (64, 64), (240, 190, 160, 255))
        upload_rgba, _dbg_mask, box = sat._prepare_inpaint_square(
            upright,
            silhouette_mask_l=sil,
            canvas_size=256,
            erode_px=0,
            feather_px=0,
            target_ratio=0.5,
            sketch_paint_rgba=sketch_paint,
        )
        # Outside silhouette inside box stays bg_rgb (mean_edge_color = (40, 80, 120)), inside silhouette gets paint RGB
        upx = upload_rgba.load()
        self.assertEqual(upx[box["ox"] + 4, box["oy"] + 4][:3], (40, 80, 120))
        self.assertEqual(upx[box["ox"] + box["rw"] // 2, box["oy"] + box["rh"] // 2][:3], (240, 190, 160))
        self.assertEqual(upright.load()[32, 32], (40, 80, 120, 255))

        # 2. _prepare_canvas_inpaint_pair preserves untouched orig_bg_rgb while applying paint inside raw_mask_l
        src = Image.new("RGBA", (128, 128), (30, 60, 90, 255))
        raw_mask = Image.new("L", (128, 128), 0)
        rmpx = raw_mask.load()
        for y in range(40, 88):
            for x in range(40, 88):
                rmpx[x, y] = 255
        c_paint = Image.new("RGBA", (128, 128), (220, 170, 150, 255))
        c_upload, _fm, orig_bg = sat._prepare_canvas_inpaint_pair(
            src, raw_mask, erode_px=0, feather_px=0, sketch_paint_rgba=c_paint
        )
        self.assertEqual(c_upload.load()[64, 64][:3], (220, 170, 150))
        self.assertEqual(c_upload.load()[10, 10][:3], (30, 60, 90))
        self.assertEqual(orig_bg.load()[64, 64], (30, 60, 90))

        # 3. _build_sketch_line_control_image outputs white strokes on black at box coordinates
        line_rgba = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        lpx = line_rgba.load()
        for y in range(28, 36):
            for x in range(28, 36):
                lpx[x, y] = (255, 59, 107, 255)
        cn_img = sat._build_sketch_line_control_image(line_rgba, (256, 256), box=box)
        self.assertEqual(cn_img.mode, "RGB")
        self.assertEqual(cn_img.size, (256, 256))
        self.assertEqual(cn_img.load()[4, 4], (0, 0, 0))
        self.assertEqual(cn_img.load()[box["ox"] + box["rw"] // 2, box["oy"] + box["rh"] // 2], (255, 255, 255))

        # 4. _build_comfy_inpaint_prompt uses LoadImage + scribble type when uploaded_cn_image_name is provided
        graph = sat._build_comfy_inpaint_prompt(
            uploaded_image_name="in.png",
            checkpoint="ckpt.safetensors",
            prompt_text="skin",
            negative_text="bad",
            denoise=0.75,
            steps=20,
            cfg=5.5,
            sampler_name="dpmpp_2m",
            scheduler="karras",
            seed=7,
            has_diff_diffusion=True,
            controlnet_name="controlnet-union-sdxl-promax.safetensors",
            controlnet_union_type="hed/pidi/scribble/ted",
            uploaded_cn_image_name="cn_guide.png",
        )
        self.assertEqual(graph["12"]["inputs"]["type"], "hed/pidi/scribble/ted")
        self.assertEqual(graph["13"]["class_type"], "LoadImage")
        self.assertEqual(graph["13"]["inputs"]["image"], "cn_guide.png")

    def test_match_border_color_rgb_aligns_pale_interior_to_dark_outer_ring(self):
        ref = Image.new("RGB", (128, 128), (150, 120, 105))
        gen = Image.new("RGB", (128, 128), (150, 120, 105))
        gpx = gen.load()
        mask = Image.new("L", (128, 128), 0)
        mpx = mask.load()
        for y in range(32, 96):
            for x in range(32, 96):
                mpx[x, y] = 255
                gpx[x, y] = (240, 210, 200)

        full_valid = Image.new("L", (128, 128), 255)
        matched = sat._match_border_color_rgb(gen, ref, mask, ref_valid_l=full_valid, strength=0.85)
        mr, mg, mb = matched.load()[64, 64]
        self.assertLess(abs(mr - 150), 20)
        self.assertLess(abs(mg - 120), 20)
        self.assertLess(abs(mb - 105), 20)

        empty_valid = Image.new("L", (128, 128), 0)
        untouched = sat._match_border_color_rgb(gen, ref, mask, ref_valid_l=empty_valid, strength=0.85)
        self.assertEqual(untouched.load()[64, 64], (240, 210, 200))

    def test_build_comfy_inpaint_prompt_with_fooocus_inpaint(self):
        graph = sat._build_comfy_inpaint_prompt(
            uploaded_image_name="in.png",
            checkpoint="ckpt.safetensors",
            prompt_text="skin",
            negative_text="bad",
            denoise=0.75,
            steps=20,
            cfg=5.5,
            sampler_name="dpmpp_2m",
            scheduler="karras",
            seed=7,
            has_diff_diffusion=True,
            fooocus_head_name="fooocus_inpaint_head.pth",
            fooocus_patch_name="inpaint_v26.fooocus.patch",
        )
        self.assertEqual(graph["5"]["class_type"], "INPAINT_VAEEncodeInpaintConditioning")
        self.assertEqual(graph["20"]["class_type"], "INPAINT_LoadFooocusInpaint")
        self.assertEqual(graph["20"]["inputs"]["head"], "fooocus_inpaint_head.pth")
        self.assertEqual(graph["20"]["inputs"]["patch"], "inpaint_v26.fooocus.patch")
        self.assertEqual(graph["21"]["class_type"], "INPAINT_ApplyFooocusInpaint")
        self.assertEqual(graph["21"]["inputs"]["latent"], ["5", 2])
        self.assertEqual(graph["7"]["inputs"]["latent_image"], ["5", 3])

    def test_resolve_comfy_choice_handles_windows_backslash_subdirs(self):
        spec = [["Fooocus\\fooocus_inpaint_head.pth", "other.pth"]]
        choices = sat._extract_comfy_choices(spec)
        self.assertEqual(
            sat._resolve_comfy_choice("Fooocus/fooocus_inpaint_head.pth", choices),
            "Fooocus\\fooocus_inpaint_head.pth",
        )
        self.assertIsNone(
            sat._resolve_comfy_choice("missing.pth", choices),
        )

    def test_match_border_color_rgb_uses_ref_rgba_override(self):
        # White coat surround should be ignored when ref_rgba_override supplies locked reference skin
        ref = Image.new("RGB", (128, 128), (248, 248, 248))
        gen = Image.new("RGB", (128, 128), (235, 225, 220))
        mask = Image.new("L", (128, 128), 0)
        mpx = mask.load()
        for y in range(32, 96):
            for x in range(32, 96):
                mpx[x, y] = 255

        ref_override = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
        opx = ref_override.load()
        for y in range(100, 124):
            for x in range(32, 96):
                opx[x, y] = (168, 124, 98, 255)

        full_valid = Image.new("L", (128, 128), 255)
        matched = sat._match_border_color_rgb(
            gen,
            ref,
            mask,
            ref_valid_l=full_valid,
            strength=0.95,
            ref_rgba_override=ref_override,
        )
        mr, mg, mb = matched.load()[64, 64]
        self.assertLess(abs(mr - 168), 25)
        self.assertLess(abs(mg - 124), 25)
        self.assertLess(abs(mb - 98), 25)

    def test_inpaint_region_uses_base_image_path_override(self):
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            Image.new("RGBA", (64, 64), (200, 40, 40, 255)).save(root / "p.png", "PNG")
            atlas = root / "c.atlas.txt"
            atlas.write_text("p.png\nsize:64,64\npart\nbounds:0,0,64,64\nrotate:0\n", encoding="utf-8")
            work = root / "work"
            meta_p = sat.unpack_region(atlas, "part", work, isolate=False)

            cand_base = root / "cand_base.png"
            cb = Image.new("RGBA", (64, 64), (30, 210, 80, 255))
            cb.save(cand_base, "PNG")

            seen_upload_center: list[tuple[int, int, int]] = []

            def fake_exec(**kwargs):
                up = kwargs["upload_rgba"].convert("RGB")
                seen_upload_center.append(up.load()[up.width // 2, up.height // 2])
                return up

            out_p = root / "out_refined.png"
            with mock.patch.object(sat, "_execute_comfy_inpaint_graph", side_effect=fake_exec):
                sat.inpaint_region(
                    meta_path=meta_p,
                    prompt_text="skin",
                    out_path=out_p,
                    denoise=0.42,
                    color_match=False,
                    base_image_path=cand_base,
                )
            self.assertEqual(len(seen_upload_center), 1)
            r, g, b = seen_upload_center[0]
            self.assertGreater(g, 170)
            self.assertLess(r, 80)
            self.assertTrue(out_p.is_file())

    def test_build_comfy_qwen21_edit_prompt_variants(self):
        # 1. Omni + Turbo 8-step (CFG=1.0 -> negative can be "", ModelSamplingFlux + LoraLoaderModelOnly + QwenImage21Cache)
        g_turbo = sat._build_comfy_qwen21_edit_prompt(
            uploaded_image_name="src.png",
            unet_name="qwen-image-2.1-step90000-INT8-ConvRot-comfy.safetensors",
            clip_name="qwen3vl_8b_int8_convrot.safetensors",
            vae_name="texture_fix_vae_for_qwen_image_2.1_bf16.safetensors",
            prompt_text="去掉比基尼上衣",
            negative_text="",
            steps=8,
            cfg=1.0,
            seed=77,
            resolution=1024,
            lora_name="chatrlabs-omni-turbo-8step-fp32.safetensors",
            lora_strength=1.0,
            use_flux_sampling=True,
            use_cache=True,
        )
        self.assertEqual(g_turbo["1"]["class_type"], "UNETLoader")
        self.assertEqual(g_turbo["2"]["inputs"]["type"], "qwen_image")
        self.assertEqual(g_turbo["10"]["class_type"], "LoraLoaderModelOnly")
        self.assertEqual(g_turbo["11"]["class_type"], "QwenImage21Cache")
        self.assertEqual(g_turbo["12"]["class_type"], "ModelSamplingFlux")
        self.assertEqual(g_turbo["5"]["class_type"], "TextEncodeQwenImage21")
        self.assertEqual(g_turbo["5"]["inputs"]["images.image_1"], ["4", 0])
        self.assertEqual(g_turbo["5"]["inputs"]["negative_prompt"], "")
        self.assertEqual(g_turbo["7"]["inputs"]["model"], ["12", 0])
        self.assertEqual(g_turbo["7"]["inputs"]["latent_image"], ["5", 2])
        self.assertEqual(g_turbo["7"]["inputs"]["denoise"], 1.0)
        self.assertEqual(g_turbo["7"]["inputs"]["cfg"], 1.0)

        # 2. Omni 28-step (CFG=4.5 with blank negative -> auto-forced to " " for True CFG)
        g_std = sat._build_comfy_qwen21_edit_prompt(
            uploaded_image_name="src.png",
            prompt_text="remove clothes",
            negative_text="",
            steps=28,
            cfg=4.5,
            lora_name=None,
            use_flux_sampling=True,
            use_cache=False,
        )
        self.assertNotIn("10", g_std)
        self.assertNotIn("11", g_std)
        self.assertEqual(g_std["5"]["inputs"]["negative_prompt"], " ")
        self.assertEqual(g_std["7"]["inputs"]["model"], ["12", 0])

        # 3. NoctQA without Flux sampling -> KSampler attaches directly to UNETLoader ["1", 0]
        g_noct = sat._build_comfy_qwen21_edit_prompt(
            uploaded_image_name="src.png",
            unet_name="NoctQA_V1_int8_convrot.safetensors",
            prompt_text="An anime illustration, bare skin",
            negative_text="low quality",
            steps=25,
            cfg=3.0,
            lora_name=None,
            use_flux_sampling=False,
            use_cache=False,
        )
        self.assertNotIn("12", g_noct)
        self.assertEqual(g_noct["7"]["inputs"]["model"], ["1", 0])
        self.assertEqual(g_noct["7"]["inputs"]["denoise"], 1.0)

    def test_free_comfyui_memory_handles_empty_200_response(self):
        import io
        from unittest import mock

        class _FakeResp:
            status = 200

            def read(self):
                return b""

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        seen_reqs = []

        def fake_open(req, timeout=30):
            seen_reqs.append(req)
            return _FakeResp()

        with mock.patch.object(sat, "_open_url", side_effect=fake_open):
            res = sat.free_comfyui_memory("http://127.0.0.1:8188", wait_sec=0)
        self.assertTrue(res["ok"])
        self.assertEqual(res["status"], 200)
        self.assertIsNone(res["response"])
        self.assertEqual(seen_reqs[0].full_url, "http://127.0.0.1:8188/free")
        body = json.loads(seen_reqs[0].data.decode("utf-8"))
        self.assertEqual(body, {"unload_models": True, "free_memory": True})

    def test_qwen21_engine_uploads_opaque_rgb_and_preserves_pixels_outside_mask(self):
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Canvas test
            src = Image.new("RGBA", (64, 64), (10, 20, 30, 255))
            mask = Image.new("L", (64, 64), 0)
            for y in range(16, 48):
                for x in range(16, 48):
                    mask.putpixel((x, y), 255)
            src_p = root / "src.png"
            mask_p = root / "mask.png"
            src.save(src_p, "PNG")
            mask.save(mask_p, "PNG")

            seen_canvas_src = []

            def fake_qwen_exec(**kwargs):
                im = kwargs["source_rgb"]
                seen_canvas_src.append((im.mode, im.size))
                return Image.new("RGB", im.size, (220, 175, 150))

            out_c = root / "out_c.png"
            with mock.patch.object(sat, "_execute_comfy_qwen21_edit_graph", side_effect=fake_qwen_exec):
                sat.inpaint_canvas_image(
                    src_img_path=src_p,
                    mask_img_path=mask_p,
                    prompt_text="remove clothes",
                    out_path=out_c,
                    erode_px=0,
                    feather_px=0,
                    color_match=False,
                    engine="qwen21",
                )
            self.assertEqual(seen_canvas_src, [("RGB", (64, 64))])
            with Image.open(out_c) as res_c:
                self.assertEqual(res_c.load()[4, 4], (10, 20, 30, 255))
                self.assertEqual(res_c.load()[32, 32], (220, 175, 150, 255))

            # Single-region test
            Image.new("RGBA", (64, 64), (40, 80, 120, 255)).save(root / "p.png", "PNG")
            atlas = root / "c.atlas.txt"
            atlas.write_text("p.png\nsize:64,64\npart\nbounds:0,0,64,64\nrotate:0\n", encoding="utf-8")
            meta_p = sat.unpack_region(atlas, "part", root / "work", isolate=False)
            seen_reg_src = []

            def fake_qwen_reg(**kwargs):
                im = kwargs["source_rgb"]
                seen_reg_src.append(im.mode)
                return Image.new("RGB", im.size, (235, 190, 165))

            out_r = root / "out_r.png"
            with mock.patch.object(sat, "_execute_comfy_qwen21_edit_graph", side_effect=fake_qwen_reg):
                sat.inpaint_region(
                    meta_path=meta_p,
                    prompt_text="remove clothes",
                    out_path=out_r,
                    color_match=False,
                    engine="qwen21",
                )
            self.assertEqual(seen_reg_src, ["RGB"])
            with Image.open(out_r) as res_r:
                self.assertEqual(res_r.load()[32, 32], (235, 190, 165, 255))

    def test_free_memory_waits_for_queue_idle_and_timeout_interrupts(self):
        from unittest import mock

        class _FakeResp:
            status = 200

            def read(self):
                return b""

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        open_urls = []

        def fake_open(req, timeout=30):
            url = req.full_url if hasattr(req, "full_url") else str(req)
            open_urls.append(url)
            return _FakeResp()

        q_states = iter(
            [
                {"queue_running": [["p1"]], "queue_pending": []},
                {"queue_running": [], "queue_pending": []},
            ]
        )

        with mock.patch.object(sat, "_open_url", side_effect=fake_open), \
             mock.patch.object(sat, "_http_json", side_effect=lambda url, timeout=5: next(q_states)):
            res = sat.free_comfyui_memory("http://127.0.0.1:8188", wait_sec=0.05)

        self.assertTrue(res["ok"])
        self.assertEqual(open_urls.count("http://127.0.0.1:8188/free"), 2)

        # Timeout on _submit_and_fetch_comfy_image must post /interrupt
        int_urls = []

        def fake_open_int(req, timeout=30):
            url = req.full_url if hasattr(req, "full_url") else str(req)
            int_urls.append(url)
            return _FakeResp()

        def fake_http_timeout(url, payload=None, timeout=15):
            if url.endswith("/prompt"):
                return {"prompt_id": "pid_timeout"}
            return {}

        with mock.patch.object(sat, "_http_json", side_effect=fake_http_timeout), \
             mock.patch.object(sat, "_open_url", side_effect=fake_open_int):
            with self.assertRaises(TimeoutError):
                sat._submit_and_fetch_comfy_image("http://127.0.0.1:8188", {}, timeout_sec=0)
        self.assertIn("http://127.0.0.1:8188/interrupt", int_urls)

    def test_interrupt_comfyui_and_cancel_event_raises_generation_cancelled(self):
        import threading
        from unittest import mock

        class _FakeResp:
            status = 200

            def read(self):
                return b""

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        # 1. Pre-cancelled event raises immediately before /prompt
        pre_ev = threading.Event()
        pre_ev.set()
        with mock.patch.object(sat, "_http_json") as m_http:
            with self.assertRaises(sat.GenerationCancelled):
                sat._submit_and_fetch_comfy_image("http://127.0.0.1:8188", {}, timeout_sec=10, cancel_event=pre_ev)
        m_http.assert_not_called()

        # 2. Cancelled mid-poll posts /queue delete & /interrupt and raises GenerationCancelled
        mid_ev = threading.Event()
        seen_pids: list[str] = []
        posted_reqs: list[tuple[str, bytes]] = []

        def fake_open_mid(req, timeout=30):
            posted_reqs.append((req.full_url, req.data or b""))
            return _FakeResp()

        def fake_http_mid(url, payload=None, timeout=15):
            if url.endswith("/prompt"):
                return {"prompt_id": "pid_mid_1"}
            mid_ev.set()
            return {}

        with mock.patch.object(sat, "_http_json", side_effect=fake_http_mid), \
             mock.patch.object(sat, "_open_url", side_effect=fake_open_mid):
            with self.assertRaises(sat.GenerationCancelled):
                sat._submit_and_fetch_comfy_image(
                    "http://127.0.0.1:8188",
                    {},
                    timeout_sec=10,
                    cancel_event=mid_ev,
                    on_prompt_queued=lambda pid: seen_pids.append(pid),
                )
        self.assertEqual(seen_pids, ["pid_mid_1"])
        self.assertEqual(
            [u for u, _ in posted_reqs],
            ["http://127.0.0.1:8188/queue", "http://127.0.0.1:8188/interrupt"],
        )
        self.assertEqual(json.loads(posted_reqs[0][1].decode("utf-8")), {"delete": ["pid_mid_1"]})

        # 3. ComfyUI history reporting execution_interrupted raises GenerationCancelled
        def fake_http_interrupted(url, payload=None, timeout=15):
            if url.endswith("/prompt"):
                return {"prompt_id": "pid_int_2"}
            return {
                "pid_int_2": {
                    "status": {
                        "status_str": "error",
                        "messages": [["execution_interrupted", {"prompt_id": "pid_int_2"}]],
                    },
                    "outputs": {},
                }
            }

        with mock.patch.object(sat, "_http_json", side_effect=fake_http_interrupted):
            with self.assertRaises(sat.GenerationCancelled):
                sat._submit_and_fetch_comfy_image("http://127.0.0.1:8188", {}, timeout_sec=10)

    def test_qwen21_extra_reference_image_graph_and_prep(self):
        with tempfile.TemporaryDirectory() as tmp:
            small_rgba = Path(tmp) / "small_part.png"
            im = Image.new("RGBA", (120, 120), (0, 0, 0, 0))
            for y in range(20, 100):
                for x in range(20, 100):
                    im.putpixel((x, y), (220, 170, 140, 255))
            im.save(small_rgba, "PNG")

            prep_rgb = sat._prepare_qwen_reference_rgb(small_rgba)
            self.assertEqual(prep_rgb.mode, "RGB")
            self.assertGreaterEqual(max(prep_rgb.size), 512)
            # Corner pixel should be opaque white padding
            self.assertEqual(prep_rgb.getpixel((0, 0)), (255, 255, 255))

            graph = sat._build_comfy_qwen21_edit_prompt(
                uploaded_image_name="target.png",
                prompt_text="match <image2>",
                extra_uploaded_image_names=["ref_part.png"],
            )
            self.assertEqual(graph["5"]["inputs"]["images.image_1"], ["4", 0])
            self.assertEqual(graph["5"]["inputs"]["images.image_2"], ["14", 0])
            self.assertEqual(graph["14"]["class_type"], "LoadImage")
            self.assertEqual(graph["14"]["inputs"]["image"], "ref_part.png")


if __name__ == "__main__":
    unittest.main()
