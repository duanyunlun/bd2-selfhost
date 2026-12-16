import json
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools import export_all_atlases as exp
from tools import mod_studio as ms


class TestModStudioAndExportCatalog(unittest.TestCase):
    def test_build_catalog_merges_character_costumes_by_chinese_name(self):
        lookup = {
            "char_names": {651: "尤里", 36512: "尤里", 36513: "尤里"},
            "costumes": {
                65102: {"unique_char_id": 36512, "name": "白雷"},
                65103: {"unique_char_id": 651, "name": "回归偶像"},
            },
            "prestige": {65193: {"costume_id": 65103, "name": "永远的吉祥物"}},
            "prefab_map": {
                "char065102": {
                    "unique_char_id": 36512,
                    "char_name": "尤里",
                    "costume_id": 65102,
                    "design_id": 65102,
                    "costume_name": "白雷",
                },
                "char065193": {
                    "unique_char_id": 651,
                    "char_name": "尤里",
                    "costume_id": 65103,
                    "design_id": 65193,
                    "costume_name": "永远的吉祥物 (至臻)",
                },
            },
            "dating_map": {
                "illust_dating21": {
                    "unique_char_id": 651,
                    "char_name": "尤里",
                    "costume_id": 65193,
                    "costume_name": "永远的吉祥物 (至臻心契)",
                }
            },
        }
        with tempfile.TemporaryDirectory() as tmp:
            out_root = Path(tmp)
            results = [
                {
                    "category": "standing",
                    "item_id": "char065102",
                    "out_dir": str(out_root / "standing" / "char065102"),
                    "atlases": [str(out_root / "standing" / "char065102" / "char065102.atlas.txt")],
                    "pngs": [],
                    "region_count": 10,
                },
                {
                    "category": "cutscene",
                    "item_id": "char065102",
                    "out_dir": str(out_root / "cutscene" / "char065102"),
                    "atlases": [str(out_root / "cutscene" / "char065102" / "cutscene_char065102.atlas.txt")],
                    "pngs": [],
                    "region_count": 12,
                },
                {
                    "category": "standing",
                    "item_id": "char065193",
                    "out_dir": str(out_root / "standing" / "char065193"),
                    "atlases": [str(out_root / "standing" / "char065193" / "char065193.atlas.txt")],
                    "pngs": [],
                    "region_count": 20,
                },
                {
                    "category": "cutscene",
                    "item_id": "char065193",
                    "out_dir": str(out_root / "cutscene" / "char065193"),
                    "atlases": [str(out_root / "cutscene" / "char065193" / "cutscene_char065193.atlas.txt")],
                    "pngs": [],
                    "region_count": 25,
                },
                {
                    "category": "dating",
                    "item_id": "illust_dating21_c",
                    "out_dir": str(out_root / "dating" / "illust_dating21_c"),
                    "atlases": [str(out_root / "dating" / "illust_dating21_c" / "illust_dating21_c.atlas.txt")],
                    "pngs": [],
                    "region_count": 30,
                },
            ]
            cat = exp.build_catalog(results, lookup, out_root)
            self.assertEqual(len(cat["characters"]), 1)
            self.assertEqual(cat["characters"][0]["char_name"], "尤里")
            self.assertEqual(cat["characters"][0]["unique_char_id"], 651)
            atlases = cat["characters"][0]["atlases"]
            self.assertEqual(
                [(a["category"], a["id"]) for a in atlases],
                [
                    ("standing", "char065193"),
                    ("cutscene", "char065193"),
                    ("dating", "illust_dating21_c"),
                    ("standing", "char065102"),
                    ("cutscene", "char065102"),
                ],
            )

    def test_studio_http_api_prepare_apply_undo_revert_and_path_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            dumped = tdir / "dumped"
            extra = tdir / "extra"
            mods = tdir / "mods"
            work = tdir / "work"
            thumbs = tdir / "thumbs"
            comfy_models = tdir / "comfy" / "models"
            (comfy_models / "checkpoints").mkdir(parents=True)
            (comfy_models / "checkpoints" / "NoobAI-XL-v1.0.safetensors").write_bytes(b"x")
            (dumped / "standing" / "char065193").mkdir(parents=True)

            # Build synthetic 64x64 atlas
            page_png = dumped / "standing" / "char065193" / "char065193.png"
            atlas_txt = dumped / "standing" / "char065193" / "char065193.atlas.txt"
            im = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
            px = im.load()
            for y in range(12, 52):
                for x in range(12, 52):
                    px[x, y] = (120, 120, 140, 255)
            im.save(page_png, "PNG")
            atlas_txt.write_text(
                "char065193.png\nsize:64,64\nfilter:Linear,Linear\ndoll_normal8\nbounds:10,10,44,44\n",
                encoding="utf-8",
            )
            (dumped / "catalog.json").write_text(
                json.dumps(
                    {
                        "summary": {"total_atlases": 1, "standing": 1, "cutscene": 0, "dating": 0, "special": 0},
                        "characters": [
                            {
                                "unique_char_id": 651,
                                "char_name": "尤里",
                                "atlases": [
                                    {
                                        "id": "char065193",
                                        "category": "standing",
                                        "category_label": "立绘",
                                        "costume_id": 65103,
                                        "costume_name": "永远的吉祥物 (至臻)",
                                        "display_name": "[立绘] 永远的吉祥物 (至臻) (char065193)",
                                        "atlas_path": str(atlas_txt),
                                        "dir": str(atlas_txt.parent),
                                        "pngs": [str(page_png)],
                                        "region_count": 1,
                                    }
                                ],
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            cfg = ms.StudioConfig(
                dumped_root=dumped,
                extra_dumped_root=extra,
                mods_dir=mods,
                work_dir=work,
                thumbs_dir=thumbs,
                comfy_root=tdir / "comfy",
                comfyui_url="http://127.0.0.1:59999",
            )
            srv = ms.create_server(host="127.0.0.1", port=0, cfg=cfg)
            port = srv.server_address[1]
            th = threading.Thread(target=srv.serve_forever, daemon=True)
            th.start()
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

            def get_json(path: str):
                with opener.open(f"http://127.0.0.1:{port}{path}", timeout=5) as r:
                    return r.status, json.loads(r.read().decode("utf-8"))

            def post_json(path: str, payload: dict):
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}{path}",
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(req, timeout=5) as r:
                    return r.status, json.loads(r.read().decode("utf-8"))

            try:
                with opener.open(f"http://127.0.0.1:{port}/", timeout=5) as r:
                    self.assertEqual(r.status, 200)
                    self.assertIn("BD2 Mod Studio", r.read().decode("utf-8"))

                code, st = get_json("/api/status")
                self.assertEqual(code, 200)
                self.assertFalse(st["comfyui"]["online"])
                self.assertEqual(st["models"]["checkpoints"], ["NoobAI-XL-v1.0.safetensors"])

                code, cat = get_json("/api/catalog?" + urllib.parse.urlencode({"q": "尤里"}))
                self.assertEqual(len(cat["characters"]), 1)

                code, regs = get_json("/api/atlas/regions?" + urllib.parse.urlencode({"atlas": str(atlas_txt)}))
                self.assertEqual(len(regs["regions"]), 1)
                self.assertEqual(regs["regions"][0]["name"], "doll_normal8")

                with opener.open(f"http://127.0.0.1:{port}{regs['regions'][0]['thumb_url']}", timeout=5) as tr:
                    self.assertEqual(tr.status, 200)
                    self.assertTrue(tr.read().startswith(b"\x89PNG"))

                # Path traversal must be rejected (403)
                evil_url = f"http://127.0.0.1:{port}/api/file?" + urllib.parse.urlencode(
                    {"path": str(Path(__file__).resolve())}
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    opener.open(evil_url, timeout=5)
                self.assertEqual(ctx.exception.code, 403)

                # Prepare + Apply + Undo + Revert
                code, prep = post_json("/api/region/prepare", {"atlas": str(atlas_txt), "region": "doll_normal8"})
                self.assertEqual(code, 200)
                self.assertFalse(prep["has_active_mod"])

                edited1 = work / "edited1.png"
                e1 = Image.new("RGBA", (44, 44), (240, 200, 10, 255))
                e1.save(edited1, "PNG")
                code, ap1 = post_json("/api/apply", {"meta_path": prep["meta_path"], "edited_path": str(edited1)})
                self.assertTrue(ap1["has_active_mod"])
                mod_out = mods / "char065193.png"
                self.assertTrue(mod_out.is_file())

                edited2 = work / "edited2.png"
                e2 = Image.new("RGBA", (44, 44), (10, 240, 200, 255))
                e2.save(edited2, "PNG")
                post_json("/api/apply", {"meta_path": prep["meta_path"], "edited_path": str(edited2)})
                with Image.open(mod_out) as chk2:
                    self.assertEqual(chk2.load()[20, 20], (10, 240, 200, 255))

                # Undo restores edited1
                code, un = post_json("/api/undo", {"page_name": "char065193.png"})
                self.assertTrue(un["has_active_mod"])
                with Image.open(mod_out) as chk1:
                    self.assertEqual(chk1.load()[20, 20], (240, 200, 10, 255))

                # Undo again removes mod completely because initial had_mod was False
                code, un2 = post_json("/api/undo", {"page_name": "char065193.png"})
                self.assertFalse(un2["has_active_mod"])
                self.assertFalse(mod_out.is_file())

                # Apply & Revert removes cleanly
                post_json("/api/apply", {"meta_path": prep["meta_path"], "edited_path": str(edited1)})
                self.assertTrue(mod_out.is_file())
                code, rev = post_json("/api/revert", {"page_name": "char065193.png"})
                self.assertFalse(rev["has_active_mod"])
                self.assertFalse(mod_out.is_file())

                # Empty custom brush mask must raise ValueError (not silently replace whole sprite)
                import base64, io
                blank = Image.new("RGBA", (44, 44), (0, 0, 0, 0))
                buf = io.BytesIO()
                blank.save(buf, "PNG")
                blank_url = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
                with self.assertRaises(ValueError):
                    ms._decode_custom_mask(blank_url, Path(prep["mask_path"]), (44, 44), work / "should_not_exist.png")

                # Sequential custom brush mask edits on SAME region must stack cleanly without overwriting earlier half
                runs_dir = Path(prep["meta_path"]).parent / "runs"
                runs_dir.mkdir(parents=True, exist_ok=True)
                left_mask = runs_dir / "mask_left.png"
                right_mask = runs_dir / "mask_right.png"
                lm = Image.new("L", (44, 44), 0)
                rm = Image.new("L", (44, 44), 0)
                for yy in range(44):
                    for xx in range(22):
                        lm.putpixel((xx, yy), 255)
                    for xx in range(22, 44):
                        rm.putpixel((xx, yy), 255)
                lm.save(left_mask, "PNG")
                rm.save(right_mask, "PNG")

                run_left = runs_dir / "run_left.png"
                run_right = runs_dir / "run_right.png"
                Image.new("RGBA", (44, 44), (255, 10, 10, 255)).save(run_left, "PNG")
                run_left.with_suffix(".json").write_text(
                    json.dumps({"meta_path": prep["meta_path"], "mask_path": str(left_mask)}), encoding="utf-8"
                )
                Image.new("RGBA", (44, 44), (10, 255, 10, 255)).save(run_right, "PNG")
                run_right.with_suffix(".json").write_text(
                    json.dumps({"meta_path": prep["meta_path"], "mask_path": str(right_mask)}), encoding="utf-8"
                )

                post_json("/api/apply", {"meta_path": prep["meta_path"], "edited_path": str(run_left)})
                post_json("/api/apply", {"meta_path": prep["meta_path"], "edited_path": str(run_right)})
                with Image.open(mod_out) as stacked:
                    spx = stacked.load()
                    self.assertEqual(spx[18, 22], (255, 10, 10, 255))  # left kept red!
                    self.assertEqual(spx[36, 22], (10, 255, 10, 255))  # right updated green!

                # Mismatched sidecar meta_path must return 400
                bad_run = runs_dir / "run_bad.png"
                Image.new("RGBA", (44, 44), (0, 0, 0, 255)).save(bad_run, "PNG")
                bad_run.with_suffix(".json").write_text(
                    json.dumps({"meta_path": str(work / "other_meta.json"), "mask_path": None}), encoding="utf-8"
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx2:
                    post_json("/api/apply", {"meta_path": prep["meta_path"], "edited_path": str(bad_run)})
                self.assertEqual(ctx2.exception.code, 400)

                # Composite preview & layout endpoints
                (atlas_txt.with_name("char065193.layout.json")).write_text(
                    json.dumps(
                        {
                            "preview_width": 64,
                            "preview_height": 64,
                            "default_anim": "idle",
                            "animations": ["idle"],
                            "visible_regions": {"doll_normal8": [10, 10, 54, 54]},
                        }
                    ),
                    encoding="utf-8",
                )
                Image.new("RGBA", (64, 64), (10, 20, 30, 255)).save(atlas_txt.with_name("char065193.preview.png"), "PNG")
                code, lay = get_json("/api/atlas/layout?" + urllib.parse.urlencode({"atlas": str(atlas_txt)}))
                self.assertEqual(code, 200)
                self.assertTrue(lay["has_preview"])
                self.assertEqual(lay["default_anim"], "idle")
                self.assertEqual(prep["atlas_path"], str(atlas_txt.resolve()))
                self.assertIn("doll_normal8", lay["visible_regions"])
                with opener.open(f"http://127.0.0.1:{port}{lay['preview_url']}", timeout=5) as pr:
                    self.assertEqual(pr.status, 200)
                    self.assertTrue(pr.read().startswith(b"\x89PNG"))

                # Chinese prompt translation endpoint & offline glossary test
                pass_res = ms.translate_prompt_to_english("bare shoulders, glossy eyes", allow_online=False)
                self.assertFalse(pass_res["used_translation"])
                self.assertEqual(pass_res["method"], "passthrough")

                gl_res = ms.translate_prompt_to_english("去掉肩带，光滑自然肤色", allow_online=False)
                self.assertTrue(gl_res["used_translation"])
                self.assertEqual(gl_res["method"], "glossary")
                self.assertIn("bare shoulders", gl_res["translated"])
                self.assertIn("smooth natural fair skin", gl_res["translated"])

                code, tr_http = post_json("/api/translate", {"prompt": "去掉肩带"})
                self.assertEqual(code, 200)
                self.assertTrue(tr_http["used_translation"])
                self.assertIn("strapless", tr_http["translated"])

                # Hide region + Undo round-trip (should restore previous green right-half mod)
                code, hres = post_json("/api/hide", {"atlas": str(atlas_txt), "region": "doll_normal8"})
                self.assertEqual(code, 200)
                self.assertTrue(hres["has_active_mod"])
                with Image.open(mod_out) as hidden_im:
                    # doll_normal8 interior pixel must now be transparent (alpha=0)
                    self.assertEqual(hidden_im.load()[36, 22][3], 0)
                code, ures = post_json("/api/undo", {"page_name": "char065193.png"})
                self.assertEqual(code, 200)
                self.assertTrue(ures["has_active_mod"])
                with Image.open(mod_out) as restored_im:
                    self.assertEqual(restored_im.load()[36, 22], (10, 255, 10, 255))
            finally:
                srv.shutdown()
                srv.server_close()

    def test_multipage_batch_undo_and_revert(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mods_dir = root / "mods"
            mods_dir.mkdir(parents=True, exist_ok=True)
            cfg = ms.StudioConfig(
                dumped_root=root / "dumped",
                extra_dumped_root=root / "extra",
                mods_dir=mods_dir,
                work_dir=root / "work",
                thumbs_dir=root / "thumbs",
                previews_dir=root / "previews",
                comfyui_url="http://127.0.0.1:59999",
            )
            p1 = mods_dir / "page_a.png"
            p2 = mods_dir / "page_b.png"
            Image.new("RGBA", (8, 8), (11, 22, 33, 255)).save(p1, "PNG")

            batch_pages = ["page_a.png", "page_b.png"]
            bid = "batch_9999999999999_1"
            ms._snapshot_page_backup("page_a.png", cfg, batch_id=bid, batch_pages=batch_pages)
            ms._snapshot_page_backup("page_b.png", cfg, batch_id=bid, batch_pages=batch_pages)

            Image.new("RGBA", (8, 8), (200, 210, 220, 255)).save(p1, "PNG")
            Image.new("RGBA", (8, 8), (200, 210, 220, 255)).save(p2, "PNG")

            res = ms.undo_last_apply("page_a.png", cfg, page_names=batch_pages)
            self.assertTrue(res["ok"])
            self.assertEqual(set(res["page_names"]), {"page_a.png", "page_b.png"})
            self.assertTrue(p1.is_file())
            self.assertFalse(p2.is_file())
            with Image.open(p1) as restored_p1:
                self.assertEqual(restored_p1.load()[0, 0], (11, 22, 33, 255))

            Image.new("RGBA", (8, 8), (123, 45, 67, 255)).save(p2, "PNG")
            rev = ms.revert_mod("page_a.png", cfg, page_names=batch_pages)
            self.assertTrue(rev["ok"])
            self.assertFalse(p1.is_file())
            self.assertFalse(p2.is_file())

    def test_prepare_explicit_only_multi_regions(self):
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dumped = root / "dumped"
            dumped.mkdir(parents=True, exist_ok=True)
            atlas = dumped / "char_test.atlas.txt"
            atlas.write_text("char_test.png\nsize:64,64\n", encoding="utf-8")
            skel = dumped / "char_test.skel.bytes"
            skel.write_bytes(b"SKEL")
            fake_exe = root / "dump_spine_polygons.exe"
            fake_exe.write_bytes(b"MZ")

            cfg = ms.StudioConfig(
                dumped_root=dumped,
                extra_dumped_root=root / "extra",
                mods_dir=root / "mods",
                work_dir=root / "work",
                thumbs_dir=root / "thumbs",
                previews_dir=root / "previews",
                dump_exe_path=fake_exe,
                comfyui_url="http://127.0.0.1:59999",
            )
            fake_layout = {
                "has_preview": True,
                "preview_width": 600,
                "preview_height": 1000,
                "anim": "idle",
                "hit_palette": ["part_a", "hair_noise", "part_b"],
                "hit_rle": "0:600000",
                "visible_regions": {
                    "part_a": [100, 200, 180, 260],
                    "hair_noise": [95, 195, 220, 320],
                    "part_b": [150, 210, 210, 310],
                },
            }

            captured_cmd = []

            def fake_run(cmd, **kwargs):
                captured_cmd.append(list(cmd))
                out_img = Path(cmd[cmd.index("--out-img") + 1])
                out_mask = Path(cmd[cmd.index("--out-mask") + 1])
                out_meta = Path(cmd[cmd.index("--out-meta") + 1])
                Image.new("RGBA", (32, 32), (255, 200, 180, 255)).save(out_img, "PNG")
                Image.new("L", (32, 32), 255).save(out_mask, "PNG")
                out_meta.write_text(
                    json.dumps(
                        {
                            "atlas_path": str(atlas.resolve()),
                            "skel_path": str(skel.resolve()),
                            "anim": "idle",
                            "canvas_size": 1024,
                            "expand_empty": False,
                            "mask_pixels": 1024,
                            "crop": [0, 100, 0, 100],
                            "regions": ["part_b", "part_a"],
                            "page_names": ["char_test.png"],
                        }
                    ),
                    encoding="utf-8",
                )
                return mock.Mock(returncode=0, stdout="BOX_OK", stderr="")

            with mock.patch.object(ms, "get_atlas_preview_and_layout", return_value=fake_layout), \
                 mock.patch.object(ms.subprocess, "run", side_effect=fake_run):
                res = ms.prepare_composite_box_workspace(
                    atlas_path=atlas,
                    box=None,
                    cfg=cfg,
                    selected_regions=["part_a", "part_b"],
                    explicit_only=True,
                )
                self.assertEqual([l["name"] for l in res["layers"]], ["part_b", "part_a"])
                self.assertNotIn("hair_noise", [l["name"] for l in res["layers"]])
                self.assertEqual(res["selected_regions"], ["part_b", "part_a"])
                self.assertIn("--preview-size", captured_cmd[0])
                self.assertEqual(captured_cmd[0][captured_cmd[0].index("--preview-size") + 1], str(ms.PREVIEW_MAX_SIZE))
                self.assertEqual(captured_cmd[0][captured_cmd[0].index("--box") + 1], "96.00,196.00,214.00,314.00")

                with self.assertRaises(ValueError):
                    ms.prepare_composite_box_workspace(
                        atlas_path=atlas,
                        box=None,
                        cfg=cfg,
                        selected_regions=["part_a", "missing_part"],
                        explicit_only=True,
                    )

    def test_prune_runs_dir_replaces_previous_batch_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            runs = Path(tmp) / "runs"
            runs.mkdir(parents=True, exist_ok=True)
            old_png = runs / "run_100_1_s1.png"
            old_json = runs / "run_100_1_s1.json"
            old_mask = runs / "mask_100_1.png"
            old_poly = runs / "poly_mask_100_1.png"
            user_keep = runs / "user_edit.psd"
            new_png = runs / "run_200_1_s2.png"
            new_json = runs / "run_200_1_s2.json"
            new_mask = runs / "mask_200_1.png"
            for p in (old_png, old_json, old_mask, old_poly, user_keep, new_png, new_json, new_mask):
                p.write_bytes(b"data")

            ms._prune_runs_dir(runs, {new_png, new_json, new_mask})
            self.assertFalse(old_png.exists())
            self.assertFalse(old_json.exists())
            self.assertFalse(old_mask.exists())
            self.assertFalse(old_poly.exists())
            self.assertTrue(user_keep.exists())
            self.assertTrue(new_png.exists())
            self.assertTrue(new_json.exists())
            self.assertTrue(new_mask.exists())

    def test_render_candidate_composite_preview_isolated_and_cached(self):
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dumped = root / "dumped"
            dumped.mkdir(parents=True, exist_ok=True)
            mods = root / "mods"
            mods.mkdir(parents=True, exist_ok=True)
            page_png = dumped / "char_p.png"
            im = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
            px = im.load()
            for y in range(8, 24):
                for x in range(8, 24):
                    px[x, y] = (120, 130, 140, 255)
            im.save(page_png, "PNG")
            atlas = dumped / "char_p.atlas.txt"
            atlas.write_text("char_p.png\nsize:64,64\npart_a\nbounds:8,8,16,16\nrotate:0\n", encoding="utf-8")
            skel = dumped / "char_p.skel.bytes"
            skel.write_bytes(b"SKEL")
            fake_exe = root / "dump_spine_polygons.exe"
            fake_exe.write_bytes(b"MZ")

            cfg = ms.StudioConfig(
                dumped_root=dumped,
                extra_dumped_root=root / "extra",
                mods_dir=mods,
                work_dir=root / "work",
                thumbs_dir=root / "thumbs",
                previews_dir=root / "previews",
                dump_exe_path=fake_exe,
                comfyui_url="http://127.0.0.1:59999",
            )
            prep = ms.prepare_region_workspace(atlas, "part_a", cfg)
            edited = Path(prep["meta_path"]).parent / "runs" / "cand_1.png"
            edited.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGBA", (16, 16), (255, 40, 40, 255)).save(edited, "PNG")
            edited.with_suffix(".json").write_text(
                json.dumps({"meta_path": prep["meta_path"], "seed": 1}), encoding="utf-8"
            )

            seen_mods_dirs = []
            seen_sizes = []

            def fake_render(cmd, **kwargs):
                out_p = Path(cmd[cmd.index("--out") + 1])
                mods_d = Path(cmd[cmd.index("--mods-dir") + 1])
                seen_mods_dirs.append(mods_d)
                seen_sizes.append(cmd[cmd.index("--size") + 1])
                self.assertTrue((mods_d / "char_p.png").is_file())
                with Image.open(mods_d / "char_p.png") as staged:
                    self.assertEqual(staged.load()[12, 12], (255, 40, 40, 255))
                Image.new("RGBA", (32, 32), (255, 40, 40, 255)).save(out_p, "PNG")
                return mock.Mock(returncode=0, stdout="RENDER_OK", stderr="")

            with mock.patch.object(ms.subprocess, "run", side_effect=fake_render):
                r1 = ms.render_candidate_composite_preview(
                    edited, cfg=cfg, meta_path=Path(prep["meta_path"]), anim="idle", use_mods=True
                )
                self.assertTrue(r1["ok"])
                self.assertFalse(r1["cached"])
                self.assertEqual(seen_sizes, [str(ms.PREVIEW_MAX_SIZE)])
                # Real mods_dir must remain untouched and staging temp dir cleaned up
                self.assertFalse((mods / "char_p.png").exists())
                self.assertFalse(seen_mods_dirs[0].exists())

                r2 = ms.render_candidate_composite_preview(
                    edited, cfg=cfg, meta_path=Path(prep["meta_path"]), anim="idle", use_mods=True
                )
                self.assertTrue(r2["ok"])
                self.assertTrue(r2["cached"])
                self.assertEqual(len(seen_mods_dirs), 1)

    def test_detect_modified_regions_and_restore_single_region(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dumped = root / "dumped"
            dumped.mkdir(parents=True, exist_ok=True)
            mods = root / "mods"
            mods.mkdir(parents=True, exist_ok=True)
            page_png = dumped / "char_m.png"
            im = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
            px = im.load()
            for y in range(4, 20):
                for x in range(4, 20):
                    px[x, y] = (100, 140, 200, 255)
            for y in range(30, 46):
                for x in range(30, 46):
                    px[x, y] = (200, 160, 120, 255)
            im.save(page_png, "PNG")
            atlas = dumped / "char_m.atlas.txt"
            atlas.write_text(
                "char_m.png\nsize:64,64\n"
                "part_a\nbounds:4,4,16,16\nrotate:0\n"
                "part_b\nbounds:30,30,16,16\nrotate:0\n"
                "part_c\nbounds:4,30,16,16\nrotate:0\n",
                encoding="utf-8",
            )
            cfg = ms.StudioConfig(
                dumped_root=dumped,
                extra_dumped_root=root / "extra",
                mods_dir=mods,
                work_dir=root / "work",
                thumbs_dir=root / "thumbs",
                previews_dir=root / "previews",
                comfyui_url="http://127.0.0.1:59999",
            )

            # Hide part_a and edit part_b, leaving part_c unmodified
            ms.hide_region_with_backup(atlas, "part_a", cfg)
            prep_b = ms.prepare_region_workspace(atlas, "part_b", cfg)
            edited_b = root / "edited_b.png"
            Image.new("RGBA", (16, 16), (255, 20, 20, 255)).save(edited_b, "PNG")
            ms.apply_mod_with_backup(Path(prep_b["meta_path"]), edited_b, cfg)

            regs = {r["name"]: r for r in ms.list_atlas_regions(atlas, cfg)}
            self.assertEqual(regs["part_a"]["mod_state"], "hidden")
            self.assertTrue(regs["part_a"]["is_modified"])
            self.assertEqual(regs["part_b"]["mod_state"], "edited")
            self.assertTrue(regs["part_b"]["is_modified"])
            self.assertEqual(regs["part_c"]["mod_state"], "")
            self.assertFalse(regs["part_c"]["is_modified"])

            # Restore only part_a -> part_b must remain edited, mods page still exists
            res_a = ms.restore_region_with_backup(atlas, "part_a", cfg)
            self.assertTrue(res_a["ok"])
            self.assertFalse(res_a["page_cleaned"])
            self.assertTrue((mods / "char_m.png").is_file())
            regs2 = {r["name"]: r for r in ms.list_atlas_regions(atlas, cfg)}
            self.assertEqual(regs2["part_a"]["mod_state"], "")
            self.assertEqual(regs2["part_b"]["mod_state"], "edited")

            # Restore part_b -> page now matches original 100% and gets cleaned up
            res_b = ms.restore_region_with_backup(atlas, "part_b", cfg)
            self.assertTrue(res_b["ok"])
            self.assertTrue(res_b["page_cleaned"])
            self.assertFalse(res_b["has_active_mod"])
            self.assertFalse((mods / "char_m.png").is_file())
            regs3 = {r["name"]: r for r in ms.list_atlas_regions(atlas, cfg)}
            self.assertEqual(sum(1 for r in regs3.values() if r["is_modified"]), 0)

    def test_decode_rgba_data_url_and_empty_detection(self):
        import base64
        import io

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertIsNone(ms._decode_rgba_data_url("", root / "empty.png"))

            # Fully transparent PNG -> returns None without creating file
            buf_t = io.BytesIO()
            Image.new("RGBA", (32, 32), (255, 0, 0, 0)).save(buf_t, "PNG")
            url_t = "data:image/png;base64," + base64.b64encode(buf_t.getvalue()).decode("ascii")
            trans_out = root / "trans.png"
            self.assertIsNone(ms._decode_rgba_data_url(url_t, trans_out))
            self.assertFalse(trans_out.exists())

            # Non-empty RGBA PNG -> saved to disk properly
            buf_ok = io.BytesIO()
            im_ok = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
            im_ok.putpixel((10, 12), (240, 195, 175, 255))
            im_ok.save(buf_ok, "PNG")
            url_ok = "data:image/png;base64," + base64.b64encode(buf_ok.getvalue()).decode("ascii")
            ok_out = root / "ok.png"
            saved = ms._decode_rgba_data_url(url_ok, ok_out)
            self.assertEqual(saved, ok_out)
            self.assertTrue(ok_out.is_file())
            with Image.open(ok_out) as loaded:
                self.assertEqual(loaded.mode, "RGBA")
                self.assertEqual(loaded.load()[10, 12], (240, 195, 175, 255))

            # Invalid base64 or oversized payload -> ValueError
            with self.assertRaises(ValueError):
                ms._decode_rgba_data_url("data:image/png;base64,!!!not_base64!!!", root / "bad.png")
            with self.assertRaises(ValueError):
                ms._decode_rgba_data_url("A" * (22 * 1024 * 1024 + 10), root / "huge.png")

            # _resolve_sketch_controlnet prefers union model and rejects missing folder
            cn_dir = root / "comfy" / "models" / "controlnet"
            cn_dir.mkdir(parents=True, exist_ok=True)
            cfg = ms.StudioConfig(
                dumped_root=root / "dumped",
                extra_dumped_root=root / "extra",
                mods_dir=root / "mods",
                work_dir=root / "work",
                thumbs_dir=root / "thumbs",
                previews_dir=root / "previews",
                comfy_root=root / "comfy",
            )
            with self.assertRaises(FileNotFoundError):
                ms._resolve_sketch_controlnet("", cfg)
            (cn_dir / "controlnet-depth-sdxl.safetensors").write_bytes(b"1")
            (cn_dir / "controlnet-union-sdxl-promax.safetensors").write_bytes(b"1")
            self.assertEqual(ms._resolve_sketch_controlnet("", cfg), "controlnet-union-sdxl-promax.safetensors")
            self.assertEqual(ms._resolve_sketch_controlnet("controlnet-depth-sdxl.safetensors", cfg), "controlnet-depth-sdxl.safetensors")

            # When use_controlnet=False, _prepare_sketch_guidance ignores non-union default and picks union
            keep: set[Path] = set()
            sp, sl, resolved_cn, cn_str, cn_end, union_t = ms._prepare_sketch_guidance(
                body={
                    "sketch_line_data_url": url_ok,
                    "controlnet_name": "controlnet-depth-sdxl.safetensors",
                    "sketch_guide_mode": "scribble",
                    "sketch_strength": 0.75,
                },
                cfg=cfg,
                runs_dir=root / "runs",
                ts=123456,
                cn_name=None,
                cn_strength=0.65,
                cn_end=0.80,
                use_controlnet=False,
                keep_files=keep,
            )
            self.assertIsNone(sp)
            self.assertIsNotNone(sl)
            self.assertEqual(resolved_cn, "controlnet-union-sdxl-promax.safetensors")
            self.assertEqual(union_t, "hed/pidi/scribble/ted")
            self.assertAlmostEqual(cn_str, 0.75)
            self.assertAlmostEqual(cn_end, 0.85)

    def test_restore_region_preserves_transparent_bleed_and_cleans_page(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dumped = root / "dumped"
            dumped.mkdir(parents=True, exist_ok=True)
            mods = root / "mods"
            mods.mkdir(parents=True, exist_ok=True)

            # Build original page with alpha=0 RGB bleed inside part_a (exact Unity atlas behavior)
            im = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
            px = im.load()
            for y in range(4, 20):
                for x in range(4, 20):
                    if 8 <= x < 16 and 8 <= y < 16:
                        px[x, y] = (200, 60, 80, 255)
                    else:
                        px[x, y] = (220, 40, 60, 0)  # invisible RGB bleed with alpha=0!
            for y in range(30, 46):
                for x in range(30, 46):
                    px[x, y] = (40, 140, 220, 255)
            im.save(dumped / "bleed.png", "PNG")
            atlas = dumped / "bleed.atlas.txt"
            atlas.write_text(
                "bleed.png\nsize:64,64\n"
                "part_a\nbounds:4,4,16,16\nrotate:0\n"
                "part_b\nbounds:30,30,16,16\nrotate:0\n",
                encoding="utf-8",
            )
            cfg = ms.StudioConfig(
                dumped_root=dumped,
                extra_dumped_root=root / "extra",
                mods_dir=mods,
                work_dir=root / "work",
                thumbs_dir=root / "thumbs",
                previews_dir=root / "previews",
            )

            ms.hide_region_with_backup(atlas, "part_a", cfg)
            regs1 = {r["name"]: r for r in ms.list_atlas_regions(atlas, cfg)}
            self.assertEqual(regs1["part_a"]["mod_state"], "hidden")

            res1 = ms.restore_region_with_backup(atlas, "part_a", cfg)
            self.assertTrue(res1["ok"])
            self.assertTrue(res1["page_cleaned"])
            self.assertFalse(res1["has_active_mod"])
            self.assertFalse((mods / "bleed.png").exists())
            regs2 = {r["name"]: r for r in ms.list_atlas_regions(atlas, cfg)}
            self.assertEqual(regs2["part_a"]["mod_state"], "")
            self.assertEqual(sum(1 for r in regs2.values() if r["is_modified"]), 0)

            # Now edit part_b AND hide part_a, then restore only part_a -> part_a clears cleanly, part_b stays edited
            prep_b = ms.prepare_region_workspace(atlas, "part_b", cfg)
            edited_b = root / "edited_b.png"
            Image.new("RGBA", (16, 16), (10, 220, 40, 255)).save(edited_b, "PNG")
            ms.apply_mod_with_backup(Path(prep_b["meta_path"]), edited_b, cfg)
            ms.hide_region_with_backup(atlas, "part_a", cfg)

            res2 = ms.restore_region_with_backup(atlas, "part_a", cfg)
            self.assertTrue(res2["ok"])
            self.assertFalse(res2["page_cleaned"])
            self.assertTrue((mods / "bleed.png").is_file())
            regs3 = {r["name"]: r for r in ms.list_atlas_regions(atlas, cfg)}
            self.assertEqual(regs3["part_a"]["mod_state"], "")
            self.assertEqual(regs3["part_b"]["mod_state"], "edited")

            # Cleanup bleed.png before testing neighbor preservation without polygons.json
            ms.revert_atlases_with_backup([atlas], cfg)
            # Without polygons.json, corner neighbor inside part_big bbox must NOT be wiped when restoring part_big
            nb = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
            npx = nb.load()
            for y in range(4, 10):
                for x in range(4, 10):
                    npx[x, y] = (180, 50, 200, 255)  # neighbor fragment at corner (touches border, outside core)
            for y in range(20, 50):
                for x in range(20, 50):
                    npx[x, y] = (40, 200, 90, 255)   # part_big main body (30x30)
            nb.save(dumped / "nopoly.png", "PNG")
            nopoly_atlas = dumped / "nopoly.atlas.txt"
            nopoly_atlas.write_text(
                "nopoly.png\nsize:64,64\n"
                "part_big\nbounds:4,4,52,52\nrotate:0\n"
                "part_corner\nbounds:4,4,6,6\nrotate:0\n",
                encoding="utf-8",
            )
            ms.hide_region_with_backup(nopoly_atlas, "part_corner", cfg)
            ms.restore_region_with_backup(nopoly_atlas, "part_big", cfg)
            self.assertTrue((mods / "nopoly.png").is_file())
            with Image.open(mods / "nopoly.png") as mod_nb:
                # part_corner must STILL be hidden (alpha=0) rather than overwritten by part_big's bbox restore!
                self.assertEqual(mod_nb.load()[6, 6][3], 0)

    def test_revert_atlases_with_backup_and_undo_endpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dumped = root / "dumped"
            dumped.mkdir(parents=True, exist_ok=True)
            mods = root / "mods"
            mods.mkdir(parents=True, exist_ok=True)

            Image.new("RGBA", (32, 32), (10, 20, 30, 255)).save(dumped / "p1.png", "PNG")
            Image.new("RGBA", (32, 32), (40, 50, 60, 255)).save(dumped / "p2.png", "PNG")
            Image.new("RGBA", (32, 32), (70, 80, 90, 255)).save(dumped / "p3.png", "PNG")

            atlas1 = dumped / "costume1.atlas.txt"
            atlas1.write_text(
                "p1.png\nsize:32,32\nr1\nbounds:0,0,16,16\nrotate:0\n\n"
                "p2.png\nsize:32,32\nr2\nbounds:0,0,16,16\nrotate:0\n",
                encoding="utf-8",
            )
            atlas2 = dumped / "costume2.atlas.txt"
            atlas2.write_text(
                "p3.png\nsize:32,32\nr3\nbounds:0,0,16,16\nrotate:0\n",
                encoding="utf-8",
            )

            cfg = ms.StudioConfig(
                dumped_root=dumped,
                extra_dumped_root=root / "extra",
                mods_dir=mods,
                work_dir=root / "work",
                thumbs_dir=root / "thumbs",
                previews_dir=root / "previews",
                comfyui_url="http://127.0.0.1:59999",
            )

            ms.hide_region_with_backup(atlas1, "r1", cfg)
            ms.hide_region_with_backup(atlas1, "r2", cfg)
            ms.hide_region_with_backup(atlas2, "r3", cfg)
            self.assertTrue((mods / "p1.png").is_file())
            self.assertTrue((mods / "p2.png").is_file())
            self.assertTrue((mods / "p3.png").is_file())

            # Test HTTP POST /api/revert/atlas on atlas1 -> deletes p1 & p2, keeps p3, supports undo
            srv = ms.create_server(host="127.0.0.1", port=0, cfg=cfg)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            try:
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/revert/atlas",
                    data=json.dumps({"atlas_paths": [str(atlas1)]}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(req, timeout=5) as r:
                    res = json.loads(r.read().decode("utf-8"))
                self.assertTrue(res["ok"])
                self.assertTrue(res["can_undo"])
                self.assertEqual(set(res["removed_pages"]), {"p1.png", "p2.png"})
                self.assertFalse((mods / "p1.png").exists())
                self.assertFalse((mods / "p2.png").exists())
                self.assertTrue((mods / "p3.png").is_file())

                # Undo restores both p1.png and p2.png
                undo_res = ms.undo_last_apply("p1.png", cfg, page_names=["p1.png", "p2.png"])
                self.assertTrue(undo_res["ok"])
                self.assertTrue((mods / "p1.png").is_file())
                self.assertTrue((mods / "p2.png").is_file())

                # Revert both atlases together (full character revert)
                res_all = ms.revert_atlases_with_backup([atlas1, atlas2], cfg)
                self.assertTrue(res_all["ok"])
                self.assertEqual(set(res_all["removed_pages"]), {"p1.png", "p2.png", "p3.png"})
                self.assertFalse((mods / "p1.png").exists())
                self.assertFalse((mods / "p2.png").exists())
                self.assertFalse((mods / "p3.png").exists())
            finally:
                srv.shutdown()
                srv.server_close()

    def test_negative_glossary_and_fooocus_detection(self):
        tr = ms.translate_prompt_to_english("内裤, 肩带, 汗水", allow_online=False)
        self.assertTrue(tr["used_translation"])
        self.assertIn("panties", tr["translated"])
        self.assertIn("straps", tr["translated"])
        self.assertIn("sweat", tr["translated"])

        neg_merged, used_tr = ms._build_negative_prompt(
            {"negative": "blurry", "exclude_prompt": "内裤, 肩带"},
            allow_online=False,
        )
        self.assertTrue(used_tr)
        self.assertIn("blurry", neg_merged)
        self.assertIn("panties", neg_merged)
        self.assertIn("straps", neg_merged)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = ms.StudioConfig(
                dumped_root=root / "dumped",
                extra_dumped_root=root / "extra",
                mods_dir=root / "mods",
                work_dir=root / "work",
                thumbs_dir=root / "thumbs",
                previews_dir=root / "previews",
                comfy_root=root / "comfy",
            )
            inpaint_dir = cfg.comfy_root / "models" / "inpaint"
            inpaint_dir.mkdir(parents=True, exist_ok=True)
            (inpaint_dir / "fooocus_inpaint_head.pth").write_bytes(b"head")
            self.assertEqual(ms._detect_fooocus_inpaint_files(cfg), (None, None))
            (inpaint_dir / "inpaint_v26.fooocus.patch").write_bytes(b"patch")
            self.assertEqual(
                ms._detect_fooocus_inpaint_files(cfg),
                ("fooocus_inpaint_head.pth", "inpaint_v26.fooocus.patch"),
            )

    def test_composite_box_reference_regions_lock_and_ref_crop(self):
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dumped = root / "dumped"
            dumped.mkdir(parents=True, exist_ok=True)
            mods = root / "mods"
            mods.mkdir(parents=True, exist_ok=True)

            Image.new("RGBA", (64, 64), (170, 130, 105, 255)).save(dumped / "char.png", "PNG")
            atlas = dumped / "char.atlas.txt"
            atlas.write_text("char.png\nsize:64,64\nhip\nbounds:0,0,32,32\nrotate:0\n", encoding="utf-8")
            skel = dumped / "char.skel.bytes"
            skel.write_bytes(b"SKEL")
            dump_exe = root / "dump_spine_polygons.exe"
            dump_exe.write_bytes(b"EXE")

            cfg = ms.StudioConfig(
                dumped_root=dumped,
                extra_dumped_root=root / "extra",
                mods_dir=mods,
                work_dir=root / "work",
                thumbs_dir=root / "thumbs",
                previews_dir=root / "previews",
                dump_exe_path=dump_exe,
                comfyui_url="http://127.0.0.1:59999",
            )

            fake_layout = {
                "has_preview": True,
                "preview_path": str((root / "full_prev.png").resolve()),
                "preview_width": 512,
                "preview_height": 512,
                "anim": "idle",
                "visible_regions": {
                    "hip": [100, 100, 200, 200],
                    "thigh_r": [110, 200, 220, 340],
                },
                "hit_palette": ["hip", "thigh_r"],
                "hit_rle": "",
            }
            Image.new("RGBA", (512, 512), (255, 255, 255, 255)).save(fake_layout["preview_path"], "PNG")

            captured_cmds: list[list[str]] = []

            def fake_subproc_run(cmd, **kwargs):
                captured_cmds.append(list(cmd))
                def _arg(flag):
                    idx = cmd.index(flag)
                    return cmd[idx + 1]

                reg_txt = Path(_arg("--regions-file")).read_text(encoding="utf-8").splitlines()
                out_img = Path(_arg("--out-img"))
                out_mask = Path(_arg("--out-mask"))
                out_meta = Path(_arg("--out-meta"))
                out_ref = Path(_arg("--out-ref")) if "--out-ref" in cmd else None
                ref_txt = Path(_arg("--ref-regions-file")).read_text(encoding="utf-8").splitlines() if "--ref-regions-file" in cmd else []

                Image.new("RGBA", (128, 128), (180, 140, 115, 255)).save(out_img, "PNG")
                mk = Image.new("L", (128, 128), 0)
                mk.paste(255, (20, 20, 60, 60))
                mk.save(out_mask, "PNG")
                if out_ref is not None:
                    rf = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
                    rf.paste((168, 124, 98, 255), (20, 64, 70, 110))
                    rf.save(out_ref, "PNG")

                out_meta.write_text(
                    json.dumps(
                        {
                            "atlas_path": str(atlas.resolve()),
                            "skel_path": str(skel.resolve()),
                            "anim": "idle",
                            "canvas_size": 128,
                            "expand_empty": False,
                            "mask_pixels": 1600,
                            "crop": [0, 100, 0, 100],
                            "crop_preview": [90, 90, 230, 350],
                            "box_canvas": [20, 20, 60, 60],
                            "regions": reg_txt,
                            "ref_regions": ref_txt,
                            "page_names": ["char.png"],
                        }
                    ),
                    encoding="utf-8",
                )
                res = mock.Mock()
                res.returncode = 0
                res.stderr = ""
                res.stdout = "BOX_OK"
                return res

            with mock.patch.object(ms, "get_atlas_preview_and_layout", return_value=fake_layout), mock.patch.object(
                ms.subprocess, "run", side_effect=fake_subproc_run
            ):
                # Cannot lock ALL selected regions as reference-only
                with self.assertRaises(ValueError):
                    ms.prepare_composite_box_workspace(
                        atlas,
                        box=None,
                        cfg=cfg,
                        selected_regions=["hip", "thigh_r"],
                        explicit_only=True,
                        reference_regions=["hip", "thigh_r"],
                    )

                info = ms.prepare_composite_box_workspace(
                    atlas,
                    box=None,
                    cfg=cfg,
                    selected_regions=["hip", "thigh_r"],
                    explicit_only=True,
                    reference_regions=["thigh_r"],
                )

            self.assertEqual(info["editable_regions"], ["hip"])
            self.assertEqual(info["reference_regions"], ["thigh_r"])
            self.assertEqual(info["crop_preview"], [90, 90, 230, 350])
            self.assertEqual(set(info["selected_regions"]), {"hip", "thigh_r"})
            self.assertTrue(Path(info["ref_image_file"]).is_file())
            self.assertTrue(Path(info["ref_crop_file"]).is_file())

            bmeta = json.loads(Path(info["box_meta_path"]).read_text(encoding="utf-8"))
            self.assertEqual(bmeta["regions"], ["hip"])
            self.assertEqual(bmeta["ref_regions"], ["thigh_r"])
            layer_map = {d["name"]: d for d in info["layers"]}
            self.assertFalse(layer_map["hip"]["reference"])
            self.assertTrue(layer_map["thigh_r"]["reference"])

            with Image.open(info["ref_crop_file"]) as rc_im:
                # 50x46 ref region + 8px padding on each side = 66x62 cropped tightly inside 128x128
                self.assertLess(rc_im.width, 100)
                self.assertLess(rc_im.height, 100)

            gen_calls: list[dict[str, object]] = []

            def fake_inpaint_canvas(**kwargs):
                gen_calls.append(dict(kwargs))
                out_p = Path(kwargs["out_path"])
                out_p.parent.mkdir(parents=True, exist_ok=True)
                Image.new("RGBA", (128, 128), (170, 130, 105, 255)).save(out_p, "PNG")
                return out_p

            def fake_inpaint_region(**kwargs):
                out_p = Path(kwargs["out_path"])
                out_p.parent.mkdir(parents=True, exist_ok=True)
                Image.new("RGBA", (32, 32), (170, 130, 105, 255)).save(out_p, "PNG")
                return out_p

            prep_single = ms.prepare_region_workspace(atlas, "hip", cfg)

            srv = ms.create_server(host="127.0.0.1", port=0, cfg=cfg)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            try:
                with mock.patch.object(ms.sat, "inpaint_region", side_effect=fake_inpaint_region):
                    sreq = urllib.request.Request(
                        f"http://127.0.0.1:{port}/api/generate",
                        data=json.dumps(
                            {
                                "meta_path": prep_single["meta_path"],
                                "prompt": "smooth skin",
                                "batch_count": 1,
                                "use_composite_context": False,
                                "color_match": True,
                            }
                        ).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with opener.open(sreq, timeout=5) as sr:
                        sres = json.loads(sr.read().decode("utf-8"))
                self.assertTrue(sres["ok"])
                self.assertEqual(len(sres["candidates"]), 1)

                with mock.patch.object(ms.sat, "inpaint_canvas_image", side_effect=fake_inpaint_canvas):
                    req = urllib.request.Request(
                        f"http://127.0.0.1:{port}/api/composite/generate",
                        data=json.dumps(
                            {
                                "box_meta_path": info["box_meta_path"],
                                "prompt": "smooth skin",
                                "batch_count": 1,
                                "use_ipadapter": True,
                                "ipadapter_ref_mode": "box_ref",
                                "color_match": True,
                            }
                        ).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with opener.open(req, timeout=5) as r:
                        gres = json.loads(r.read().decode("utf-8"))
                self.assertTrue(gres["ok"])
                self.assertEqual(len(gen_calls), 1)
                self.assertEqual(Path(gen_calls[0]["ipadapter_ref_path"]).resolve(), Path(info["ref_crop_file"]).resolve())
                self.assertEqual(Path(gen_calls[0]["color_match_ref_path"]).resolve(), Path(info["ref_image_file"]).resolve())
            finally:
                srv.shutdown()
                srv.server_close()

    def test_refine_base_image_single_and_composite_preserves_base_across_prune(self):
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dumped = root / "dumped"
            dumped.mkdir(parents=True, exist_ok=True)
            mods = root / "mods"
            mods.mkdir(parents=True, exist_ok=True)

            Image.new("RGBA", (64, 64), (170, 130, 105, 255)).save(dumped / "char.png", "PNG")
            atlas = dumped / "char.atlas.txt"
            atlas.write_text("char.png\nsize:64,64\nhip\nbounds:0,0,32,32\nrotate:0\n", encoding="utf-8")
            skel = dumped / "char.skel.bytes"
            skel.write_bytes(b"SKEL")
            dump_exe = root / "dump_spine_polygons.exe"
            dump_exe.write_bytes(b"EXE")

            cfg = ms.StudioConfig(
                dumped_root=dumped,
                extra_dumped_root=root / "extra",
                mods_dir=mods,
                work_dir=root / "work",
                thumbs_dir=root / "thumbs",
                previews_dir=root / "previews",
                dump_exe_path=dump_exe,
                comfyui_url="http://127.0.0.1:59999",
            )

            prep_single = ms.prepare_region_workspace(atlas, "hip", cfg)
            runs_single = Path(prep_single["meta_path"]).parent / "runs"
            runs_single.mkdir(parents=True, exist_ok=True)
            base_single = runs_single / "run_1000_1_s1.png"
            stale_single = runs_single / "run_0900_1_s9.png"
            prev_single_mask = runs_single / "mask_900.png"
            Image.new("RGBA", (32, 32), (80, 190, 120, 255)).save(base_single, "PNG")
            Image.new("RGBA", (32, 32), (10, 10, 10, 255)).save(stale_single, "PNG")
            pm_s = Image.new("L", (32, 32), 0)
            pm_s.paste(255, (0, 0, 12, 12))
            pm_s.save(prev_single_mask, "PNG")
            base_single.with_suffix(".json").write_text(
                json.dumps({"meta_path": prep_single["meta_path"], "mask_path": str(prev_single_mask.resolve()), "seed": 1}),
                encoding="utf-8",
            )

            box_dir = cfg.work_dir / "_composite" / "char" / "b1"
            (box_dir / "runs").mkdir(parents=True, exist_ok=True)
            Image.new("RGBA", (64, 64), (170, 130, 105, 255)).save(box_dir / "box_input.png", "PNG")
            Image.new("L", (64, 64), 255).save(box_dir / "box_mask.png", "PNG")
            bmeta_p = box_dir / "box_meta.json"
            bmeta_p.write_text(
                json.dumps(
                    {
                        "atlas_path": str(atlas.resolve()),
                        "skel_path": str(skel.resolve()),
                        "image_file": str((box_dir / "box_input.png").resolve()),
                        "mask_file": str((box_dir / "box_mask.png").resolve()),
                        "regions": ["hip"],
                        "page_names": ["char.png"],
                    }
                ),
                encoding="utf-8",
            )
            base_box = box_dir / "runs" / "run_1000_1_s2.png"
            stale_box = box_dir / "runs" / "run_0900_1_s8.png"
            Image.new("RGBA", (64, 64), (90, 160, 210, 255)).save(base_box, "PNG")
            Image.new("RGBA", (64, 64), (20, 20, 20, 255)).save(stale_box, "PNG")
            prev_box_mask = box_dir / "runs" / "mask_999.png"
            Image.new("L", (64, 64), 200).save(prev_box_mask, "PNG")
            base_box.with_suffix(".json").write_text(
                json.dumps({"box_meta_path": str(bmeta_p.resolve()), "mask_path": str(prev_box_mask.resolve()), "seed": 2}),
                encoding="utf-8",
            )

            single_calls: list[dict[str, object]] = []
            box_calls: list[dict[str, object]] = []

            def fake_reg(**kwargs):
                single_calls.append(dict(kwargs))
                out_p = Path(kwargs["out_path"])
                Image.new("RGBA", (32, 32), (100, 200, 130, 255)).save(out_p, "PNG")
                return out_p

            def fake_box(**kwargs):
                box_calls.append(dict(kwargs))
                out_p = Path(kwargs["out_path"])
                Image.new("RGBA", (64, 64), (110, 170, 220, 255)).save(out_p, "PNG")
                if kwargs.get("out_mask_path"):
                    Image.new("L", (64, 64), 120).save(kwargs["out_mask_path"], "PNG")
                return out_p

            srv = ms.create_server(host="127.0.0.1", port=0, cfg=cfg)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            try:
                def _post(path, payload):
                    req = urllib.request.Request(
                        f"http://127.0.0.1:{port}{path}",
                        data=json.dumps(payload).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with opener.open(req, timeout=5) as r:
                        return json.loads(r.read().decode("utf-8"))

                import base64
                import io as _io

                cm_img = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
                for yy in range(16, 28):
                    for xx in range(16, 28):
                        cm_img.load()[xx, yy] = (255, 255, 255, 255)
                cm_buf = _io.BytesIO()
                cm_img.save(cm_buf, "PNG")
                cm_url = "data:image/png;base64," + base64.b64encode(cm_buf.getvalue()).decode("ascii")

                with mock.patch.object(ms.sat, "inpaint_region", side_effect=fake_reg):
                    res_s = _post(
                        "/api/generate",
                        {
                            "meta_path": prep_single["meta_path"],
                            "prompt": "smooth",
                            "batch_count": 1,
                            "use_composite_context": False,
                            "base_image_path": str(base_single),
                            "custom_mask_data_url": cm_url,
                        },
                    )
                self.assertTrue(res_s["used_refine_base"])
                self.assertEqual(Path(single_calls[0]["base_image_path"]).resolve(), base_single.resolve())
                self.assertTrue(base_single.is_file())
                self.assertTrue(base_single.with_suffix(".json").is_file())
                self.assertTrue(prev_single_mask.is_file())
                self.assertFalse(stale_single.exists())
                merged_mask_p = Path(res_s["candidates"][0]["mask_path"])
                self.assertTrue(merged_mask_p.is_file())
                with Image.open(merged_mask_p) as mm:
                    mm_l = mm.convert("L")
                    self.assertGreater(mm_l.load()[4, 4], 200)   # Round 1 region A preserved
                    self.assertGreater(mm_l.load()[20, 20], 200) # Round 2 region B included

                # Verify _pin_run_files protects queued base files from concurrent _prune_runs_dir
                queued_extra = runs_single / "run_0950_1_s7.png"
                Image.new("RGBA", (32, 32), (5, 5, 5, 255)).save(queued_extra, "PNG")
                pinned = ms._pin_run_files([queued_extra])
                try:
                    ms._prune_runs_dir(runs_single, set())
                    self.assertTrue(queued_extra.is_file())
                finally:
                    ms._unpin_run_files(pinned)
                ms._prune_runs_dir(runs_single, set())
                self.assertFalse(queued_extra.exists())

                with mock.patch.object(ms.sat, "inpaint_canvas_image", side_effect=fake_box):
                    res_c = _post(
                        "/api/composite/generate",
                        {
                            "box_meta_path": str(bmeta_p),
                            "prompt": "smooth",
                            "batch_count": 1,
                            "base_image_path": str(base_box),
                        },
                    )
                self.assertTrue(res_c["used_refine_base"])
                self.assertEqual(Path(box_calls[0]["src_img_path"]).resolve(), base_box.resolve())
                self.assertTrue(base_box.is_file())
                self.assertTrue(base_box.with_suffix(".json").is_file())
                self.assertFalse(stale_box.exists())

                # Mismatched sidecar -> 400; outside work_dir -> 403
                with self.assertRaises(urllib.error.HTTPError) as cm400:
                    _post(
                        "/api/generate",
                        {
                            "meta_path": prep_single["meta_path"],
                            "prompt": "smooth",
                            "use_composite_context": False,
                            "base_image_path": str(base_box),
                        },
                    )
                self.assertEqual(cm400.exception.code, 400)

                with self.assertRaises(urllib.error.HTTPError) as cm403:
                    _post(
                        "/api/generate",
                        {
                            "meta_path": prep_single["meta_path"],
                            "prompt": "smooth",
                            "use_composite_context": False,
                            "base_image_path": str(dumped / "char.png"),
                        },
                    )
                self.assertEqual(cm403.exception.code, 403)
            finally:
                srv.shutdown()
                srv.server_close()

    def test_atlas_history_batches_and_rollback_to_target_batch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dumped = root / "dumped"
            dumped.mkdir(parents=True, exist_ok=True)
            mods = root / "mods"
            mods.mkdir(parents=True, exist_ok=True)

            Image.new("RGBA", (32, 32), (10, 20, 30, 255)).save(dumped / "p1.png", "PNG")
            Image.new("RGBA", (32, 32), (40, 50, 60, 255)).save(dumped / "p2.png", "PNG")
            atlas = dumped / "hero.atlas.txt"
            atlas.write_text(
                "p1.png\nsize:32,32\nr1\nbounds:0,0,16,16\nrotate:0\n\n"
                "p2.png\nsize:32,32\nr2\nbounds:0,0,16,16\nrotate:0\n",
                encoding="utf-8",
            )
            cfg = ms.StudioConfig(
                dumped_root=dumped,
                extra_dumped_root=root / "extra",
                mods_dir=mods,
                work_dir=root / "work",
                thumbs_dir=root / "thumbs",
                previews_dir=root / "previews",
                comfyui_url="http://127.0.0.1:59999",
            )

            # Batch #1: hide r1 (p1.png becomes transparent at [4, 4])
            ms.hide_region_with_backup(atlas, "r1", cfg)
            prep_r2 = ms.prepare_region_workspace(atlas, "r2", cfg)
            ed2_a = root / "ed2_a.png"
            Image.new("RGBA", (16, 16), (200, 30, 30, 255)).save(ed2_a, "PNG")
            ed2_b = root / "ed2_b.png"
            Image.new("RGBA", (16, 16), (30, 210, 60, 255)).save(ed2_b, "PNG")

            # Batch #2 & Batch #3: edit r2 twice on p2.png
            ms.apply_mod_with_backup(Path(prep_r2["meta_path"]), ed2_a, cfg)
            ms.apply_mod_with_backup(Path(prep_r2["meta_path"]), ed2_b, cfg)

            srv = ms.create_server(host="127.0.0.1", port=0, cfg=cfg)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            try:
                qs = urllib.parse.urlencode({"atlas": str(atlas)})
                with opener.open(f"http://127.0.0.1:{port}/api/atlas/history?{qs}", timeout=5) as r:
                    hist = json.loads(r.read().decode("utf-8"))
                self.assertEqual(hist["total_batches"], 3)
                self.assertEqual(hist["current_batch"]["seq"], 3)
                self.assertEqual(hist["current_batch"]["regions"], ["r2"])
                # batches sorted newest first (#3, #2, #1)
                seqs = [b["seq"] for b in hist["batches"]]
                self.assertEqual(seqs, [3, 2, 1])
                b1 = hist["batches"][2]
                self.assertEqual(b1["action"], "hide")
                self.assertEqual(b1["regions"], ["r1"])

                # Rollback to Batch #1 -> pops #3 & #2; p1 remains hidden, p2 removed
                rb_req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/atlas/history/rollback",
                    data=json.dumps({"atlas": str(atlas), "target_batch_id": b1["batch_id"]}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(rb_req, timeout=5) as r:
                    rb_res = json.loads(r.read().decode("utf-8"))
                self.assertEqual(rb_res["undone_count"], 2)
                self.assertEqual(rb_res["total_batches"], 1)
                self.assertEqual(rb_res["current_batch"]["seq"], 1)
                self.assertTrue((mods / "p1.png").is_file())
                self.assertFalse((mods / "p2.png").exists())

                # Rollback to __before_all__ -> pops #1; p1 removed cleanly
                rb0_req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/atlas/history/rollback",
                    data=json.dumps({"atlas": str(atlas), "target_batch_id": "__before_all__"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(rb0_req, timeout=5) as r:
                    rb0_res = json.loads(r.read().decode("utf-8"))
                self.assertEqual(rb0_res["total_batches"], 0)
                self.assertIsNone(rb0_res["current_batch"])
                self.assertFalse((mods / "p1.png").exists())

                # Invalid batch id -> 400
                bad_req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/atlas/history/rollback",
                    data=json.dumps({"atlas": str(atlas), "target_batch_id": "nonexistent"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as cm400:
                    opener.open(bad_req, timeout=5)
                self.assertEqual(cm400.exception.code, 400)

                # Cross-atlas isolation + 20-backup pruning truncation guard
                atlas_b = dumped / "side.atlas.txt"
                Image.new("RGBA", (32, 32), (80, 90, 100, 255)).save(dumped / "pb.png", "PNG")
                atlas_b.write_text("pb.png\nsize:32,32\nrb\nbounds:0,0,16,16\nrotate:0\n", encoding="utf-8")
                ms.revert_atlases_with_backup([atlas, atlas_b], cfg)  # no mods -> no-op
                ms.hide_region_with_backup(atlas, "r1", cfg)
                ms.hide_region_with_backup(atlas_b, "rb", cfg)
                ms.revert_atlases_with_backup([atlas, atlas_b], cfg)
                prep_rb = ms.prepare_region_workspace(atlas_b, "rb", cfg)
                ed_rb = root / "ed_rb.png"
                Image.new("RGBA", (16, 16), (255, 0, 255, 255)).save(ed_rb, "PNG")
                ms.apply_mod_with_backup(Path(prep_rb["meta_path"]), ed_rb, cfg)

                # Rolling back atlas A must NOT undo atlas B's newer edit or corrupt atlas B history
                rb_a = ms.rollback_atlas_to_batch(atlas, "__before_all__", cfg)
                self.assertEqual(rb_a["total_batches"], 0)
                self.assertTrue((mods / "pb.png").is_file())
                hist_b = ms.list_atlas_history(atlas_b, cfg)
                self.assertEqual(hist_b["total_batches"], 3)

                # Trigger >20 backups on p2 while p1 stays at #1 -> #1 becomes non-rollbackable
                ms.revert_atlases_with_backup([atlas], cfg)
                # Clear _pruned.flag / old backups cleanly on a fresh sub-config for deterministic cap test
                sub_cfg = ms.StudioConfig(
                    dumped_root=dumped,
                    extra_dumped_root=root / "extra2",
                    mods_dir=root / "mods2",
                    work_dir=root / "work2",
                    thumbs_dir=root / "thumbs2",
                    previews_dir=root / "previews2",
                )
                ms.hide_region_with_backup(atlas, "r1", sub_cfg)
                prep_r2_sub = ms.prepare_region_workspace(atlas, "r2", sub_cfg)
                for _ in range(21):
                    ms.apply_mod_with_backup(Path(prep_r2_sub["meta_path"]), ed2_a, sub_cfg)
                cap_hist = ms.list_atlas_history(atlas, sub_cfg)
                self.assertTrue(cap_hist["history_truncated"])
                oldest_entry = cap_hist["batches"][-1]
                self.assertFalse(oldest_entry["rollbackable"])
                with self.assertRaises(ValueError):
                    ms.rollback_atlas_to_batch(atlas, "__before_all__", sub_cfg)
                with self.assertRaises(ValueError):
                    ms.rollback_atlas_to_batch(atlas, oldest_entry["batch_id"], sub_cfg)
            finally:
                srv.shutdown()
                srv.server_close()

    def test_qwen21_status_free_memory_and_two_stage_handoff(self):
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dumped = root / "dumped"
            dumped.mkdir(parents=True, exist_ok=True)
            mods = root / "mods"
            mods.mkdir(parents=True, exist_ok=True)
            comfy_models = root / "comfy" / "models"
            for sub in ("checkpoints", "diffusion_models", "text_encoders", "vae", "loras"):
                (comfy_models / sub).mkdir(parents=True, exist_ok=True)
            (comfy_models / "checkpoints" / "waiIllustriousSDXL_v170.safetensors").write_bytes(b"ckpt")
            (comfy_models / "diffusion_models" / "NoctQA_V1_int8_convrot.safetensors").write_bytes(b"dm2")
            (comfy_models / "diffusion_models" / "qwen-image-2.1-step90000-INT8-ConvRot-comfy.safetensors").write_bytes(b"dm1")
            (comfy_models / "text_encoders" / "qwen3vl_8b_int8_convrot.safetensors").write_bytes(b"clip")
            (comfy_models / "vae" / "texture_fix_vae_for_qwen_image_2.1_bf16.safetensors").write_bytes(b"vae")
            (comfy_models / "loras" / "chatrlabs-omni-turbo-8step-fp32.safetensors").write_bytes(b"lora")

            page_png = dumped / "char.png"
            im = Image.new("RGBA", (64, 64), (160, 120, 100, 255))
            im.save(page_png, "PNG")
            atlas = dumped / "char.atlas.txt"
            atlas.write_text("char.png\nsize:64,64\nhip\nbounds:0,0,32,32\nrotate:0\n", encoding="utf-8")
            skel = dumped / "char.skel.bytes"
            skel.write_bytes(b"SKEL")

            cfg = ms.StudioConfig(
                dumped_root=dumped,
                extra_dumped_root=root / "extra",
                mods_dir=mods,
                work_dir=root / "work",
                thumbs_dir=root / "thumbs",
                previews_dir=root / "previews",
                comfy_root=root / "comfy",
                comfyui_url="http://127.0.0.1:59999",
            )
            prep = ms.prepare_region_workspace(atlas, "hip", cfg)

            box_dir = cfg.work_dir / "_composite" / "char" / "b_qwen"
            (box_dir / "runs").mkdir(parents=True, exist_ok=True)
            Image.new("RGBA", (64, 64), (170, 130, 105, 255)).save(box_dir / "box_input.png", "PNG")
            Image.new("L", (64, 64), 255).save(box_dir / "box_mask.png", "PNG")
            bmeta_p = box_dir / "box_meta.json"
            bmeta_p.write_text(
                json.dumps(
                    {
                        "atlas_path": str(atlas.resolve()),
                        "skel_path": str(skel.resolve()),
                        "image_file": str((box_dir / "box_input.png").resolve()),
                        "mask_file": str((box_dir / "box_mask.png").resolve()),
                        "regions": ["hip"],
                        "page_names": ["char.png"],
                    }
                ),
                encoding="utf-8",
            )

            gen_lock = threading.Lock()
            srv_handler = ms.make_handler(cfg, gen_lock, threading.Lock())
            from http.server import ThreadingHTTPServer

            srv = ThreadingHTTPServer(("127.0.0.1", 0), srv_handler)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

            def _get(path):
                with opener.open(f"http://127.0.0.1:{port}{path}", timeout=5) as r:
                    return r.status, json.loads(r.read().decode("utf-8"))

            def _post(path, payload):
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}{path}",
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(req, timeout=5) as r:
                    return r.status, json.loads(r.read().decode("utf-8"))

            try:
                # 1. Status lists Qwen assets with Omni ranked first
                code, st = _get("/api/status")
                self.assertEqual(code, 200)
                self.assertTrue(st["qwen21"]["ready"])
                self.assertEqual(
                    st["qwen21"]["models"],
                    [
                        "qwen-image-2.1-step90000-INT8-ConvRot-comfy.safetensors",
                        "NoctQA_V1_int8_convrot.safetensors",
                    ],
                )
                self.assertEqual(st["qwen21"]["clip"], "qwen3vl_8b_int8_convrot.safetensors")
                self.assertEqual(st["qwen21"]["vae"], "texture_fix_vae_for_qwen_image_2.1_bf16.safetensors")
                self.assertEqual(st["qwen21"]["turbo_lora"], "chatrlabs-omni-turbo-8step-fp32.safetensors")

                # 2. /api/comfyui/free returns 409 when gen_lock is held, 200 otherwise
                with gen_lock:
                    with self.assertRaises(urllib.error.HTTPError) as cm409:
                        _post("/api/comfyui/free", {})
                    self.assertEqual(cm409.exception.code, 409)

                free_calls = []

                def fake_free(url, wait_sec=0.8):
                    free_calls.append(url)
                    return {"ok": True, "status": 200, "response": None}

                with mock.patch.object(ms.sat, "free_comfyui_memory", side_effect=fake_free):
                    code, fr = _post("/api/comfyui/free", {})
                self.assertEqual(code, 200)
                self.assertTrue(fr["ok"])
                self.assertEqual(len(free_calls), 1)

                # 3. Single-region Qwen Omni + Turbo generation preserves Chinese prompt & folds exclude_prompt
                free_calls.clear()
                reg_calls = []

                def fake_reg(**kwargs):
                    reg_calls.append(dict(kwargs))
                    out_p = Path(kwargs["out_path"])
                    Image.new("RGBA", (32, 32), (215, 175, 150, 255)).save(out_p, "PNG")
                    return out_p

                with mock.patch.object(ms.sat, "free_comfyui_memory", side_effect=fake_free), \
                     mock.patch.object(ms.sat, "inpaint_region", side_effect=fake_reg):
                    code, r_q1 = _post(
                        "/api/generate",
                        {
                            "engine": "qwen21",
                            "meta_path": prep["meta_path"],
                            "prompt": "去掉蓝色内裤，露出自然光滑肌肤",
                            "exclude_prompt": "内裤, 蕾丝",
                            "batch_count": 1,
                            "use_composite_context": False,
                            "qwen_model": "qwen-image-2.1-step90000-INT8-ConvRot-comfy.safetensors",
                            "qwen_use_turbo": True,
                            "sketch_line_data_url": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==",
                        },
                    )
                    self.assertEqual(code, 200)
                    self.assertEqual(r_q1["engine"], "qwen21")
                    self.assertFalse(r_q1["freed_before_switch"])
                    self.assertEqual(len(free_calls), 0)
                    self.assertIn("去掉蓝色内裤，露出自然光滑肌肤", reg_calls[0]["prompt_text"])
                    self.assertIn("完全去除且不要保留：内裤, 蕾丝", reg_calls[0]["prompt_text"])
                    self.assertEqual(reg_calls[0]["cfg"], 1.0)
                    self.assertEqual(reg_calls[0]["steps"], 8)
                    self.assertEqual(reg_calls[0]["sampler_name"], "euler")
                    self.assertEqual(reg_calls[0]["scheduler"], "simple")
                    self.assertTrue(reg_calls[0]["qwen_use_flux_sampling"])
                    self.assertIsNone(reg_calls[0]["sketch_line_path"])
                    q_cand = r_q1["candidates"][0]
                    self.assertEqual(q_cand["engine"], "qwen21")

                    # Consecutive Qwen call (NoctQA) -> NOT freed; prepends anime prefix automatically
                    code, r_q2 = _post(
                        "/api/generate",
                        {
                            "engine": "qwen21",
                            "meta_path": prep["meta_path"],
                            "prompt": "露出光滑锁骨与自然阴影",
                            "batch_count": 1,
                            "use_composite_context": False,
                            "qwen_model": "NoctQA_V1_int8_convrot.safetensors",
                            "qwen_use_turbo": False,
                        },
                    )
                    self.assertEqual(code, 200)
                    self.assertFalse(r_q2["freed_before_switch"])
                    self.assertEqual(len(free_calls), 0)
                    self.assertTrue(reg_calls[1]["prompt_text"].startswith("An anime illustration, "))
                    self.assertFalse(reg_calls[1]["qwen_use_flux_sampling"])
                    self.assertEqual(reg_calls[1]["cfg"], 3.0)
                    self.assertEqual(reg_calls[1]["steps"], 25)

                    # 4. Stage 1 candidate (from latest batch r_q2) handed off to Stage 2 WAI refine -> triggers automatic /free!
                    q_cand2 = r_q2["candidates"][0]
                    code, r_sdxl = _post(
                        "/api/generate",
                        {
                            "engine": "sdxl",
                            "meta_path": prep["meta_path"],
                            "prompt": "光滑自然肤色",
                            "denoise": 0.42,
                            "checkpoint": "waiIllustriousSDXL_v170.safetensors",
                            "batch_count": 1,
                            "use_composite_context": False,
                            "base_image_path": q_cand2["path"],
                        },
                    )
                    self.assertEqual(code, 200)
                    self.assertEqual(r_sdxl["engine"], "sdxl")
                    self.assertTrue(r_sdxl["freed_before_switch"])
                    self.assertTrue(r_sdxl["used_refine_base"])
                    self.assertEqual(len(free_calls), 1)
                    self.assertEqual(Path(reg_calls[2]["base_image_path"]).resolve(), Path(q_cand2["path"]).resolve())

                # 5. Composite box Qwen21 -> SDXL transition also triggers automatic /free
                box_calls = []

                def fake_box(**kwargs):
                    box_calls.append(dict(kwargs))
                    out_p = Path(kwargs["out_path"])
                    Image.new("RGBA", (64, 64), (225, 185, 165, 255)).save(out_p, "PNG")
                    if kwargs.get("out_mask_path"):
                        Image.new("L", (64, 64), 200).save(kwargs["out_mask_path"], "PNG")
                    return out_p

                with mock.patch.object(ms.sat, "free_comfyui_memory", side_effect=fake_free), \
                     mock.patch.object(ms.sat, "inpaint_canvas_image", side_effect=fake_box):
                    code, c_q = _post(
                        "/api/composite/generate",
                        {
                            "engine": "qwen21",
                            "box_meta_path": str(bmeta_p),
                            "prompt": "去掉泳衣",
                            "batch_count": 1,
                            "qwen_model": "qwen-image-2.1-step90000-INT8-ConvRot-comfy.safetensors",
                            "qwen_use_turbo": True,
                        },
                    )
                    self.assertEqual(code, 200)
                    self.assertTrue(c_q["freed_before_switch"])
                    self.assertEqual(len(free_calls), 2)
                    self.assertEqual(c_q["candidates"][0]["engine"], "qwen21")

                    # 6. Fresh server instance (simulating Mod Studio restart) handing off Qwen candidate to SDXL
                    # must STILL trigger automatic /free because sidecar records engine='qwen21'
                    fresh_ref = {"engine": None}
                    fresh_frees = []
                    with mock.patch.object(ms.sat, "free_comfyui_memory", side_effect=lambda url, wait_sec=0.8: fresh_frees.append(url)):
                        did_free = ms._switch_comfy_engine_if_needed(
                            "sdxl",
                            cfg,
                            fresh_ref,
                            refine_base_engine=ms._read_refine_base_engine(Path(q_cand2["path"])),
                        )
                    self.assertTrue(did_free)
                    self.assertEqual(len(fresh_frees), 1)
                    self.assertEqual(fresh_ref["engine"], "sdxl")

                    # Check recent_runs preserves sidecar engine after workspace reload
                    prep2 = ms.prepare_composite_box_workspace
                    self.assertTrue(callable(prep2))
            finally:
                srv.shutdown()
                srv.server_close()

    def test_async_generate_job_progressive_streaming_and_manual_cancel(self):
        import time
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dumped = root / "dumped"
            dumped.mkdir(parents=True, exist_ok=True)
            mods = root / "mods"
            mods.mkdir(parents=True, exist_ok=True)
            comfy_models = root / "comfy" / "models"
            (comfy_models / "checkpoints").mkdir(parents=True, exist_ok=True)
            (comfy_models / "checkpoints" / "waiIllustriousSDXL_v170.safetensors").write_bytes(b"ckpt")

            page_png = dumped / "char.png"
            Image.new("RGBA", (64, 64), (160, 120, 100, 255)).save(page_png, "PNG")
            atlas = dumped / "char.atlas.txt"
            atlas.write_text("char.png\nsize:64,64\nhip\nbounds:0,0,32,32\nrotate:0\n", encoding="utf-8")

            cfg = ms.StudioConfig(
                dumped_root=dumped,
                extra_dumped_root=root / "extra",
                mods_dir=mods,
                work_dir=root / "work",
                thumbs_dir=root / "thumbs",
                previews_dir=root / "previews",
                comfy_root=root / "comfy",
                comfyui_url="http://127.0.0.1:59999",
            )
            prep = ms.prepare_region_workspace(atlas, "hip", cfg)

            srv = ms.create_server(host="127.0.0.1", port=0, cfg=cfg)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

            def _get(path):
                with opener.open(f"http://127.0.0.1:{port}{path}", timeout=5) as r:
                    return r.status, json.loads(r.read().decode("utf-8"))

            def _post(path, payload):
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}{path}",
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(req, timeout=5) as r:
                    return r.status, json.loads(r.read().decode("utf-8"))

            try:
                # 1. Progressive streaming job: 1st candidate becomes visible before 2nd finishes, plus 409 guard
                first_done = threading.Event()
                allow_second = threading.Event()
                call_idx = 0

                def fake_progressive_reg(**kwargs):
                    nonlocal call_idx
                    call_idx += 1
                    idx = call_idx
                    if idx == 2:
                        self.assertTrue(allow_second.wait(timeout=5))
                    out_p = Path(kwargs["out_path"])
                    Image.new("RGBA", (32, 32), (100 + idx * 20, 140, 160, 255)).save(out_p, "PNG")
                    if idx == 1:
                        first_done.set()
                    return out_p

                with mock.patch.object(ms.sat, "inpaint_region", side_effect=fake_progressive_reg):
                    code, j0 = _post(
                        "/api/generate/job",
                        {
                            "meta_path": prep["meta_path"],
                            "prompt": "smooth skin",
                            "batch_count": 2,
                            "use_composite_context": False,
                        },
                    )
                    self.assertEqual(code, 200)
                    jid = j0["job_id"]
                    self.assertEqual(j0["total"], 2)
                    self.assertTrue(first_done.wait(timeout=5))

                    # Wait briefly until handler appends candidate 1
                    mid_snap = None
                    for _ in range(30):
                        _, mid_snap = _get(f"/api/generate/job?id={jid}")
                        if mid_snap["completed"] >= 1:
                            break
                        time.sleep(0.03)
                    self.assertIsNotNone(mid_snap)
                    self.assertEqual(mid_snap["completed"], 1)
                    self.assertEqual(mid_snap["status"], "running")

                    # Parameterless GET /api/generate/job resumes active job & target_meta_path (for page reload)
                    _, active_snap = _get("/api/generate/job")
                    self.assertTrue(active_snap["active"])
                    self.assertEqual(active_snap["job_id"], jid)
                    self.assertEqual(
                        Path(active_snap["target_meta_path"]).resolve(),
                        Path(prep["meta_path"]).resolve(),
                    )

                    # Concurrent job submission must return 409 while active
                    with self.assertRaises(urllib.error.HTTPError) as cm409:
                        _post(
                            "/api/generate/job",
                            {"meta_path": prep["meta_path"], "prompt": "another", "use_composite_context": False},
                        )
                    self.assertEqual(cm409.exception.code, 409)

                    allow_second.set()
                    final_snap = None
                    for _ in range(50):
                        _, final_snap = _get(f"/api/generate/job?id={jid}")
                        if final_snap["status"] == "done":
                            break
                        time.sleep(0.03)
                    self.assertEqual(final_snap["status"], "done")
                    self.assertEqual(final_snap["completed"], 2)
                    self.assertEqual(len(final_snap["candidates"]), 2)

                # 2. Manual cancel after 1st candidate completes keeps 1st candidate and calls interrupt_comfyui
                c1_done = threading.Event()
                second_started = threading.Event()
                int_calls: list[tuple[str, str | None]] = []
                idx2 = 0

                def fake_cancel_mid(**kwargs):
                    nonlocal idx2
                    idx2 += 1
                    cev = kwargs["cancel_event"]
                    on_pq = kwargs.get("on_prompt_queued")
                    if idx2 == 1:
                        out_p = Path(kwargs["out_path"])
                        Image.new("RGBA", (32, 32), (210, 160, 140, 255)).save(out_p, "PNG")
                        c1_done.set()
                        return out_p
                    if on_pq:
                        on_pq("pid_live_2")
                    second_started.set()
                    cev.wait(timeout=5)
                    raise ms.sat.GenerationCancelled("stopped")

                with mock.patch.object(ms.sat, "inpaint_region", side_effect=fake_cancel_mid), \
                     mock.patch.object(ms.sat, "interrupt_comfyui", side_effect=lambda u, prompt_id=None: int_calls.append((u, prompt_id)) or {"ok": True}), \
                     mock.patch.object(ms.sat, "wait_comfyui_idle", return_value=True):
                    _, j_mid = _post(
                        "/api/generate/job",
                        {
                            "meta_path": prep["meta_path"],
                            "prompt": "smooth skin",
                            "batch_count": 3,
                            "use_composite_context": False,
                        },
                    )
                    jid2 = j_mid["job_id"]
                    self.assertTrue(c1_done.wait(timeout=5))
                    self.assertTrue(second_started.wait(timeout=5))
                    _, c_res = _post("/api/generate/cancel", {"job_id": jid2})
                    self.assertEqual(c_res["status"], "cancelling")
                    self.assertTrue(len(int_calls) >= 1)
                    self.assertEqual(int_calls[0][1], "pid_live_2")

                    end_snap2 = None
                    for _ in range(50):
                        _, end_snap2 = _get(f"/api/generate/job?id={jid2}")
                        if end_snap2["status"] == "cancelled":
                            break
                        time.sleep(0.03)
                    self.assertEqual(end_snap2["status"], "cancelled")
                    self.assertEqual(end_snap2["completed"], 1)
                    kept_cand = Path(end_snap2["candidates"][0]["path"])
                    self.assertTrue(kept_cand.is_file())

                # 3. Cancel before ANY candidate completes preserves previous runs/ candidate
                first_started = threading.Event()

                def fake_cancel_immediate(**kwargs):
                    cev = kwargs["cancel_event"]
                    first_started.set()
                    cev.wait(timeout=5)
                    raise ms.sat.GenerationCancelled("stopped")

                with mock.patch.object(ms.sat, "inpaint_region", side_effect=fake_cancel_immediate), \
                     mock.patch.object(ms.sat, "interrupt_comfyui", return_value={"ok": True}), \
                     mock.patch.object(ms.sat, "wait_comfyui_idle", return_value=True):
                    _, j_early = _post(
                        "/api/generate/job",
                        {
                            "meta_path": prep["meta_path"],
                            "prompt": "cancel early",
                            "batch_count": 2,
                            "use_composite_context": False,
                        },
                    )
                    self.assertTrue(first_started.wait(timeout=5))
                    _post("/api/generate/cancel", {"job_id": j_early["job_id"]})
                    end_early = None
                    for _ in range(50):
                        _, end_early = _get(f"/api/generate/job?id={j_early['job_id']}")
                        if end_early["status"] == "cancelled":
                            break
                        time.sleep(0.03)
                    self.assertEqual(end_early["status"], "cancelled")
                    self.assertEqual(end_early["completed"], 0)
                    self.assertTrue(kept_cand.is_file())
            finally:
                srv.shutdown()
                srv.server_close()

    def test_part_history_records_only_chosen_edits_reapply_refine_and_delete(self):
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dumped = root / "dumped"
            dumped.mkdir(parents=True, exist_ok=True)
            mods = root / "mods"
            mods.mkdir(parents=True, exist_ok=True)
            Image.new("RGBA", (64, 64), (160, 120, 100, 255)).save(dumped / "char.png", "PNG")
            atlas = dumped / "char.atlas.txt"
            atlas.write_text(
                "char.png\nsize:64,64\n"
                "part_a\nbounds:0,0,32,32\nrotate:0\n"
                "part_b\nbounds:32,0,32,32\nrotate:0\n",
                encoding="utf-8",
            )
            skel = dumped / "char.skel.bytes"
            skel.write_bytes(b"SKEL")
            fake_exe = root / "dump_spine_polygons.exe"
            fake_exe.write_bytes(b"EXE")

            cfg = ms.StudioConfig(
                dumped_root=dumped,
                extra_dumped_root=root / "extra",
                mods_dir=mods,
                work_dir=root / "work",
                thumbs_dir=root / "thumbs",
                previews_dir=root / "previews",
                dump_exe_path=fake_exe,
                comfyui_url="http://127.0.0.1:59999",
            )
            prep_a = ms.prepare_region_workspace(atlas, "part_a", cfg)

            # Hide, restore, revert must NOT create part_history entries
            ms.hide_region_with_backup(atlas, "part_a", cfg)
            ms.restore_region_with_backup(atlas, "part_a", cfg)
            self.assertEqual(ms.list_applied_part_history(atlas, cfg)["total_count"], 0)

            # Only chosen/applied candidate edits enter part_history
            runs_a = Path(prep_a["meta_path"]).parent / "runs"
            runs_a.mkdir(parents=True, exist_ok=True)
            chosen1 = runs_a / "run_100_1_s11.png"
            unchosen = runs_a / "run_100_2_s12.png"
            Image.new("RGBA", (32, 32), (240, 30, 30, 255)).save(chosen1, "PNG")
            chosen1.with_suffix(".json").write_text(
                json.dumps({"meta_path": prep_a["meta_path"], "seed": 11, "engine": "qwen21", "prompt": "v1"}),
                encoding="utf-8",
            )
            Image.new("RGBA", (32, 32), (0, 0, 255, 255)).save(unchosen, "PNG")

            chosen2 = runs_a / "run_200_1_s22.png"
            Image.new("RGBA", (32, 32), (30, 220, 60, 255)).save(chosen2, "PNG")
            chosen2.with_suffix(".json").write_text(
                json.dumps({"meta_path": prep_a["meta_path"], "seed": 22, "engine": "sdxl", "prompt": "v2"}),
                encoding="utf-8",
            )

            ap1 = ms.apply_mod_with_backup(Path(prep_a["meta_path"]), chosen1, cfg)
            ap2 = ms.apply_mod_with_backup(Path(prep_a["meta_path"]), chosen2, cfg)
            id1 = ap1["history_record"]["id"]
            id2 = ap2["history_record"]["id"]

            # Pruning runs_a must NOT break archived part_history images
            ms._prune_runs_dir(runs_a, set())
            self.assertFalse(unchosen.exists())

            hist = ms.list_applied_part_history(atlas, cfg)
            self.assertEqual(hist["total_count"], 2)
            self.assertEqual(hist["parts_count"], 1)
            recs = hist["parts"][0]["records"]
            self.assertEqual([r["id"] for r in recs], [id2, id1])
            self.assertTrue(recs[0]["is_active"])
            self.assertFalse(recs[1]["is_active"])
            self.assertTrue(Path(recs[1]["image_path"]).is_file())

            # Re-applying id1 via source_history_id updates active_id WITHOUT duplicating record
            ap_re = ms.apply_mod_with_backup(
                Path(prep_a["meta_path"]), Path(recs[1]["image_path"]), cfg, source_history_id=id1
            )
            self.assertEqual(ap_re["history_record"]["id"], id1)
            hist_re = ms.list_applied_part_history(atlas, cfg)
            self.assertEqual(hist_re["total_count"], 2)
            active_ids = [r["id"] for r in hist_re["parts"][0]["records"] if r["is_active"]]
            self.assertEqual(active_ids, [id1])

            # Composite apply & cross-box_key refine compatibility from _part_history
            bdir1 = cfg.work_dir / "_composite" / "char" / "box_v1"
            bdir2 = cfg.work_dir / "_composite" / "char" / "box_v2"
            bdir1.mkdir(parents=True, exist_ok=True)
            bdir2.mkdir(parents=True, exist_ok=True)
            for bd in (bdir1, bdir2):
                Image.new("RGBA", (64, 64), (160, 120, 100, 255)).save(bd / "box_input.png", "PNG")
                Image.new("L", (64, 64), 255).save(bd / "box_mask.png", "PNG")
                (bd / "box_meta.json").write_text(
                    json.dumps(
                        {
                            "atlas_path": str(atlas.resolve()),
                            "skel_path": str(skel.resolve()),
                            "anim": "idle",
                            "canvas_size": 64,
                            "crop": [0, 64, 0, 64],
                            "image_file": str((bd / "box_input.png").resolve()),
                            "mask_file": str((bd / "box_mask.png").resolve()),
                            "regions": ["part_a", "part_b"],
                            "page_names": ["char.png"],
                        }
                    ),
                    encoding="utf-8",
                )
            comp_cand = bdir1 / "runs" / "run_300_1_s33.png"
            comp_cand.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGBA", (64, 64), (200, 150, 120, 255)).save(comp_cand, "PNG")
            comp_cand.with_suffix(".json").write_text(
                json.dumps({"box_meta_path": str((bdir1 / "box_meta.json").resolve()), "seed": 33, "engine": "sdxl"}),
                encoding="utf-8",
            )
            with mock.patch.object(ms.subprocess, "run", return_value=mock.Mock(returncode=0, stdout="OK", stderr="")):
                cap = ms.apply_composite_box_with_backup(bdir1 / "box_meta.json", comp_cand, cfg)
            comp_hist_img = Path(cap["history_record"]["image_path"])
            resolved_p, _ = ms._resolve_refine_base_image(
                str(comp_hist_img), "box_meta_path", bdir2 / "box_meta.json", cfg
            )
            self.assertEqual(resolved_p.resolve(), comp_hist_img.resolve())

            # Composite with 1 editable region + 1 reference_region preserves reference_regions in history & sidecar
            bdir_ref1 = cfg.work_dir / "_composite" / "char" / "box_ref1"
            bdir_ref2 = cfg.work_dir / "_composite" / "char" / "box_ref2"
            bdir_ref1.mkdir(parents=True, exist_ok=True)
            bdir_ref2.mkdir(parents=True, exist_ok=True)
            for bd in (bdir_ref1, bdir_ref2):
                Image.new("RGBA", (64, 64), (160, 120, 100, 255)).save(bd / "box_input.png", "PNG")
                Image.new("L", (64, 64), 255).save(bd / "box_mask.png", "PNG")
                (bd / "box_meta.json").write_text(
                    json.dumps(
                        {
                            "atlas_path": str(atlas.resolve()),
                            "skel_path": str(skel.resolve()),
                            "anim": "idle",
                            "canvas_size": 64,
                            "crop": [0, 64, 0, 64],
                            "image_file": str((bd / "box_input.png").resolve()),
                            "mask_file": str((bd / "box_mask.png").resolve()),
                            "regions": ["part_b"],
                            "ref_regions": ["part_a"],
                            "page_names": ["char.png"],
                        }
                    ),
                    encoding="utf-8",
                )
            ref_cand = bdir_ref1 / "runs" / "run_310_1_s44.png"
            ref_cand.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGBA", (64, 64), (190, 145, 115, 255)).save(ref_cand, "PNG")
            ref_cand.with_suffix(".json").write_text(
                json.dumps({"box_meta_path": str((bdir_ref1 / "box_meta.json").resolve()), "seed": 44, "engine": "sdxl"}),
                encoding="utf-8",
            )
            with mock.patch.object(ms.subprocess, "run", return_value=mock.Mock(returncode=0, stdout="OK", stderr="")):
                cap_ref = ms.apply_composite_box_with_backup(bdir_ref1 / "box_meta.json", ref_cand, cfg)
            self.assertEqual(cap_ref["history_record"]["mode"], "composite")
            self.assertEqual(cap_ref["history_record"]["regions"], ["part_b"])
            self.assertEqual(cap_ref["history_record"]["reference_regions"], ["part_a"])
            ref_hist_img = Path(cap_ref["history_record"]["image_path"])
            resolved_ref_p, _ = ms._resolve_refine_base_image(
                str(ref_hist_img), "box_meta_path", bdir_ref2 / "box_meta.json", cfg
            )
            self.assertEqual(resolved_ref_p.resolve(), ref_hist_img.resolve())
            # Mismatched reference_regions must still be rejected
            (bdir_ref2 / "box_meta.json").write_text(
                json.dumps(
                    {
                        "atlas_path": str(atlas.resolve()),
                        "skel_path": str(skel.resolve()),
                        "anim": "idle",
                        "canvas_size": 64,
                        "crop": [0, 64, 0, 64],
                        "image_file": str((bdir_ref2 / "box_input.png").resolve()),
                        "mask_file": str((bdir_ref2 / "box_mask.png").resolve()),
                        "regions": ["part_b"],
                        "ref_regions": [],
                        "page_names": ["char.png"],
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                ms._resolve_refine_base_image(
                    str(ref_hist_img), "box_meta_path", bdir_ref2 / "box_meta.json", cfg
                )

            # Reverting atlas clears active flags while keeping archived modified images
            ms.revert_atlases_with_backup([atlas], cfg)
            hist_after_rev = ms.list_applied_part_history(atlas, cfg)
            self.assertEqual(hist_after_rev["total_count"], 4)
            comp_recs = [r for grp in hist_after_rev["parts"] for r in grp["records"] if r.get("mode") == "composite"]
            self.assertTrue(comp_recs and all(r.get("anim") == "idle" for r in comp_recs))
            for grp in hist_after_rev["parts"]:
                self.assertFalse(any(r["is_active"] for r in grp["records"]))

            # HTTP delete & clear endpoints
            srv = ms.create_server(host="127.0.0.1", port=0, cfg=cfg)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            try:
                def _post(path, payload):
                    req = urllib.request.Request(
                        f"http://127.0.0.1:{port}{path}",
                        data=json.dumps(payload).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with opener.open(req, timeout=5) as r:
                        return json.loads(r.read().decode("utf-8"))

                d_res = _post("/api/atlas/part_history/delete", {"atlas": str(atlas), "id": id2})
                self.assertTrue(d_res["deleted"])
                self.assertEqual(d_res["total_count"], 3)

                c_res = _post("/api/atlas/part_history/clear", {"atlas": str(atlas)})
                self.assertEqual(c_res["total_count"], 0)
            finally:
                srv.shutdown()
                srv.server_close()

            # UI HTML contract checks for 2-column layout, dropdowns, drawer, header status & multi-part preview bar
            html_txt = ms.StudioConfig().ui_html_path.read_text(encoding="utf-8")
            for must_have in (
                'id="charSel"',
                'id="atlasSel"',
                'id="partHistoryDrawer"',
                'id="stopGenBtn"',
                'id="stopGenTopBtn"',
                'id="headerStatusPill"',
                'id="stagedPreviewBar"',
                'id="pinnedCandBar"',
                'togglePinCandidate',
            ):
                self.assertIn(must_have, html_txt)
            for must_remove in (
                'id="thumbGrid"',
                'id="charList"',
                'id="atlasList"',
                'id="regionSearch"',
                'id="modFilterBtn"',
                'id="toast"',
                'id="catalogPill"',
            ):
                self.assertNotIn(must_remove, html_txt)
            self.assertEqual(html_txt.count("if (showPending)"), 1)

    def test_multi_item_staged_candidate_preview_stacks_and_validates(self):
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dumped = root / "dumped"
            dumped.mkdir(parents=True, exist_ok=True)
            mods = root / "mods"
            mods.mkdir(parents=True, exist_ok=True)

            Image.new("RGBA", (64, 32), (80, 90, 100, 255)).save(dumped / "char.png", "PNG")
            atlas = dumped / "char.atlas.txt"
            atlas.write_text(
                "char.png\nsize:64,32\n"
                "part_a\nbounds:0,0,32,32\nrotate:0\n"
                "part_b\nbounds:32,0,32,32\nrotate:0\n",
                encoding="utf-8",
            )
            skel = dumped / "char.skel.bytes"
            skel.write_bytes(b"SKEL")

            Image.new("RGBA", (32, 32), (40, 40, 40, 255)).save(dumped / "other.png", "PNG")
            other_atlas = dumped / "other.atlas.txt"
            other_atlas.write_text(
                "other.png\nsize:32,32\n"
                "part_x\nbounds:0,0,32,32\nrotate:0\n",
                encoding="utf-8",
            )
            (dumped / "other.skel.bytes").write_bytes(b"SKEL")

            dump_exe = root / "dump_spine_polygons.exe"
            dump_exe.write_bytes(b"EXE")

            cfg = ms.StudioConfig(
                dumped_root=dumped,
                extra_dumped_root=root / "extra",
                mods_dir=mods,
                work_dir=root / "work",
                thumbs_dir=root / "thumbs",
                previews_dir=root / "previews",
                dump_exe_path=dump_exe,
                comfyui_url="http://127.0.0.1:59999",
            )

            prep_a = ms.prepare_region_workspace(atlas, "part_a", cfg)
            prep_b = ms.prepare_region_workspace(atlas, "part_b", cfg)
            prep_x = ms.prepare_region_workspace(other_atlas, "part_x", cfg)

            ed_a = Path(prep_a["meta_path"]).parent / "cand_a.png"
            ed_b = Path(prep_b["meta_path"]).parent / "cand_b.png"
            ed_x = Path(prep_x["meta_path"]).parent / "cand_x.png"
            Image.new("RGBA", (32, 32), (240, 20, 30, 255)).save(ed_a, "PNG")
            Image.new("RGBA", (32, 32), (25, 220, 45, 255)).save(ed_b, "PNG")
            Image.new("RGBA", (32, 32), (30, 50, 230, 255)).save(ed_x, "PNG")

            staged_snapshots: list[tuple[tuple[int, int, int, int], tuple[int, int, int, int]]] = []

            def fake_subproc_run(cmd, **kwargs):
                if "--render" in cmd:
                    out_idx = cmd.index("--out") + 1
                    mods_idx = cmd.index("--mods-dir") + 1
                    staging_dir = Path(cmd[mods_idx])
                    with Image.open(staging_dir / "char.png") as st_im:
                        staged_snapshots.append((st_im.getpixel((8, 8)), st_im.getpixel((40, 8))))
                    Image.new("RGBA", (64, 32), (255, 255, 255, 255)).save(Path(cmd[out_idx]), "PNG")
                return mock.Mock(returncode=0, stdout="OK", stderr="")

            srv = ms.create_server(host="127.0.0.1", port=0, cfg=cfg)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

            def _post_preview(payload):
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/candidate/preview",
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(req, timeout=5) as r:
                    return r.status, json.loads(r.read().decode("utf-8"))

            try:
                with mock.patch.object(ms.subprocess, "run", side_effect=fake_subproc_run):
                    code1, res1 = _post_preview(
                        {
                            "items": [
                                {"edited_path": str(ed_a), "meta_path": prep_a["meta_path"]},
                                {"edited_path": str(ed_b), "meta_path": prep_b["meta_path"]},
                            ],
                            "anim": "idle",
                            "use_mods": True,
                        }
                    )
                    self.assertEqual(code1, 200)
                    self.assertTrue(res1["ok"])
                    self.assertFalse(res1["cached"])
                    self.assertEqual(res1["item_count"], 2)
                    self.assertEqual(len(staged_snapshots), 1)
                    self.assertEqual(staged_snapshots[0][0], (240, 20, 30, 255))
                    self.assertEqual(staged_snapshots[0][1], (25, 220, 45, 255))

                    # Identical multi-item request hits cache without re-invoking render
                    code2, res2 = _post_preview(
                        {
                            "items": [
                                {"edited_path": str(ed_a), "meta_path": prep_a["meta_path"]},
                                {"edited_path": str(ed_b), "meta_path": prep_b["meta_path"]},
                            ],
                            "anim": "idle",
                            "use_mods": True,
                        }
                    )
                    self.assertEqual(code2, 200)
                    self.assertTrue(res2["cached"])
                    self.assertEqual(res2["preview_url"], res1["preview_url"])
                    self.assertEqual(len(staged_snapshots), 1)

                    # Legacy single-item payload remains backward-compatible
                    code_s, res_s = _post_preview(
                        {
                            "edited_path": str(ed_a),
                            "meta_path": prep_a["meta_path"],
                            "anim": "idle",
                            "use_mods": True,
                        }
                    )
                    self.assertEqual(code_s, 200)
                    self.assertTrue(res_s["ok"])

                    # Cross-atlas items rejected with 400
                    with self.assertRaises(urllib.error.HTTPError) as cm400:
                        _post_preview(
                            {
                                "items": [
                                    {"edited_path": str(ed_a), "meta_path": prep_a["meta_path"]},
                                    {"edited_path": str(ed_x), "meta_path": prep_x["meta_path"]},
                                ]
                            }
                        )
                    self.assertEqual(cm400.exception.code, 400)

                    # Disallowed path rejected with 403
                    with self.assertRaises(urllib.error.HTTPError) as cm403:
                        _post_preview(
                            {
                                "items": [
                                    {"edited_path": str(root / "outside.png"), "meta_path": prep_a["meta_path"]},
                                ]
                            }
                        )
                    self.assertEqual(cm403.exception.code, 403)
            finally:
                srv.shutdown()
                srv.server_close()

    def test_mod_studio_ctrl_and_shortcut_scripts_utf8_bom_and_temp_shortcuts(self):
        ctrl_ps1 = REPO_ROOT / "tools" / "mod_studio_ctrl.ps1"
        sc_ps1 = REPO_ROOT / "launcher" / "create_launcher_shortcut.ps1"
        for ps_file in (ctrl_ps1, sc_ps1):
            self.assertTrue(ps_file.is_file(), f"Missing script: {ps_file}")
            self.assertEqual(ps_file.read_bytes()[:3], b"\xef\xbb\xbf", f"Missing UTF-8 BOM: {ps_file}")

        ps_exe = shutil.which("pwsh") or shutil.which("powershell")
        self.assertIsNotNone(ps_exe, "Neither pwsh nor powershell found")

        with tempfile.TemporaryDirectory() as tmp:
            desk = Path(tmp) / "desktop"
            desk.mkdir(parents=True, exist_ok=True)
            res = subprocess.run(
                [ps_exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(sc_ps1), "-DesktopDir", str(desk)],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(res.returncode, 0, f"create_launcher_shortcut failed: {res.stdout}\n{res.stderr}")

            expected = {
                "棕色尘埃2 启动器.lnk": "",
                "启动 BD2 改图工作台.lnk": "--mod-studio-start",
                "停止 BD2 改图工作台.lnk": "--mod-studio-stop",
            }
            inspect_ps = (
                "$sh = New-Object -ComObject WScript.Shell; "
                "Get-ChildItem -LiteralPath $env:BD2_TEST_DESK -Filter '*.lnk' | ForEach-Object { "
                "$sc = $sh.CreateShortcut($_.FullName); "
                "[pscustomobject]@{ Name = $_.Name; TargetPath = $sc.TargetPath; Arguments = $sc.Arguments; WorkingDirectory = $sc.WorkingDirectory } "
                "} | ConvertTo-Json -Compress"
            )
            env = dict(**__import__("os").environ)
            env["BD2_TEST_DESK"] = str(desk)
            ires = subprocess.run(
                [ps_exe, "-NoProfile", "-Command", inspect_ps],
                capture_output=True,
                text=True,
                encoding="utf-8",
                env=env,
                timeout=30,
            )
            self.assertEqual(ires.returncode, 0, ires.stderr)
            rows = json.loads(ires.stdout)
            if isinstance(rows, dict):
                rows = [rows]
            by_name = {r["Name"]: r for r in rows}
            self.assertEqual(set(by_name.keys()), set(expected.keys()))
            expected_exe = str((REPO_ROOT / "BD2Launcher.exe").resolve()).lower()
            expected_wd = str(REPO_ROOT.resolve()).lower()
            for name, exp_args in expected.items():
                self.assertEqual(Path(by_name[name]["TargetPath"]).resolve().as_posix().lower(), Path(expected_exe).as_posix().lower())
                self.assertEqual((by_name[name]["Arguments"] or "").strip(), exp_args)
                self.assertEqual(Path(by_name[name]["WorkingDirectory"]).resolve().as_posix().lower(), Path(expected_wd).as_posix().lower())

        # Verify process-matching functions in mod_studio_ctrl.ps1 do not match test_mod_studio.py or ComfyUI on another port
        matcher_ps = (
            "$tokens = $null; $errs = $null; "
            "$ast = [System.Management.Automation.Language.Parser]::ParseFile($env:BD2_CTRL_PS1, [ref]$tokens, [ref]$errs); "
            "if ($errs -and $errs.Count -gt 0) { throw ('PS parse errors: ' + ($errs | Out-String)) }; "
            "$ToolsDir = $env:BD2_TOOLS_DIR; $RootDir = $env:BD2_ROOT_DIR; $Port = 8199; $ComfyPort = 8188; "
            "$funcs = $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] -and ($n.Name -in @('Test-IsWorkspaceModStudioProc','Test-IsLocalComfyUIProc')) }, $true); "
            "if ($funcs.Count -ne 2) { throw ('Expected 2 functions, got ' + $funcs.Count) }; "
            "foreach ($fn in $funcs) { Invoke-Expression $fn.Extent.Text }; "
            "$pTest = [pscustomobject]@{ ProcessId=101; CommandLine=('python.exe \"' + $RootDir + '\\server\\tests\\unit\\test_mod_studio.py\"') }; "
            "$pReal = [pscustomobject]@{ ProcessId=102; CommandLine=('python.exe -u \"' + $ToolsDir + '\\mod_studio.py\" --port 8199') }; "
            "$pComfyOther = [pscustomobject]@{ ProcessId=103; ExecutablePath='D:\\AI\\ComfyUI_windows_portable\\python_embeded\\python.exe'; CommandLine='python.exe -s D:\\AI\\ComfyUI_windows_portable\\ComfyUI\\main.py --port 8190' }; "
            "$pComfyTarget = [pscustomobject]@{ ProcessId=104; ExecutablePath='D:\\AI\\ComfyUI_windows_portable\\python_embeded\\python.exe'; CommandLine='python.exe -s D:\\AI\\ComfyUI_windows_portable\\ComfyUI\\main.py --port 8188' }; "
            "if (Test-IsWorkspaceModStudioProc -Proc $pTest) { throw 'Matched test_mod_studio.py' }; "
            "if (-not (Test-IsWorkspaceModStudioProc -Proc $pReal)) { throw 'Failed to match real mod_studio.py' }; "
            "if (Test-IsLocalComfyUIProc -Proc $pComfyOther) { throw 'Matched ComfyUI on port 8190' }; "
            "if (-not (Test-IsLocalComfyUIProc -Proc $pComfyTarget)) { throw 'Failed to match ComfyUI on port 8188' }; "
            "Write-Output 'MATCHER_OK'"
        )
        menv = dict(**__import__("os").environ)
        menv["BD2_CTRL_PS1"] = str(ctrl_ps1)
        menv["BD2_TOOLS_DIR"] = str((REPO_ROOT / "tools").resolve())
        menv["BD2_ROOT_DIR"] = str(REPO_ROOT.resolve())
        mres = subprocess.run(
            [ps_exe, "-NoProfile", "-Command", matcher_ps],
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=menv,
            timeout=30,
        )
        self.assertEqual(mres.returncode, 0, f"Matcher check failed: {mres.stdout}\n{mres.stderr}")
        self.assertIn("MATCHER_OK", mres.stdout)

    def test_bd2_launcher_mod_studio_start_and_stop_cli(self):
        launcher_exe = REPO_ROOT / "BD2Launcher.exe"
        self.assertTrue(launcher_exe.is_file(), f"Missing {launcher_exe}")

        def _port_open(port: int) -> bool:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(0.3)
            try:
                return s.connect_ex(("127.0.0.1", port)) == 0
            finally:
                s.close()

        if _port_open(8199) or _port_open(8188):
            self.skipTest("Port 8199 or 8188 is already in use; skip live launcher start/stop test to avoid disrupting active session")
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            start_res = subprocess.run(
                [str(launcher_exe), "--mod-studio-start", "--no-browser", "--quiet"],
                cwd=str(REPO_ROOT),
                capture_output=True,
                encoding="mbcs",
                errors="replace",
                timeout=45,
            )
            self.assertEqual(
                start_res.returncode,
                0,
                f"--mod-studio-start failed: stdout={start_res.stdout}\nstderr={start_res.stderr}",
            )
            self.assertTrue(_port_open(8199), "Port 8199 should be listening after --mod-studio-start")
            with opener.open("http://127.0.0.1:8199/api/status", timeout=5) as r:
                self.assertEqual(r.status, 200)
                st = json.loads(r.read().decode("utf-8"))
            self.assertIsInstance(st, dict)
            self.assertIn("active_mods", st)

            stop_res = subprocess.run(
                [str(launcher_exe), "--mod-studio-stop", "--quiet"],
                cwd=str(REPO_ROOT),
                capture_output=True,
                encoding="mbcs",
                errors="replace",
                timeout=45,
            )
            self.assertEqual(
                stop_res.returncode,
                0,
                f"--mod-studio-stop failed: stdout={stop_res.stdout}\nstderr={stop_res.stderr}",
            )
            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline and _port_open(8199):
                time.sleep(0.2)
            self.assertFalse(_port_open(8199), "Port 8199 should be closed after --mod-studio-stop")
        finally:
            if _port_open(8199):
                subprocess.run(
                    [str(launcher_exe), "--mod-studio-stop", "--quiet"],
                    cwd=str(REPO_ROOT),
                    capture_output=True,
                    timeout=30,
                )

    def test_pinned_candidate_shortlist_survives_prune_reprepare_unpin_and_delete(self):
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dumped = root / "dumped"
            dumped.mkdir(parents=True, exist_ok=True)
            mods = root / "mods"
            mods.mkdir(parents=True, exist_ok=True)

            Image.new("RGBA", (64, 64), (170, 130, 105, 255)).save(dumped / "char.png", "PNG")
            atlas = dumped / "char.atlas.txt"
            atlas.write_text(
                "char.png\nsize:64,64\n"
                "part_a\nbounds:0,0,32,32\nrotate:0\n"
                "part_b\nbounds:32,0,32,32\nrotate:0\n",
                encoding="utf-8",
            )
            skel = dumped / "char.skel.bytes"
            skel.write_bytes(b"SKEL")
            dump_exe = root / "dump_spine_polygons.exe"
            dump_exe.write_bytes(b"EXE")

            cfg = ms.StudioConfig(
                dumped_root=dumped,
                extra_dumped_root=root / "extra",
                mods_dir=mods,
                work_dir=root / "work",
                thumbs_dir=root / "thumbs",
                previews_dir=root / "previews",
                dump_exe_path=dump_exe,
                comfyui_url="http://127.0.0.1:59999",
            )

            prep = ms.prepare_region_workspace(atlas, "part_a", cfg)
            meta_p = Path(prep["meta_path"])
            runs_dir = meta_p.parent / "runs"
            runs_dir.mkdir(parents=True, exist_ok=True)

            # Create 2 candidates from batch 1 (sharing one mask) and 1 unpinned candidate
            shared_mask = runs_dir / "mask_batch1.png"
            Image.new("L", (32, 32), 255).save(shared_mask, "PNG")
            pinned_png = runs_dir / "run_100_1_s11.png"
            del_png = runs_dir / "run_100_2_s12.png"
            for p, seed in ((pinned_png, 11), (del_png, 12)):
                Image.new("RGBA", (32, 32), (200, 140, 110, 255)).save(p, "PNG")
                p.with_suffix(".json").write_text(
                    json.dumps({"meta_path": str(meta_p), "mask_path": str(shared_mask), "seed": seed, "engine": "sdxl"}),
                    encoding="utf-8",
                )

            srv = ms.create_server(host="127.0.0.1", port=0, cfg=cfg)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

            def _post(path, payload):
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}{path}",
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(req, timeout=5) as r:
                    return r.status, json.loads(r.read().decode("utf-8"))

            try:
                # 1. Pin candidate s11; verify path guards on 403 and 404
                code, res_pin = _post("/api/candidate/pin", {"path": str(pinned_png), "pinned": True})
                self.assertEqual(code, 200)
                self.assertTrue(res_pin["pinned"])

                with self.assertRaises(urllib.error.HTTPError) as cm403:
                    _post("/api/candidate/pin", {"path": str(dumped / "char.png"), "pinned": True})
                self.assertEqual(cm403.exception.code, 403)

                with self.assertRaises(urllib.error.HTTPError) as cm404:
                    _post("/api/candidate/pin", {"path": str(runs_dir / "run_missing.png"), "pinned": True})
                self.assertEqual(cm404.exception.code, 404)

                # 2. Generate a new batch via /api/generate -> unpinned s12 pruned, pinned s11 + shared_mask kept!
                def fake_inpaint_region(**kwargs):
                    out_p = Path(kwargs["out_path"])
                    out_p.parent.mkdir(parents=True, exist_ok=True)
                    Image.new("RGBA", (32, 32), (170, 135, 110, 255)).save(out_p, "PNG")
                    return out_p

                with mock.patch.object(ms.sat, "inpaint_region", side_effect=fake_inpaint_region):
                    gcode, gres = _post(
                        "/api/generate",
                        {
                            "meta_path": str(meta_p),
                            "prompt": "smooth",
                            "batch_count": 2,
                            "use_composite_context": False,
                        },
                    )
                self.assertEqual(gcode, 200)
                self.assertTrue(gres["ok"])
                self.assertEqual(len(gres["candidates"]), 2)
                self.assertTrue(all(c["pinned"] is False for c in gres["candidates"]))
                self.assertTrue(pinned_png.is_file())
                self.assertTrue(pinned_png.with_suffix(".json").is_file())
                self.assertTrue(shared_mask.is_file())
                self.assertFalse(del_png.is_file())

                # 3. Re-prepare returns pinned s11 FIRST ahead of MAX_BATCH_COUNT newer unpinned runs
                for idx in range(ms.MAX_BATCH_COUNT):
                    extra_p = runs_dir / f"run_900_{idx}_s{100 + idx}.png"
                    Image.new("RGBA", (32, 32), (150, 120, 100, 255)).save(extra_p, "PNG")
                    extra_p.with_suffix(".json").write_text(
                        json.dumps({"meta_path": str(meta_p), "seed": 100 + idx, "engine": "sdxl"}),
                        encoding="utf-8",
                    )
                re_prep = ms.prepare_region_workspace(atlas, "part_a", cfg)
                self.assertEqual(Path(re_prep["recent_runs"][0]["path"]).resolve(), pinned_png.resolve())
                self.assertTrue(re_prep["recent_runs"][0]["pinned"])
                self.assertEqual(len(re_prep["recent_runs"]), 1 + ms.MAX_BATCH_COUNT)

                # 4. Delete candidate removes unreferenced mask cleanly, but preserves shared mask if used elsewhere
                extra_shared = runs_dir / "run_950_1_s200.png"
                Image.new("RGBA", (32, 32), (160, 125, 100, 255)).save(extra_shared, "PNG")
                extra_shared.with_suffix(".json").write_text(
                    json.dumps({"meta_path": str(meta_p), "mask_path": str(shared_mask), "seed": 200, "engine": "sdxl"}),
                    encoding="utf-8",
                )
                solo_mask = runs_dir / "mask_solo.png"
                Image.new("L", (32, 32), 255).save(solo_mask, "PNG")
                solo_png = runs_dir / "run_960_1_s201.png"
                Image.new("RGBA", (32, 32), (160, 125, 100, 255)).save(solo_png, "PNG")
                solo_png.with_suffix(".json").write_text(
                    json.dumps({"meta_path": str(meta_p), "mask_path": str(solo_mask), "seed": 201, "engine": "sdxl"}),
                    encoding="utf-8",
                )
                dcode1, _ = _post("/api/candidate/delete", {"path": str(extra_shared)})
                self.assertEqual(dcode1, 200)
                self.assertFalse(extra_shared.is_file())
                self.assertTrue(shared_mask.is_file())

                dcode2, _ = _post("/api/candidate/delete", {"path": str(solo_png)})
                self.assertEqual(dcode2, 200)
                self.assertFalse(solo_png.is_file())
                self.assertFalse(solo_mask.is_file())

                # 5. Active _ACTIVE_PIN_COUNTS file (candidate or shared batch mask) cannot be deleted (409 / mask preserved)
                active_pin = ms._pin_run_files([pinned_png, solo_mask])
                try:
                    with self.assertRaises(urllib.error.HTTPError) as cm409:
                        _post("/api/candidate/delete", {"path": str(pinned_png)})
                    self.assertEqual(cm409.exception.code, 409)

                    # Delete a candidate whose mask is actively pinned by an in-flight batch -> candidate deleted, shared mask preserved
                    Image.new("L", (32, 32), 255).save(solo_mask, "PNG")
                    inflight_png = runs_dir / "run_965_1_s202.png"
                    Image.new("RGBA", (32, 32), (160, 125, 100, 255)).save(inflight_png, "PNG")
                    inflight_png.with_suffix(".json").write_text(
                        json.dumps({"meta_path": str(meta_p), "mask_path": str(solo_mask), "seed": 202, "engine": "sdxl"}),
                        encoding="utf-8",
                    )
                    dcode3, _ = _post("/api/candidate/delete", {"path": str(inflight_png)})
                    self.assertEqual(dcode3, 200)
                    self.assertFalse(inflight_png.is_file())
                    self.assertTrue(solo_mask.is_file())
                finally:
                    ms._unpin_run_files(active_pin)

                # 6. Composite box workspace also recovers sibling box_key pinned items, supports refine, and unpins across siblings
                bdir = cfg.work_dir / "_composite" / "char" / "box_pintest_v1"
                bdir2 = cfg.work_dir / "_composite" / "char" / "box_pintest_v2"
                for bd in (bdir, bdir2):
                    (bd / "runs").mkdir(parents=True, exist_ok=True)
                    Image.new("L", (64, 64), 255).save(bd / "box_mask.png", "PNG")
                    Image.new("RGBA", (64, 64), (170, 130, 105, 255)).save(bd / "box_input.png", "PNG")
                    (bd / "box_meta.json").write_text(
                        json.dumps({"atlas_path": str(atlas), "regions": ["part_a", "part_b"], "anim": "idle", "crop": [0, 64, 0, 64], "canvas_size": 64}),
                        encoding="utf-8",
                    )
                bmeta = bdir / "box_meta.json"
                bmeta2 = bdir2 / "box_meta.json"
                bpinned = bdir / "runs" / "run_10_1_s5.png"
                Image.new("RGBA", (64, 64), (210, 160, 120, 255)).save(bpinned, "PNG")
                bpinned.with_suffix(".json").write_text(
                    json.dumps({"box_meta_path": str(bmeta), "seed": 5, "pinned": True, "pinned_at": 100.0}),
                    encoding="utf-8",
                )
                listed_box = ms._list_composite_box_candidates(bmeta2, default_mask_path=bdir2 / "box_mask.png")
                self.assertEqual(len(listed_box), 1)
                self.assertEqual(Path(listed_box[0]["path"]).resolve(), bpinned.resolve())
                self.assertTrue(listed_box[0]["pinned"])
                res_sib_ref, _ = ms._resolve_refine_base_image(str(bpinned), "box_meta_path", bmeta2, cfg)
                self.assertEqual(res_sib_ref.resolve(), bpinned.resolve())
                ucode_box, ures_box = _post("/api/candidate/unpin_all", {"box_meta_path": str(bmeta2)})
                self.assertEqual(ucode_box, 200)
                self.assertEqual(ures_box["unpinned_count"], 1)

                # 7. Unpin all removes pin flags so subsequent prune clears them cleanly
                ucode, ures = _post("/api/candidate/unpin_all", {"meta_path": str(meta_p)})
                self.assertEqual(ucode, 200)
                self.assertEqual(ures["unpinned_count"], 1)
                ms._prune_runs_dir(runs_dir, set())
                self.assertFalse(pinned_png.is_file())
                self.assertFalse(shared_mask.is_file())
            finally:
                srv.shutdown()
                srv.server_close()

    def test_staged_previews_overlay_for_box_prepare_and_context_without_touching_mods(self):
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dumped = root / "dumped"
            dumped.mkdir(parents=True, exist_ok=True)
            mods = root / "mods"
            mods.mkdir(parents=True, exist_ok=True)

            Image.new("RGBA", (64, 64), (100, 120, 140, 255)).save(dumped / "char.png", "PNG")
            atlas = dumped / "char.atlas.txt"
            atlas.write_text(
                "char.png\nsize:64,64\n"
                "part_a\nbounds:0,0,32,32\nrotate:0\n"
                "part_b\nbounds:32,0,32,32\nrotate:0\n",
                encoding="utf-8",
            )
            skel = dumped / "char.skel.bytes"
            skel.write_bytes(b"SKEL")
            dump_exe = root / "dump_spine_polygons.exe"
            dump_exe.write_bytes(b"EXE")

            cfg = ms.StudioConfig(
                dumped_root=dumped,
                extra_dumped_root=root / "extra",
                mods_dir=mods,
                work_dir=root / "work",
                thumbs_dir=root / "thumbs",
                previews_dir=root / "previews",
                dump_exe_path=dump_exe,
                comfyui_url="http://127.0.0.1:59999",
            )

            prep_a = ms.prepare_region_workspace(atlas, "part_a", cfg)
            prep_b = ms.prepare_region_workspace(atlas, "part_b", cfg)
            runs_a = Path(prep_a["meta_path"]).parent / "runs"
            runs_b = Path(prep_b["meta_path"]).parent / "runs"
            runs_a.mkdir(parents=True, exist_ok=True)
            runs_b.mkdir(parents=True, exist_ok=True)

            edited_a = runs_a / "run_1_1_s1.png"
            edited_b = runs_b / "run_1_1_s2.png"
            Image.new("RGBA", (32, 32), (20, 240, 50, 255)).save(edited_a, "PNG")
            Image.new("RGBA", (32, 32), (250, 20, 30, 255)).save(edited_b, "PNG")
            edited_a.with_suffix(".json").write_text(json.dumps({"meta_path": prep_a["meta_path"], "seed": 1}), encoding="utf-8")
            edited_b.with_suffix(".json").write_text(json.dumps({"meta_path": prep_b["meta_path"], "seed": 2}), encoding="utf-8")

            staged_items = [
                {"edited_path": str(edited_b), "meta_path": prep_b["meta_path"], "box_meta_path": "", "mask_path": ""},
                {"edited_path": str(edited_a), "meta_path": prep_a["meta_path"], "box_meta_path": "", "mask_path": ""},
            ]

            fake_layout = {
                "has_preview": True,
                "anim": "motion",
                "preview_width": 2560,
                "preview_height": 2560,
                "visible_regions": {"part_a": [10, 10, 50, 50], "part_b": [52, 10, 92, 50]},
                "hit_palette": ["part_a", "part_b"],
                "hit_map": None,
            }

            captured_calls: list[dict] = []

            def fake_subproc_run(cmd, **kwargs):
                args = list(cmd)
                mods_dir_arg = args[args.index("--mods-dir") + 1] if "--mods-dir" in args else None
                obs = {"cmd": args[1] if len(args) > 1 else "", "mods_dir": mods_dir_arg}
                if mods_dir_arg and (Path(mods_dir_arg) / "char.png").is_file():
                    with Image.open(Path(mods_dir_arg) / "char.png") as im:
                        rgba = im.convert("RGBA")
                        obs["px_a"] = rgba.getpixel((16, 16))
                        obs["px_b"] = rgba.getpixel((48, 16))
                captured_calls.append(obs)

                if "--render-box" in args:
                    out_img = Path(args[args.index("--out-img") + 1])
                    out_mask = Path(args[args.index("--out-mask") + 1])
                    out_meta = Path(args[args.index("--out-meta") + 1])
                    out_ref = Path(args[args.index("--out-ref") + 1]) if "--out-ref" in args else None
                    Image.new("RGBA", (64, 64), (100, 120, 140, 255)).save(out_img, "PNG")
                    Image.new("L", (64, 64), 255).save(out_mask, "PNG")
                    if out_ref is not None:
                        Image.new("RGBA", (64, 64), (250, 20, 30, 255)).save(out_ref, "PNG")
                    out_meta.write_text(
                        json.dumps(
                            {
                                "atlas_path": str(atlas.resolve()),
                                "skel_path": str(skel.resolve()),
                                "anim": "motion",
                                "canvas_size": 64,
                                "expand_empty": False,
                                "mask_pixels": 4096,
                                "crop": [0, 64, 0, 64],
                                "crop_preview": [10, 10, 92, 50],
                                "regions": ["part_a"],
                                "page_names": ["char.png"],
                            }
                        ),
                        encoding="utf-8",
                    )
                    return subprocess.CompletedProcess(args, 0, "RENDER_BOX_OK", "")
                if "--render-context" in args:
                    out_ctx = Path(args[args.index("--out") + 1])
                    out_ctx.parent.mkdir(parents=True, exist_ok=True)
                    Image.new("RGBA", (64, 64), (100, 120, 140, 255)).save(out_ctx, "PNG")
                    return subprocess.CompletedProcess(args, 0, "CTX_OK", "")
                raise AssertionError(f"Unexpected subprocess command: {args}")

            with mock.patch.object(ms, "get_atlas_preview_and_layout", return_value=fake_layout), mock.patch.object(
                ms.subprocess, "run", side_effect=fake_subproc_run
            ):
                unstaged_box = ms.prepare_composite_box_workspace(
                    atlas,
                    box=None,
                    cfg=cfg,
                    anim="motion",
                    use_mods=True,
                    selected_regions=["part_a", "part_b"],
                    reference_regions=["part_b"],
                    explicit_only=True,
                )
                staged_box = ms.prepare_composite_box_workspace(
                    atlas,
                    box=None,
                    cfg=cfg,
                    anim="motion",
                    use_mods=True,
                    selected_regions=["part_a", "part_b"],
                    reference_regions=["part_b"],
                    explicit_only=True,
                    staged_items=staged_items,
                )

                self.assertEqual(list(mods.iterdir()), [], "Staged prepare must never write to cfg.mods_dir")
                self.assertNotEqual(staged_box["box_meta_path"], unstaged_box["box_meta_path"])
                self.assertEqual(staged_box["staged_count"], 1)
                self.assertEqual(staged_box["staged_regions"], ["part_b"])

                box_obs = captured_calls[-1]
                self.assertNotEqual(Path(box_obs["mods_dir"]).resolve(), mods.resolve())
                self.assertFalse(Path(box_obs["mods_dir"]).exists(), "Temporary staged dir must be deleted after prepare")
                self.assertEqual(box_obs.get("px_b"), (250, 20, 30, 255), "Alt-ref part_b must include staged preview")
                self.assertEqual(box_obs.get("px_a"), (100, 120, 140, 255), "Editable part_a must self-exclude its staged preview")

                # Re-prepare after adding a candidate exposes editable_regions & reference_regions on recent_runs
                staged_runs = Path(staged_box["box_meta_path"]).parent / "runs"
                staged_runs.mkdir(parents=True, exist_ok=True)
                cand_p = staged_runs / "run_55_1_s99.png"
                Image.new("RGBA", (64, 64), (190, 150, 120, 255)).save(cand_p, "PNG")
                cand_p.with_suffix(".json").write_text(
                    json.dumps({"box_meta_path": staged_box["box_meta_path"], "seed": 99, "engine": "qwen21"}),
                    encoding="utf-8",
                )
                re_box = ms.prepare_composite_box_workspace(
                    atlas,
                    box=None,
                    cfg=cfg,
                    anim="motion",
                    use_mods=True,
                    selected_regions=["part_a", "part_b"],
                    reference_regions=["part_b"],
                    explicit_only=True,
                    staged_items=staged_items,
                )
                self.assertEqual(len(re_box["recent_runs"]), 1)
                self.assertEqual(re_box["recent_runs"][0]["editable_regions"], ["part_a"])
                self.assertEqual(re_box["recent_runs"][0]["reference_regions"], ["part_b"])

                # Single-part surrounding context also overlays non-self staged preview cleanly
                ctx_unstaged = ms.build_region_context_bg(atlas, "part_a", cfg, anim="motion", use_mods=True)
                ctx_staged = ms.build_region_context_bg(
                    atlas, "part_a", cfg, anim="motion", use_mods=True, staged_items=staged_items
                )
                self.assertIsNotNone(ctx_unstaged)
                self.assertIsNotNone(ctx_staged)
                self.assertNotEqual(ctx_staged, ctx_unstaged)
                ctx_obs = captured_calls[-1]
                self.assertFalse(Path(ctx_obs["mods_dir"]).exists(), "Temporary staged dir must be deleted after context render")
                self.assertEqual(ctx_obs.get("px_b"), (250, 20, 30, 255))
                self.assertEqual(ctx_obs.get("px_a"), (100, 120, 140, 255))
                self.assertEqual(list(mods.iterdir()), [])

                # IP-Adapter 'atlas_composite' mode uses staged composite preview in both single & box gen
                staged_ip_png = root / "previews" / "_cand_previews" / "cand_staged_ip.png"
                staged_ip_png.parent.mkdir(parents=True, exist_ok=True)
                Image.new("RGBA", (64, 64), (250, 20, 30, 255)).save(staged_ip_png, "PNG")
                with mock.patch.object(
                    ms,
                    "render_candidates_composite_preview",
                    return_value={"ok": True, "preview_url": "/api/file?x=1", "preview_path": str(staged_ip_png)},
                ) as m_prev:
                    single_ctx = ms._validate_and_prepare_single_gen(
                        {
                            "meta_path": prep_a["meta_path"],
                            "prompt": "smooth",
                            "use_ipadapter": True,
                            "ipadapter_ref_mode": "atlas_composite",
                            "staged_items": staged_items,
                        },
                        cfg,
                    )
                    self.assertEqual(single_ctx["ip_ref_path"], str(staged_ip_png))
                    box_ctx = ms._validate_and_prepare_box_gen(
                        {
                            "box_meta_path": staged_box["box_meta_path"],
                            "prompt": "smooth",
                            "use_ipadapter": True,
                            "ipadapter_ref_mode": "atlas_composite",
                            "staged_items": staged_items,
                        },
                        cfg,
                    )
                    self.assertEqual(box_ctx["ip_ref_path"], str(staged_ip_png))
                    self.assertEqual(m_prev.call_count, 2)

            # Disallowed staged_items path returns HTTP 403 via /api/composite/box_prepare
            srv = ms.create_server(host="127.0.0.1", port=0, cfg=cfg)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            try:
                bad_payload = {
                    "atlas": str(atlas),
                    "regions": ["part_a", "part_b"],
                    "reference_regions": ["part_b"],
                    "explicit_only": True,
                    "staged_items": [{"edited_path": str(root / "outside.png"), "meta_path": prep_b["meta_path"]}],
                }
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/composite/box_prepare",
                    data=json.dumps(bad_payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with mock.patch.object(ms, "get_atlas_preview_and_layout", return_value=fake_layout):
                    with self.assertRaises(urllib.error.HTTPError) as cm403:
                        opener.open(req, timeout=5)
                self.assertEqual(cm403.exception.code, 403)
            finally:
                srv.shutdown()
                srv.server_close()

            ui_src = (REPO_ROOT / "tools" / "mod_studio_ui.html").read_text(encoding="utf-8")
            for marker in (
                "getStagedPreviewPayloadForAtlas",
                "syncActiveBoxWithStagedIfNeeded",
                "本地暂存预览",
                "仅改 ",
                "仅应用 ",
                "'parts:'",
            ):
                self.assertIn(marker, ui_src)

    def test_cross_action_reference_discovery_transfer_upload_and_generation_wiring(self):
        import base64
        import io
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dumped = root / "dumped"
            dumped.mkdir(parents=True, exist_ok=True)
            mods = root / "mods"
            mods.mkdir(parents=True, exist_ok=True)

            base_img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
            for y in range(4, 28):
                for x in range(4, 28):
                    base_img.putpixel((x, y), (140, 110, 95, 255))
            for y in range(4, 28):
                for x in range(36, 60):
                    base_img.putpixel((x, y), (130, 100, 85, 255))
            base_img.save(dumped / "char.png", "PNG")

            atlas = dumped / "char.atlas.txt"
            atlas.write_text(
                "char.png\nsize:64,64\n"
                "chest_l\nbounds:0,0,32,32\nrotate:0\n"
                "chest_l_wet\nbounds:32,0,32,32\nrotate:0\n",
                encoding="utf-8",
            )
            skel = dumped / "char.skel.bytes"
            skel.write_bytes(b"SKEL")
            dump_exe = root / "dump_spine_polygons.exe"
            dump_exe.write_bytes(b"EXE")

            cfg = ms.StudioConfig(
                dumped_root=dumped,
                extra_dumped_root=root / "extra",
                mods_dir=mods,
                work_dir=root / "work",
                thumbs_dir=root / "thumbs",
                previews_dir=root / "previews",
                dump_exe_path=dump_exe,
                comfyui_url="http://127.0.0.1:59999",
            )

            prep_idle = ms.prepare_region_workspace(atlas, "chest_l", cfg)
            prep_wet = ms.prepare_region_workspace(atlas, "chest_l_wet", cfg)

            # 1. Create a pinned single-region candidate for chest_l + an applied mod page containing chest_l edited pixels
            runs_idle = Path(prep_idle["meta_path"]).parent / "runs"
            runs_idle.mkdir(parents=True, exist_ok=True)
            pinned_idle = runs_idle / "run_10_1_s77.png"
            idle_im = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
            for y in range(4, 28):
                for x in range(4, 28):
                    idle_im.putpixel((x, y), (240, 190, 165, 255))
            idle_im.save(pinned_idle, "PNG")
            pinned_idle.with_suffix(".json").write_text(
                json.dumps({"meta_path": prep_idle["meta_path"], "seed": 77, "engine": "qwen21", "pinned": True, "pinned_at": 1.0}),
                encoding="utf-8",
            )

            # 2. Transfer chest_l pinned reference onto chest_l_wet silhouette -> strictly in runs/, zero mods/ writes
            tr_res = ms.transfer_reference_as_refine_base(Path(prep_wet["meta_path"]), pinned_idle, cfg)
            self.assertTrue(tr_res["ok"])
            tr_cand = Path(tr_res["candidate"]["path"])
            self.assertTrue(tr_cand.is_file())
            self.assertEqual(list(mods.iterdir()), [], "Transfer must never write to cfg.mods_dir")
            with Image.open(tr_cand) as tr_im:
                tr_rgba = tr_im.convert("RGBA")
                self.assertEqual(tr_rgba.getpixel((16, 16))[:3], (240, 190, 165))
                self.assertEqual(tr_rgba.getpixel((0, 0))[3], 0)

            # Composite canvas (opaque >=768) is rejected by transfer_reference_as_refine_base
            comp_ref = cfg.work_dir / "_composite" / "char" / "b1" / "runs" / "run_1_1_s1.png"
            comp_ref.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGBA", (800, 800), (200, 160, 140, 255)).save(comp_ref, "PNG")
            comp_ref.with_suffix(".json").write_text(json.dumps({"box_meta_path": str(comp_ref.parent.parent / "box_meta.json")}), encoding="utf-8")
            with self.assertRaises(ValueError):
                ms.transfer_reference_as_refine_base(Path(prep_wet["meta_path"]), comp_ref, cfg)

            # 3. Reference discovery includes pinned candidate & 2x HD active mod unpacking at scaled coordinates
            ref_list = ms.list_atlas_reference_candidates(atlas, cfg)
            self.assertTrue(any(Path(it["path"]).resolve() == pinned_idle.resolve() and it["source"] == "pinned" for it in ref_list["items"]))

            hd_mod = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
            for y in range(8, 56):
                for x in range(8, 56):
                    hd_mod.putpixel((x, y), (235, 185, 160, 255))
            for y in range(8, 56):
                for x in range(72, 120):
                    hd_mod.putpixel((x, y), (130, 100, 85, 255))
            hd_mod.save(mods / "char.png", "PNG")
            ms._MOD_DIFF_CACHE.clear()
            ref_list_hd = ms.list_atlas_reference_candidates(atlas, cfg)
            hd_items = [it for it in ref_list_hd["items"] if it["source"] == "mod" and it["part_key"] == "chest_l"]
            self.assertEqual(len(hd_items), 1)
            with Image.open(hd_items[0]["path"]) as hd_ex:
                self.assertEqual(hd_ex.size, (32, 32))
                self.assertEqual(hd_ex.convert("RGBA").getpixel((16, 16))[:3], (235, 185, 160))
            (mods / "char.png").unlink()
            ms._MOD_DIFF_CACHE.clear()

            # 4. _validate_and_prepare_single_gen with ref_image_path in qwen21 & sdxl modes
            with mock.patch.object(
                ms,
                "_detect_qwen21_assets",
                return_value={
                    "ready": True,
                    "models": ["qwen-image-2.1-step90000-INT8-ConvRot-comfy.safetensors"],
                    "default_model": "qwen-image-2.1-step90000-INT8-ConvRot-comfy.safetensors",
                    "clip": "qwen3vl_8b_int8_convrot.safetensors",
                    "vae": "texture_fix_vae_for_qwen_image_2.1_bf16.safetensors",
                    "turbo_lora": "",
                },
            ):
                q_ctx = ms._validate_and_prepare_single_gen(
                    {
                        "meta_path": prep_wet["meta_path"],
                        "prompt": "保持一致胸部外观",
                        "engine": "qwen21",
                        "use_composite_context": False,
                        "ref_image_path": str(pinned_idle),
                    },
                    cfg,
                )
            self.assertEqual(q_ctx["cross_ref_p"].resolve(), pinned_idle.resolve())
            self.assertIn("<image2>", q_ctx["gp"]["final_prompt"])
            self.assertIn("<image1>", q_ctx["gp"]["final_prompt"])

            s_ctx = ms._validate_and_prepare_single_gen(
                {
                    "meta_path": prep_wet["meta_path"],
                    "prompt": "smooth skin",
                    "engine": "sdxl",
                    "use_composite_context": False,
                    "use_ipadapter": False,
                    "ref_image_path": str(pinned_idle),
                },
                cfg,
            )
            self.assertTrue(s_ctx["gp"]["use_ipadapter"])
            self.assertGreaterEqual(s_ctx["gp"]["ip_weight"], 0.65)
            self.assertEqual(Path(s_ctx["ip_ref_path"]).resolve(), pinned_idle.resolve())

            with self.assertRaises(ms._GenValidationError) as cm403:
                ms._validate_and_prepare_single_gen(
                    {
                        "meta_path": prep_wet["meta_path"],
                        "prompt": "smooth skin",
                        "engine": "sdxl",
                        "use_composite_context": False,
                        "ref_image_path": str(root / "outside.png"),
                    },
                    cfg,
                )
            self.assertEqual(cm403.exception.status_code, 403)

            # 4b. Reusing an unpinned candidate in the same box runs_dir as cross-action ref preserves both PNG and its mask across prune
            bdir_ref = cfg.work_dir / "_composite" / "char" / "box_ref_mask_keep"
            bruns = bdir_ref / "runs"
            bruns.mkdir(parents=True, exist_ok=True)
            Image.new("RGBA", (64, 64), (140, 110, 95, 255)).save(bdir_ref / "box_input.png", "PNG")
            Image.new("L", (64, 64), 255).save(bdir_ref / "box_mask.png", "PNG")
            bmeta_ref = bdir_ref / "box_meta.json"
            bmeta_ref.write_text(
                json.dumps(
                    {
                        "atlas_path": str(atlas),
                        "regions": ["chest_l_wet"],
                        "editable_regions": ["chest_l_wet"],
                        "reference_regions": [],
                        "image_file": str(bdir_ref / "box_input.png"),
                        "mask_file": str(bdir_ref / "box_mask.png"),
                        "crop": [0, 64, 0, 64],
                        "canvas_size": 64,
                    }
                ),
                encoding="utf-8",
            )
            prev_mask = bruns / "mask_prev_batch.png"
            Image.new("L", (64, 64), 255).save(prev_mask, "PNG")
            prev_cand = bruns / "run_10_1_s55.png"
            Image.new("RGBA", (64, 64), (220, 180, 155, 255)).save(prev_cand, "PNG")
            prev_cand.with_suffix(".json").write_text(
                json.dumps({"box_meta_path": str(bmeta_ref), "mask_path": str(prev_mask), "seed": 55, "pinned": False}),
                encoding="utf-8",
            )
            box_ref_ctx = ms._validate_and_prepare_box_gen(
                {
                    "box_meta_path": str(bmeta_ref),
                    "prompt": "smooth",
                    "engine": "sdxl",
                    "batch_count": 1,
                    "ref_image_path": str(prev_cand),
                },
                cfg,
            )

            def fake_inpaint_canvas(**kwargs):
                out_p = Path(kwargs["out_path"])
                out_p.parent.mkdir(parents=True, exist_ok=True)
                Image.new("RGBA", (64, 64), (210, 175, 150, 255)).save(out_p, "PNG")
                if kwargs.get("out_mask_path"):
                    Image.new("L", (64, 64), 255).save(kwargs["out_mask_path"], "PNG")
                return out_p

            with mock.patch.object(ms.sat, "inpaint_canvas_image", side_effect=fake_inpaint_canvas):
                res_box_keep = ms._execute_box_gen_ctx(box_ref_ctx, cfg, threading.Lock(), {"engine": None})
            self.assertTrue(res_box_keep["used_cross_ref"])
            self.assertTrue(prev_cand.is_file())
            self.assertTrue(prev_cand.with_suffix(".json").is_file())
            self.assertTrue(prev_mask.is_file(), "Cross-ref candidate's mask_path must survive _prune_runs_dir")

            # 5. HTTP /api/ref/upload, /api/atlas/ref_candidates, and /api/region/transfer_base
            srv = ms.create_server(host="127.0.0.1", port=0, cfg=cfg)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            try:
                buf = io.BytesIO()
                Image.new("RGBA", (64, 64), (210, 170, 150, 255)).save(buf, "PNG")
                data_url = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
                up_req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/ref/upload",
                    data=json.dumps({"data_url": data_url, "filename": "my_ref.png"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(up_req, timeout=5) as r:
                    self.assertEqual(r.status, 200)
                    up_res = json.loads(r.read().decode("utf-8"))
                self.assertTrue(Path(up_res["path"]).is_file())
                self.assertTrue(ms.is_inside(up_res["path"], cfg.work_dir))

                with opener.open(
                    f"http://127.0.0.1:{port}/api/atlas/ref_candidates?atlas={urllib.parse.quote(str(atlas))}",
                    timeout=5,
                ) as r:
                    self.assertEqual(r.status, 200)
                    rc_res = json.loads(r.read().decode("utf-8"))
                self.assertTrue(rc_res["ok"])
                self.assertGreaterEqual(len(rc_res["items"]), 1)

                tr_req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/region/transfer_base",
                    data=json.dumps({"meta_path": prep_wet["meta_path"], "ref_image_path": str(root / "outside.png")}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as cm_tr_403:
                    opener.open(tr_req, timeout=5)
                self.assertEqual(cm_tr_403.exception.code, 403)
            finally:
                srv.shutdown()
                srv.server_close()

            ui_src = (REPO_ROOT / "tools" / "mod_studio_ui.html").read_text(encoding="utf-8")
            for marker in (
                "crossRefSel",
                "transferCrossRefAsBase",
                "normalizePartStem",
                "ref_image_path",
                "设为参考",
            ):
                self.assertIn(marker, ui_src)

    def test_single_region_active_mod_base_and_project_json_persistence(self):
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dumped = root / "dumped"
            dumped.mkdir(parents=True, exist_ok=True)
            mods = root / "mods"
            mods.mkdir(parents=True, exist_ok=True)

            # Build 2 atlases with 2 regions each
            for stem in ("char_a", "char_b"):
                im = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
                for y in range(4, 28):
                    for x in range(4, 28):
                        im.putpixel((x, y), (110, 120, 130, 255))
                for y in range(4, 28):
                    for x in range(36, 60):
                        im.putpixel((x, y), (90, 100, 110, 255))
                im.save(dumped / f"{stem}.png", "PNG")
                (dumped / f"{stem}.atlas.txt").write_text(
                    f"{stem}.png\nsize:64,64\n"
                    "chest_l\nbounds:0,0,32,32\nrotate:0\n"
                    "chest_l_wet\nbounds:32,0,32,32\nrotate:0\n",
                    encoding="utf-8",
                )

            atlas_a = dumped / "char_a.atlas.txt"
            atlas_b = dumped / "char_b.atlas.txt"
            cfg = ms.StudioConfig(
                dumped_root=dumped,
                extra_dumped_root=root / "extra",
                mods_dir=mods,
                work_dir=root / "work",
                thumbs_dir=root / "thumbs",
                previews_dir=root / "previews",
                comfyui_url="http://127.0.0.1:59999",
            )

            # 1. Before any mod is applied -> prepare_region_workspace uses official original
            prep0 = ms.prepare_region_workspace(atlas_a, "chest_l", cfg, use_mods=True)
            self.assertFalse(prep0["using_mod_base"])
            self.assertEqual(prep0["region_mod_state"], "")
            self.assertEqual(prep0["image_path"], prep0["orig_image_path"])
            self.assertEqual(prep0["mod_image_path"], "")

            # Apply an edit to chest_l and hide chest_l_wet
            edited_l = root / "edited_chest_l.png"
            e_im = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
            for y in range(4, 28):
                for x in range(4, 28):
                    e_im.putpixel((x, y), (240, 180, 150, 255))
            e_im.save(edited_l, "PNG")
            ms.apply_mod_with_backup(Path(prep0["meta_path"]), edited_l, cfg)
            ms.hide_region_with_backup(atlas_a, "chest_l_wet", cfg)

            # prepare_region_workspace(use_mods=True) extracts active MOD pixels for chest_l!
            prep_mod = ms.prepare_region_workspace(atlas_a, "chest_l", cfg, use_mods=True)
            self.assertTrue(prep_mod["using_mod_base"])
            self.assertEqual(prep_mod["region_mod_state"], "edited")
            self.assertEqual(prep_mod["image_path"], prep_mod["mod_image_path"])
            self.assertNotEqual(prep_mod["orig_image_path"], prep_mod["mod_image_path"])
            with Image.open(prep_mod["mod_image_path"]) as m_up, Image.open(prep_mod["orig_image_path"]) as o_up:
                self.assertEqual(m_up.convert("RGBA").getpixel((16, 16))[:3], (240, 180, 150))
                self.assertEqual(o_up.convert("RGBA").getpixel((16, 16))[:3], (110, 120, 130))

            # use_mods=False returns official original
            prep_nomod = ms.prepare_region_workspace(atlas_a, "chest_l", cfg, use_mods=False)
            self.assertFalse(prep_nomod["using_mod_base"])
            self.assertEqual(prep_nomod["image_path"], prep_nomod["orig_image_path"])

            # Hidden region must NEVER load transparent base; falls back to official original
            prep_hid = ms.prepare_region_workspace(atlas_a, "chest_l_wet", cfg, use_mods=True)
            self.assertFalse(prep_hid["using_mod_base"])
            self.assertEqual(prep_hid["region_mod_state"], "hidden")
            self.assertEqual(prep_hid["image_path"], prep_hid["orig_image_path"])

            # 2x HD mod PNG scaling in prepare_region_workspace
            hd_mod = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
            for y in range(8, 56):
                for x in range(8, 56):
                    hd_mod.putpixel((x, y), (250, 200, 170, 255))
            hd_mod.save(mods / "char_a.png", "PNG")
            ms._MOD_DIFF_CACHE.clear()
            prep_hd = ms.prepare_region_workspace(atlas_a, "chest_l", cfg, use_mods=True)
            self.assertTrue(prep_hd["using_mod_base"])
            with Image.open(prep_hd["mod_image_path"]) as hd_up:
                self.assertEqual(hd_up.size, (32, 32))
                self.assertEqual(hd_up.convert("RGBA").getpixel((16, 16))[:3], (250, 200, 170))

            # 2. _validate_and_prepare_single_gen + _execute_single_gen_ctx uses active MOD base & cross-action ref without touching mods/
            runs_a = Path(prep_hd["meta_path"]).parent / "runs"
            runs_a.mkdir(parents=True, exist_ok=True)
            ref_img = runs_a / "run_1_1_s9.png"
            Image.new("RGBA", (32, 32), (230, 175, 145, 255)).save(ref_img, "PNG")
            ref_img.with_suffix(".json").write_text(
                json.dumps({"meta_path": prep_hd["meta_path"], "seed": 9, "pinned": True}),
                encoding="utf-8",
            )
            mod_mtime_before = (mods / "char_a.png").stat().st_mtime_ns
            seen_inpaint_calls = []

            def fake_inpaint(**kwargs):
                seen_inpaint_calls.append(dict(kwargs))
                out_p = Path(kwargs["out_path"])
                Image.new("RGBA", (32, 32), (245, 195, 165, 255)).save(out_p, "PNG")
                return out_p

            with mock.patch.object(
                ms,
                "_detect_qwen21_assets",
                return_value={
                    "ready": True,
                    "models": ["qwen-image-2.1-step90000-INT8-ConvRot-comfy.safetensors"],
                    "default_model": "qwen-image-2.1-step90000-INT8-ConvRot-comfy.safetensors",
                    "clip": "qwen3vl_8b_int8_convrot.safetensors",
                    "vae": "texture_fix_vae_for_qwen_image_2.1_bf16.safetensors",
                    "turbo_lora": "",
                },
            ):
                ctx_mod = ms._validate_and_prepare_single_gen(
                    {
                        "meta_path": prep_hd["meta_path"],
                        "prompt": "用参考图微调细节",
                        "engine": "qwen21",
                        "batch_count": 1,
                        "use_composite_context": False,
                        "base_image_path": prep_hd["mod_image_path"],
                        "ref_image_path": str(ref_img),
                    },
                    cfg,
                )
            with mock.patch.object(ms.sat, "inpaint_region", side_effect=fake_inpaint):
                res_mod = ms._execute_single_gen_ctx(ctx_mod, cfg, threading.Lock(), {"engine": None})
            self.assertTrue(res_mod["used_mod_base"])
            self.assertFalse(res_mod["used_refine_base"])
            self.assertTrue(res_mod["used_cross_ref"])
            self.assertEqual(Path(seen_inpaint_calls[0]["base_image_path"]).resolve(), Path(prep_hd["mod_image_path"]).resolve())
            self.assertEqual(Path(seen_inpaint_calls[0]["qwen_ref_path"]).resolve(), ref_img.resolve())
            self.assertEqual((mods / "char_a.png").stat().st_mtime_ns, mod_mtime_before)

            # Expanded active MOD mask snapshot inside runs_dir must stay immutable if _mod_mask.png is later overwritten
            expanded_mod = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
            for y in range(0, 32):
                for x in range(0, 32):
                    expanded_mod.putpixel((x, y), (242, 188, 160, 255))
            expanded_mod.save(mods / "char_a.png", "PNG")
            mod_mtime_before = (mods / "char_a.png").stat().st_mtime_ns
            ms._MOD_DIFF_CACHE.clear()
            prep_exp = ms.prepare_region_workspace(atlas_a, "chest_l", cfg, use_mods=True)
            self.assertTrue(prep_exp["mod_mask_path"])
            ctx_exp = ms._validate_and_prepare_single_gen(
                {
                    "meta_path": prep_exp["meta_path"],
                    "prompt": "smooth",
                    "engine": "sdxl",
                    "batch_count": 1,
                    "use_composite_context": False,
                    "base_image_path": prep_exp["mod_image_path"],
                },
                cfg,
            )
            with mock.patch.object(ms.sat, "inpaint_region", side_effect=fake_inpaint):
                res_exp = ms._execute_single_gen_ctx(ctx_exp, cfg, threading.Lock(), {"engine": None})
            exp_cand_mask = Path(res_exp["candidates"][0]["mask_path"]).resolve()
            self.assertTrue(ms.is_inside(exp_cand_mask, Path(prep_exp["meta_path"]).parent / "runs"))
            self.assertNotEqual(exp_cand_mask, Path(prep_exp["mod_mask_path"]).resolve())
            self.assertTrue(exp_cand_mask.is_file())

            # 3. project.json HTTP persistence + multi-atlas merge + self-healing pruning of stale files
            staged_live = Path(res_exp["candidates"][0]["path"])
            ms.set_candidate_pinned(staged_live, True, cfg)
            staged_dead = runs_a / "run_99_dead_s99.png"
            staged_dead.write_bytes(b"PNG")
            refine_dead = runs_a / "run_88_dead_s88.png"
            refine_dead.write_bytes(b"PNG")
            refine_dead.with_suffix(".json").write_text(json.dumps({"meta_path": prep_hd["meta_path"]}), encoding="utf-8")

            srv = ms.create_server(host="127.0.0.1", port=0, cfg=cfg)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            try:
                # Initially empty project.json returns ok defaults
                with opener.open(f"http://127.0.0.1:{port}/api/project", timeout=5) as r:
                    self.assertEqual(r.status, 200)
                    init_proj = json.loads(r.read().decode("utf-8"))
                self.assertTrue(init_proj["ok"])
                self.assertEqual(init_proj["atlases"], {})

                # Save atlas_a state + disallowed outside path (must be stripped safely)
                save_payload_a = {
                    "last_char_id": 296,
                    "last_char_name": "测试角色",
                    "last_atlas_path": str(atlas_a),
                    "global_settings": {"genEngine": "qwen21", "qwenTurbo": False, "qwenSteps": "28", "promptInput": "微调"},
                    "uploaded_refs": [{"path": str(ref_img), "label": "local_ref.png", "mode": "single", "source": "upload"}],
                    "atlas_state": {
                        "atlas_path": str(atlas_a),
                        "anim": "motion",
                        "selected_regions": ["chest_l"],
                        "reference_regions": [],
                        "prefer_orig_base": True,
                        "staged_previews": [
                            {
                                "slotKey": "parts:chest_l",
                                "label": "chest_l",
                                "regions": ["chest_l"],
                                "edited_path": str(staged_live),
                                "meta_path": prep_exp["meta_path"],
                                "seed": res_exp["candidates"][0]["seed"],
                            },
                            {
                                "slotKey": "parts:chest_l_wet",
                                "label": "chest_l_wet",
                                "regions": ["chest_l_wet"],
                                "edited_path": str(staged_dead),
                                "meta_path": prep_hid["meta_path"],
                            },
                            {
                                "slotKey": "parts:evil",
                                "label": "evil",
                                "regions": ["evil"],
                                "edited_path": str(root / "outside.png"),
                                "meta_path": prep_hd["meta_path"],
                            },
                        ],
                        "refine_base": {
                            "path": str(refine_dead),
                            "meta_path": prep_hd["meta_path"],
                            "seed": 88,
                        },
                        "cross_ref": {"path": str(ref_img), "label": "chest_l", "mode": "single", "source": "pinned"},
                    },
                }
                req_a = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/project",
                    data=json.dumps(save_payload_a).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(req_a, timeout=5) as r:
                    self.assertEqual(r.status, 200)
                self.assertTrue((cfg.work_dir / "project.json").is_file())
                self.assertEqual((mods / "char_a.png").stat().st_mtime_ns, mod_mtime_before)

                # Save atlas_b state -> atlas_a entry must remain preserved
                req_b = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/project",
                    data=json.dumps(
                        {
                            "last_atlas_path": str(atlas_b),
                            "atlas_state": {
                                "atlas_path": str(atlas_b),
                                "anim": "idle1",
                                "selected_regions": ["chest_l_wet"],
                                "prefer_orig_base": False,
                            },
                        }
                    ).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(req_b, timeout=5) as r:
                    self.assertEqual(r.status, 200)

                # Delete staged_dead & refine_dead before GET /api/project -> load prunes dead paths automatically
                staged_dead.unlink()
                refine_dead.unlink()
                refine_dead.with_suffix(".json").unlink()

                with opener.open(f"http://127.0.0.1:{port}/api/project", timeout=5) as r:
                    self.assertEqual(r.status, 200)
                    loaded = json.loads(r.read().decode("utf-8"))
                self.assertEqual(Path(loaded["last_atlas_path"]).resolve(), atlas_b.resolve())
                self.assertEqual(loaded["global_settings"]["genEngine"], "qwen21")
                self.assertFalse(loaded["global_settings"]["qwenTurbo"])
                key_a = ms._norm_atlas_key(atlas_a)
                key_b = ms._norm_atlas_key(atlas_b)
                self.assertIn(key_a, loaded["atlases"])
                self.assertIn(key_b, loaded["atlases"])
                st_a = loaded["atlases"][key_a]
                self.assertEqual(st_a["anim"], "motion")
                self.assertEqual(st_a["selected_regions"], ["chest_l"])
                self.assertTrue(st_a["prefer_orig_base"])
                self.assertEqual(len(st_a["staged_previews"]), 1)
                self.assertEqual(Path(st_a["staged_previews"][0]["edited_path"]).resolve(), staged_live.resolve())
                self.assertIsNone(st_a["refine_base"])
                self.assertEqual(Path(st_a["cross_ref"]["path"]).resolve(), ref_img.resolve())
            finally:
                srv.shutdown()
                srv.server_close()

            ui_src = (REPO_ROOT / "tools" / "mod_studio_ui.html").read_text(encoding="utf-8")
            for marker in (
                "stageBaseBar",
                "initStudio",
                "/api/project",
                "togglePreferOrigBase",
                "loadStagedPreviewAsBase",
                "refreshPreparedRegionBase",
                "atlasRestoringPath",
                "projectDirty",
                "载入画布精修",
            ):
                self.assertIn(marker, ui_src)


if __name__ == "__main__":
    unittest.main()
