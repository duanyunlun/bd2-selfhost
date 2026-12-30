"""CDN 静态资源回退、热更同步脚本容错、cp1252 兼容性与 PS1 UTF-8 启动参数回归测试。"""

import gzip
import importlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

SERVER_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
ROOT_DIR = os.path.abspath(os.path.join(SERVER_DIR, ".."))
if SERVER_DIR not in sys.path:
    sys.path.insert(0, SERVER_DIR)

SYNC_TOOLS_DIR = os.path.join(SERVER_DIR, "tools")
if SYNC_TOOLS_DIR not in sys.path:
    sys.path.insert(0, SYNC_TOOLS_DIR)

import app as app_mod  # noqa: E402
import sync_official_hotfix as soh  # noqa: E402


class _FakeConfig:
    def __init__(self, cdn_root: str, gd_root: str, mirror_ver: str = "20261202213817", version: str = "20261202213817"):
        self.cdn_root = cdn_root
        self.gd_root = gd_root
        self.mirror_ver = mirror_ver
        self.version = version

    def abs_path(self, key: str) -> str:
        if key == "cdn.root_dir":
            return self.cdn_root
        if key == "cdn.gamedata_root_dir":
            return self.gd_root
        return self.cdn_root

    def get(self, key: str, default=None):
        if key == "cdn.mirror_version":
            return self.mirror_ver
        if key == "cdn.version":
            return self.version
        return default


class TestCdnAndHotfixSync(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="bd2-cdn-sync-test-")
        self.tmp = self._tmp.name

    def tearDown(self):
        app_mod.Handler._bundle_cache_index_sig = None
        app_mod.Handler._bundle_cache_index_map = {}
        app_mod.Handler._sa_catalog_hash_sig = None
        app_mod.Handler._sa_catalog_hash_bytes = None
        self._tmp.cleanup()

    def test_sync_check_under_cp1252_does_not_crash(self):
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "cp1252"
        env.pop("PYTHONUTF8", None)
        res = subprocess.run(
            [sys.executable, os.path.join(SYNC_TOOLS_DIR, "sync_official_hotfix.py"), "--check"],
            capture_output=True,
            env=env,
            timeout=30,
        )
        stderr_txt = res.stderr.decode("utf-8", errors="replace")
        self.assertEqual(res.returncode, 0, f"cp1252 --check 失败: rc={res.returncode}, stderr={stderr_txt}")
        self.assertNotIn("UnicodeEncodeError", stderr_txt)

    def test_cdn_static_fallbacks_and_traversal_guard(self):
        fake_repo = os.path.join(self.tmp, "repo")
        cdn_root = os.path.join(self.tmp, "empty_cdn")
        gd_root = os.path.join(self.tmp, "empty_gd")
        os.makedirs(cdn_root, exist_ok=True)
        os.makedirs(gd_root, exist_ok=True)

        addr_dir = os.path.join(fake_repo, "client", "state", "private", "com.unity.addressables")
        os.makedirs(addr_dir, exist_ok=True)
        with open(os.path.join(addr_dir, "catalog_alpha.hash"), "wb") as f:
            f.write(b"bfb40e46696d1d0668e31d26d1c2a070")
        with open(os.path.join(addr_dir, "catalog_alpha.json"), "wb") as f:
            f.write(b'{"m_LocatorId":"mock"}')
        file_json_payload = {
            "version": "20261202213558",
            "bundles": [
                {
                    "bundleName": "abc123bundle",
                    "hash": "deadbeef1234",
                    "readableName": "common/ui/test_bundle",
                    "size": 9,
                }
            ],
        }
        with open(os.path.join(addr_dir, "file.json"), "wb") as f:
            f.write(gzip.compress(json.dumps(file_json_payload).encode("utf-8")))

        cache_root = os.path.join(fake_repo, "client", "state", "private", "BundleCache")
        bundle_data = os.path.join(cache_root, "abc123bundle", "deadbeef1234", "__data")
        os.makedirs(os.path.dirname(bundle_data), exist_ok=True)
        with open(bundle_data, "wb") as f:
            f.write(b"UNITYFS99")

        secret_file = os.path.join(self.tmp, "secret.txt")
        with open(secret_file, "wb") as f:
            f.write(b"TOP_SECRET")

        fake_home = os.path.join(self.tmp, "fake_home")
        os.makedirs(fake_home, exist_ok=True)
        fake_cfg = _FakeConfig(cdn_root, gd_root)

        with mock.patch.object(app_mod, "config", fake_cfg), \
             mock.patch.object(app_mod, "_REPO_ROOT", fake_repo), \
             mock.patch.dict(os.environ, {"USERPROFILE": fake_home, "BD2_GAME_DIR": "", "BD2_CACHE_DIR": ""}, clear=False):
            app_mod.Handler._bundle_cache_index_sig = None
            app_mod.Handler._bundle_cache_index_map = {}

            # 1) 空 CDN 目录下，HD 与 SD 均能回退到本地 Addressables 元数据与默认 catalog_sound.json
            for res in ("HD", "SD"):
                p_hash, b_hash, _ = app_mod.Handler._resolve_cdn_static(f"ServerData/StandaloneWindows64/{res}/20261202213817/catalog_alpha.hash")
                self.assertTrue(p_hash and p_hash.endswith("catalog_alpha.hash"))
                self.assertIsNone(b_hash)

                p_cat, _, _ = app_mod.Handler._resolve_cdn_static(f"ServerData/StandaloneWindows64/{res}/20261202213817/catalog_alpha.json")
                self.assertTrue(p_cat and p_cat.endswith("catalog_alpha.json"))

                p_fh, _, _ = app_mod.Handler._resolve_cdn_static(f"ServerData/StandaloneWindows64/{res}/20261202213817/catalog_alpha_file_hash.json")
                self.assertTrue(p_fh and p_fh.endswith("file.json"))

                p_snd, b_snd, tag_snd = app_mod.Handler._resolve_cdn_static(f"ServerData/StandaloneWindows64/{res}/20261202213817/catalog_sound.json")
                self.assertIsNone(p_snd)
                self.assertIsNotNone(b_snd)
                self.assertEqual(tag_snd, "fallback=default_sound")
                self.assertIn("entries", json.loads(b_snd.decode("utf-8")))

            # 2) Bundle 请求可按 file.json 映射回退到本地 BundleCache __data
            p_b, _, tag_b = app_mod.Handler._resolve_cdn_static("ServerData/StandaloneWindows64/SD/20261202213817/common/ui/test_bundle.bundle")
            self.assertEqual(os.path.realpath(p_b), os.path.realpath(bundle_data))
            self.assertEqual(tag_b, "fallback=cache")

            # 3) HD 有目录而 SD 无目录时，SD 请求回退到 HD
            hd_custom = os.path.join(cdn_root, "StandaloneWindows64", "HD", "20261202213817", "only_hd.bundle")
            os.makedirs(os.path.dirname(hd_custom), exist_ok=True)
            with open(hd_custom, "wb") as f:
                f.write(b"HD-DATA")
            p_sd_fb, _, _ = app_mod.Handler._resolve_cdn_static("ServerData/StandaloneWindows64/SD/20261202213817/only_hd.bundle")
            self.assertEqual(os.path.realpath(p_sd_fb), os.path.realpath(hd_custom))

            # 3.5) 精确版本 SD/v2 应优先于陈旧同清晰度 HD/v1
            hd_v1 = os.path.join(cdn_root, "StandaloneWindows64", "HD", "v1", "shared_ver.bundle")
            sd_v2 = os.path.join(cdn_root, "StandaloneWindows64", "SD", "v2", "shared_ver.bundle")
            os.makedirs(os.path.dirname(hd_v1), exist_ok=True)
            os.makedirs(os.path.dirname(sd_v2), exist_ok=True)
            with open(hd_v1, "wb") as f:
                f.write(b"OLD-HD-V1")
            with open(sd_v2, "wb") as f:
                f.write(b"NEW-SD-V2")
            p_ver, _, tag_ver = app_mod.Handler._resolve_cdn_static("ServerData/StandaloneWindows64/HD/v2/shared_ver.bundle")
            self.assertEqual(os.path.realpath(p_ver), os.path.realpath(sd_v2))
            self.assertEqual(tag_ver, "cdn:SD/v2")

            # 4) 目录穿越严禁越权读取
            for bad in (
                "../../secret.txt",
                "..\\..\\secret.txt",
                "ServerData/StandaloneWindows64/HD/20261202213817/../../../../secret.txt",
            ):
                p_bad, b_bad, _ = app_mod.Handler._resolve_cdn_static(bad)
                self.assertIsNone(p_bad, f"目录穿越未拦截: {bad}")
                self.assertIsNone(b_bad)

            p_gd_bad, _ = app_mod.Handler._resolve_gamedata_static("../secret.txt")
            self.assertIsNone(p_gd_bad)

    def test_sync_addressables_isolated_without_file_json_and_preserves_version(self):
        fake_root = os.path.join(self.tmp, "sync_ws")
        off_state = os.path.join(fake_root, "client", "state", "official")
        priv_state = os.path.join(fake_root, "client", "state", "private")
        cdn_root = os.path.join(fake_root, "cdn")
        addr_dir = os.path.join(off_state, "com.unity.addressables")
        os.makedirs(addr_dir, exist_ok=True)
        os.makedirs(priv_state, exist_ok=True)
        os.makedirs(cdn_root, exist_ok=True)

        with open(os.path.join(addr_dir, "catalog_alpha.hash"), "wb") as f:
            f.write(b"11223344556677889900aabbccddeeff")
        with open(os.path.join(addr_dir, "catalog_alpha.json"), "wb") as f:
            f.write(b'{"mock":"catalog"}')
        # 故意同时写入 file.json（带 20261202213558）测试首次填充保留 20261202213817；再测无 file.json 场景
        server_cfg = {
            "cdn": {
                "version": "20261202213817",
                "version_sd": "20261202213817",
                "resolution": "HD",
                "mirror_version": "20261202213817",
            }
        }
        trace_info = {"client_version": "", "bundle_version": "", "gamedata_version": "", "session": ""}

        with mock.patch.object(soh, "ROOT_DIR", fake_root), \
             mock.patch.object(soh, "OFFICIAL_STATE", off_state), \
             mock.patch.object(soh, "PRIVATE_STATE", priv_state), \
             mock.patch.object(soh, "CDN_ROOT", cdn_root), \
             mock.patch.object(soh, "GAME_DIR", os.path.join(fake_root, "game")), \
             mock.patch.object(soh, "LL_GAME_DIR", os.path.join(fake_root, "nonexistent_ll")), \
             mock.patch.object(soh, "_read_official_playerprefs_bundle_info", return_value=("HD", "")):
            # 场景 A: 无 file.json 也应成功同时写出 HD 与 SD 目录及 catalog_sound.json
            changed, info = soh._sync_addressables(server_cfg, trace_info, {}, check_only=False, force=False)
            self.assertTrue(changed)
            self.assertEqual(info["version"], "20261202213817")
            for res in ("HD", "SD"):
                out_dir = os.path.join(cdn_root, "StandaloneWindows64", res, "20261202213817")
                self.assertTrue(os.path.isfile(os.path.join(out_dir, "catalog_alpha.hash")))
                self.assertTrue(os.path.isfile(os.path.join(out_dir, "catalog_alpha.json")))
                self.assertTrue(os.path.isfile(os.path.join(out_dir, "catalog_sound.json")))

            # 场景 B: 此前缺少 file.json，后续同一 catalog_hash 下补齐 file.json 时仍能自动检测到并补写 catalog_alpha_file_hash.json
            fj_path = os.path.join(addr_dir, "file.json")
            with open(fj_path, "wb") as f:
                f.write(json.dumps({"version": "20261202213558", "bundles": []}).encode("utf-8"))
            changed_fj_check, _ = soh._sync_addressables(server_cfg, trace_info, {}, check_only=True, force=False)
            self.assertTrue(changed_fj_check, "补齐 file.json 后 check_only 应检测到缺失 catalog_alpha_file_hash.json")
            changed2, info2 = soh._sync_addressables(server_cfg, trace_info, {}, check_only=False, force=False)
            self.assertTrue(changed2)
            self.assertEqual(info2["version"], "20261202213817")
            self.assertEqual(server_cfg["cdn"]["version"], "20261202213817")
            self.assertTrue(os.path.isfile(os.path.join(cdn_root, "StandaloneWindows64", "SD", "20261202213817", "catalog_alpha_file_hash.json")))

            # 场景 C: sync_gamedata=False 时不应覆盖 private/Data/t，但应正常同步 com.unity.addressables
            off_dt = os.path.join(off_state, "Data", "t")
            pri_dt = os.path.join(priv_state, "Data", "t")
            os.makedirs(off_dt, exist_ok=True)
            os.makedirs(pri_dt, exist_ok=True)
            with open(os.path.join(off_dt, "NEW_DB"), "wb") as f:
                f.write(b"new-db")
            with open(os.path.join(pri_dt, "OLD_DB"), "wb") as f:
                f.write(b"old-db")
            cs_changed, cs_info = soh._sync_private_client_state(
                server_cfg,
                {"version": "20261209135352"},
                {"version": "20261202213817", "catalog_hash": "11223344556677889900aabbccddeeff"},
                {"client_state_gd_ver": "20261207170945"},
                check_only=False,
                force=False,
                force_cache=False,
                sync_gamedata=False,
            )
            self.assertTrue(cs_changed)
            self.assertEqual(cs_info["gd_ver"], "20261207170945")
            self.assertTrue(os.path.isfile(os.path.join(pri_dt, "OLD_DB")))
            self.assertFalse(os.path.isfile(os.path.join(pri_dt, "NEW_DB")))
            self.assertTrue(os.path.isfile(os.path.join(priv_state, "com.unity.addressables", "catalog_alpha.hash")))

    def test_ps1_scripts_have_utf8_bom_utf8_flag_and_valid_syntax(self):
        ps = shutil.which("powershell.exe") or shutil.which("pwsh.exe") or shutil.which("pwsh")
        self.assertIsNotNone(ps, "未找到 PowerShell 可执行文件")
        for rel, must_contain in (
            (os.path.join("server", "server_ctrl.ps1"), "-X utf8"),
            (os.path.join("client", "switch_private.ps1"), "-X utf8"),
        ):
            full = os.path.join(ROOT_DIR, rel)
            with open(full, "rb") as f:
                raw = f.read()
            self.assertTrue(raw.startswith(b"\xef\xbb\xbf"), f"{rel} 缺少 UTF-8 BOM")
            txt = raw[3:].decode("utf-8")
            self.assertIn(must_contain, txt, f"{rel} 缺少 {must_contain}")
            cmd = [
                ps, "-NoProfile", "-Command",
                f"$e=$null; [void][System.Management.Automation.Language.Parser]::ParseFile('{full}', [ref]$null, [ref]$e); if($e -and $e.Count -gt 0){{ exit 1 }}",
            ]
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
            self.assertEqual(res.returncode, 0, f"{rel} PowerShell 语法校验失败: {res.stderr}")

    def test_cross_drive_addressables_skips_bundle_copy_and_sounddata_hardlinks(self):
        import errno

        fake_root = os.path.join(self.tmp, "xdrive_ws")
        off_state = os.path.join(fake_root, "client", "state", "official")
        priv_state = os.path.join(fake_root, "client", "state", "private")
        cdn_root = os.path.join(fake_root, "cdn")
        gd_root = os.path.join(fake_root, "gd")
        off_cache = os.path.join(fake_root, "Gamfs_BrownDust II")
        addr_dir = os.path.join(off_state, "com.unity.addressables")
        os.makedirs(addr_dir, exist_ok=True)
        os.makedirs(priv_state, exist_ok=True)
        os.makedirs(cdn_root, exist_ok=True)
        os.makedirs(gd_root, exist_ok=True)

        with open(os.path.join(addr_dir, "catalog_alpha.hash"), "wb") as f:
            f.write(b"aabbccddeeff00112233445566778899")
        with open(os.path.join(addr_dir, "catalog_alpha.json"), "wb") as f:
            f.write(b'{"mock":"catalog"}')
        bundle_src = os.path.join(off_cache, "b001", "h001", "__data")
        os.makedirs(os.path.dirname(bundle_src), exist_ok=True)
        with open(bundle_src, "wb") as f:
            f.write(b"BIG-BUNDLE-BYTES")
        fj_doc = {
            "version": "20261202213817",
            "bundles": [
                {"bundleName": "b001", "hash": "h001", "readableName": "common/big_test", "size": 16}
            ],
        }
        with open(os.path.join(addr_dir, "file.json"), "wb") as f:
            f.write(json.dumps(fj_doc).encode("utf-8"))

        # SoundData 文件（测试同盘同步走硬链而非独立拷贝）
        sd_src = os.path.join(off_state, "SoundData", "Windows", "voice.pck")
        os.makedirs(os.path.dirname(sd_src), exist_ok=True)
        with open(sd_src, "wb") as f:
            f.write(b"SOUND-PCK-001")

        server_cfg = {
            "cdn": {
                "version": "20261202213817",
                "version_sd": "20261202213817",
                "resolution": "HD",
                "mirror_version": "20261202213817",
            }
        }
        trace_info = {"client_version": "", "bundle_version": "", "gamedata_version": "", "session": ""}

        # 仅在目标为 .bundle 时模拟跨盘 EXDEV，其余硬链保持真实执行
        real_link = os.link

        def _mock_exdev_for_bundle(src, dst, *args, **kwargs):
            if str(dst).lower().endswith(".bundle"):
                raise OSError(errno.EXDEV, "Invalid cross-device link")
            return real_link(src, dst, *args, **kwargs)

        with mock.patch.object(soh, "ROOT_DIR", fake_root), \
             mock.patch.object(soh, "OFFICIAL_STATE", off_state), \
             mock.patch.object(soh, "PRIVATE_STATE", priv_state), \
             mock.patch.object(soh, "CDN_ROOT", cdn_root), \
             mock.patch.object(soh, "OFFICIAL_BUNDLE_CACHE", off_cache), \
             mock.patch.object(soh, "GAME_DIR", os.path.join(fake_root, "game")), \
             mock.patch.object(soh, "LL_GAME_DIR", os.path.join(fake_root, "nonexistent_ll")), \
             mock.patch.object(soh, "_read_official_playerprefs_bundle_info", return_value=("HD", "")), \
             mock.patch("os.link", side_effect=_mock_exdev_for_bundle):
            changed, _ = soh._sync_addressables(server_cfg, trace_info, {}, check_only=False, force=False)
            self.assertTrue(changed)
            bundle_dst = os.path.join(cdn_root, "StandaloneWindows64", "HD", "20261202213817", "common", "big_test.bundle")
            self.assertFalse(os.path.exists(bundle_dst), "跨盘时不得将 16GB .bundle 复制进 server/cdn")
            self.assertTrue(os.path.isfile(os.path.join(cdn_root, "StandaloneWindows64", "HD", "20261202213817", "catalog_alpha.hash")))
            self.assertTrue(os.path.isfile(os.path.join(cdn_root, "StandaloneWindows64", "HD", "20261202213817", "catalog_alpha_file_hash.json")))

            # 验证 _sync_sounddata 在同盘时创建同一 inode 硬链，并且二次 check 无需重复同步
            sd_changed, sd_cnt = soh._sync_sounddata(check_only=False, force=False)
            self.assertTrue(sd_changed)
            self.assertEqual(sd_cnt, 1)
            sd_dst = os.path.join(priv_state, "SoundData", "Windows", "voice.pck")
            self.assertTrue(os.path.isfile(sd_dst))
            self.assertTrue(os.path.samefile(sd_src, sd_dst), "SoundData 同盘必须走硬链以省空间")
            sd_changed2, _ = soh._sync_sounddata(check_only=True, force=False)
            self.assertFalse(sd_changed2)

        # 验证 server/app.py 在未复制 .bundle 到 server/cdn 时，依然可以通过 fallback=cache 读取官方缓存
        fake_cfg = _FakeConfig(cdn_root, gd_root)
        fake_home = os.path.join(self.tmp, "xdrive_home")
        os.makedirs(fake_home, exist_ok=True)
        with mock.patch.object(app_mod, "config", fake_cfg), \
             mock.patch.object(app_mod, "_REPO_ROOT", fake_root), \
             mock.patch.dict(os.environ, {"USERPROFILE": fake_home, "BD2_GAME_DIR": "", "BD2_CACHE_DIR": off_cache}, clear=False):
            app_mod.Handler._bundle_cache_index_sig = None
            app_mod.Handler._bundle_cache_index_map = {}
            p_b, _, tag_b = app_mod.Handler._resolve_cdn_static("ServerData/StandaloneWindows64/HD/20261202213817/common/big_test.bundle")
            self.assertEqual(os.path.realpath(p_b), os.path.realpath(bundle_src))
            self.assertEqual(tag_b, "fallback=cache")

    def test_streaming_assets_catalog_hash_fallback_stale_guard_and_double_slash(self):
        import time

        fake_root = os.path.join(self.tmp, "sa_ws")
        cdn_root = os.path.join(fake_root, "empty_cdn")
        gd_root = os.path.join(fake_root, "empty_gd")
        off_state = os.path.join(fake_root, "client", "state", "official")
        priv_state = os.path.join(fake_root, "client", "state", "private")
        game_dir = os.path.join(self.tmp, "mock_game")
        sa_cat = os.path.join(game_dir, "BrownDust II_Data", "StreamingAssets", "aa", "catalog.json")
        fake_home = os.path.join(self.tmp, "sa_home")
        os.makedirs(cdn_root, exist_ok=True)
        os.makedirs(gd_root, exist_ok=True)
        os.makedirs(off_state, exist_ok=True)
        os.makedirs(priv_state, exist_ok=True)
        os.makedirs(os.path.dirname(sa_cat), exist_ok=True)
        os.makedirs(fake_home, exist_ok=True)

        sa_hash = b"5487f50e041d12f8d344e7439e5621cf"
        sa_payload = b'{"m_LocatorId":"AddressablesMainContentCatalog","m_BuildResultHash":"5487f50e041d12f8d344e7439e5621cf","pad":"' + (b"x" * 200) + b'"}'
        with open(sa_cat, "wb") as f:
            f.write(sa_payload)

        fake_cfg = _FakeConfig(cdn_root, gd_root, mirror_ver="20261218115003", version="20261218115003")
        with mock.patch.object(app_mod, "config", fake_cfg), \
             mock.patch.object(app_mod, "_REPO_ROOT", fake_root), \
             mock.patch.dict(os.environ, {"USERPROFILE": fake_home, "BD2_GAME_DIR": game_dir, "BD2_CACHE_DIR": ""}, clear=False):
            app_mod.Handler._sa_catalog_hash_sig = None
            app_mod.Handler._sa_catalog_hash_bytes = None

            # 1) 空 CDN + 空 client/state -> 回退 StreamingAssets catalog_alpha.hash 与 catalog_alpha.json
            p_h, b_h, tag_h = app_mod.Handler._resolve_cdn_static("ServerData/StandaloneWindows64/HD/20261218115003/catalog_alpha.hash")
            self.assertIsNone(p_h)
            self.assertEqual(b_h, sa_hash)
            self.assertEqual(tag_h, "fallback=streamingassets")

            p_c, _, tag_c = app_mod.Handler._resolve_cdn_static("ServerData/StandaloneWindows64/HD/20261218115003/catalog_alpha.json")
            self.assertEqual(os.path.realpath(p_c), os.path.realpath(sa_cat))
            self.assertEqual(tag_c, "fallback=streamingassets")

            # 2) 双斜杠 URL 归一化仍可命中
            p_h2, b_h2, tag_h2 = app_mod.Handler._resolve_cdn_static("ServerData//StandaloneWindows64/HD/20261218115003/catalog_alpha.hash")
            self.assertIsNone(p_h2)
            self.assertEqual(b_h2, sa_hash)
            self.assertEqual(tag_h2, "fallback=streamingassets")

            # 3) 陈旧 addr_dir（catalog_alpha.json 更小且早于 StreamingAssets 超过 2 天）应被跳过
            stale_addr = os.path.join(off_state, "com.unity.addressables")
            os.makedirs(stale_addr, exist_ok=True)
            stale_hash = os.path.join(stale_addr, "catalog_alpha.hash")
            stale_cat = os.path.join(stale_addr, "catalog_alpha.json")
            with open(stale_hash, "wb") as f:
                f.write(b"00000000000000000000000000000000")
            with open(stale_cat, "wb") as f:
                f.write(b'{"old":1}')
            old_ts = time.time() - 86400 * 3
            os.utime(stale_cat, (old_ts, old_ts))
            os.utime(stale_hash, (old_ts, old_ts))

            _, b_h3, tag_h3 = app_mod.Handler._resolve_cdn_static("ServerData/StandaloneWindows64/HD/20261218115003/catalog_alpha.hash")
            self.assertEqual(b_h3, sa_hash)
            self.assertEqual(tag_h3, "fallback=streamingassets")
            p_c3, _, tag_c3 = app_mod.Handler._resolve_cdn_static("ServerData/StandaloneWindows64/HD/20261218115003/catalog_alpha.json")
            self.assertEqual(os.path.realpath(p_c3), os.path.realpath(sa_cat))
            self.assertEqual(tag_c3, "fallback=streamingassets")

        # 4) sync_official_hotfix._sync_addressables 在缺少 official catalog_alpha.hash 时应从 StreamingAssets 初始化 HD/SD
        empty_off = os.path.join(self.tmp, "empty_off_sync")
        os.makedirs(empty_off, exist_ok=True)
        sync_cdn = os.path.join(self.tmp, "sa_sync_cdn")
        os.makedirs(sync_cdn, exist_ok=True)
        srv_cfg = {
            "cdn": {
                "version": "20261218115003",
                "version_sd": "20261218115003",
                "resolution": "HD",
                "mirror_version": "20261218115003",
            }
        }
        trace_info = {"client_version": "", "bundle_version": "", "gamedata_version": "", "session": ""}
        with mock.patch.object(soh, "ROOT_DIR", fake_root), \
             mock.patch.object(soh, "OFFICIAL_STATE", empty_off), \
             mock.patch.object(soh, "PRIVATE_STATE", priv_state), \
             mock.patch.object(soh, "CDN_ROOT", sync_cdn), \
             mock.patch.object(soh, "GAME_DIR", game_dir), \
             mock.patch.object(soh, "LL_GAME_DIR", os.path.join(fake_root, "nonexistent_ll")), \
             mock.patch.object(soh, "_read_official_playerprefs_bundle_info", return_value=("HD", "")):
            changed, info = soh._sync_addressables(srv_cfg, trace_info, {}, check_only=False, force=False)
            self.assertTrue(changed)
            self.assertEqual(info["catalog_hash"], sa_hash.decode("ascii"))
            self.assertEqual(info["version"], "20261218115003")
            for res in ("HD", "SD"):
                out_dir = os.path.join(sync_cdn, "StandaloneWindows64", res, "20261218115003")
                with open(os.path.join(out_dir, "catalog_alpha.hash"), "rb") as f:
                    self.assertEqual(f.read().strip(), sa_hash)
                self.assertTrue(os.path.isfile(os.path.join(out_dir, "catalog_alpha.json")))
                self.assertTrue(os.path.isfile(os.path.join(out_dir, "catalog_sound.json")))

        # 5) DSH P1 回归：历史旧 CDN 不应遮挡新版 StreamingAssets；孤立旧 hash 不应与新版 JSON 混配
        stale_cdn_ver = os.path.join(cdn_root, "StandaloneWindows64", "HD", "20261202213817")
        os.makedirs(stale_cdn_ver, exist_ok=True)
        with open(os.path.join(stale_cdn_ver, "catalog_alpha.hash"), "wb") as f:
            f.write(b"11111111111111111111111111111111")
        with open(os.path.join(stale_cdn_ver, "catalog_alpha.json"), "wb") as f:
            f.write(b'{"old":1}')
        old_ts = time.time() - 86400 * 3
        os.utime(os.path.join(stale_cdn_ver, "catalog_alpha.hash"), (old_ts, old_ts))
        os.utime(os.path.join(stale_cdn_ver, "catalog_alpha.json"), (old_ts, old_ts))
        orphan_off = os.path.join(self.tmp, "orphan_off_state")
        orphan_addr = os.path.join(orphan_off, "com.unity.addressables")
        os.makedirs(orphan_addr, exist_ok=True)
        with open(os.path.join(orphan_addr, "catalog_alpha.hash"), "wb") as f:
            f.write(b"22222222222222222222222222222222")
        fake_root_orphan = os.path.join(self.tmp, "orphan_root")
        os.makedirs(os.path.join(fake_root_orphan, "client", "state", "official", "com.unity.addressables"), exist_ok=True)
        with open(os.path.join(fake_root_orphan, "client", "state", "official", "com.unity.addressables", "catalog_alpha.hash"), "wb") as f:
            f.write(b"22222222222222222222222222222222")
        with mock.patch.object(app_mod, "config", fake_cfg), \
             mock.patch.object(app_mod, "_REPO_ROOT", fake_root_orphan), \
             mock.patch.dict(os.environ, {"USERPROFILE": fake_home, "BD2_GAME_DIR": game_dir, "BD2_CACHE_DIR": ""}, clear=False):
            _, b_h4, tag_h4 = app_mod.Handler._resolve_cdn_static("ServerData/StandaloneWindows64/HD/20261218115003/catalog_alpha.hash")
            self.assertEqual(b_h4, sa_hash)
            self.assertEqual(tag_h4, "fallback=streamingassets")

        # 6) DSH P1 回归：StreamingAssets 二次同步不应触发 FileNotFoundError，且不得把新 CDN 版本戳降回旧值
        with mock.patch.object(soh, "ROOT_DIR", fake_root), \
             mock.patch.object(soh, "OFFICIAL_STATE", empty_off), \
             mock.patch.object(soh, "PRIVATE_STATE", priv_state), \
             mock.patch.object(soh, "CDN_ROOT", sync_cdn), \
             mock.patch.object(soh, "GAME_DIR", game_dir), \
             mock.patch.object(soh, "LL_GAME_DIR", os.path.join(fake_root, "nonexistent_ll")), \
             mock.patch.object(soh, "_read_official_playerprefs_bundle_info", return_value=("HD", "20261202213817")):
            old_cdn_hash = os.path.join(sync_cdn, "StandaloneWindows64", "HD", "20261218115003", "catalog_alpha.hash")
            with open(old_cdn_hash, "wb") as f:
                f.write(b"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa")
            srv_cfg2 = {
                "cdn": {
                    "version": "20261218115003",
                    "version_sd": "20261218115003",
                    "resolution": "HD",
                    "mirror_version": "20261218115003",
                }
            }
            changed2, info2 = soh._sync_addressables(srv_cfg2, {"client_version": "", "bundle_version": "20261202213817", "gamedata_version": "", "session": ""}, {}, check_only=False, force=False)
            self.assertTrue(changed2)
            self.assertEqual(info2["version"], "20261218115003")
            self.assertEqual(srv_cfg2["cdn"]["version"], "20261218115003")
            with open(old_cdn_hash, "rb") as f:
                self.assertEqual(f.read().strip(), sa_hash)

    def test_sync_gamedata_exports_stale_plain_tables_when_prev_hashes_empty_and_version_matches(self):
        import hashlib
        import time

        fake_root = os.path.join(self.tmp, "stale_gd_ws")
        off_state = os.path.join(fake_root, "client", "state", "official")
        src_t = os.path.join(off_state, "Data", "t")
        export_dir = os.path.join(fake_root, "analysis", "export")
        common_export = os.path.join(export_dir, "common")
        gd_out = os.path.join(fake_root, "server", "gamedata")
        os.makedirs(src_t, exist_ok=True)
        os.makedirs(common_export, exist_ok=True)
        os.makedirs(gd_out, exist_ok=True)

        common_sha1 = hashlib.sha1(b"common_v1").hexdigest().upper()
        src_common = os.path.join(src_t, common_sha1)
        with open(src_common, "wb") as f:
            f.write(b"MOCK-UPDATED-COMMON-DB")

        old_jsonl = os.path.join(common_export, "CostumeTable.jsonl")
        with open(old_jsonl, "w", encoding="utf-8") as f:
            f.write('{"Id": 1}\n')
        old_ts = time.time() - 3600
        os.utime(old_jsonl, (old_ts, old_ts))

        server_cfg = {"cdn": {"gamedata_version": "20261218133354"}}
        trace_info = {"client_version": "", "bundle_version": "", "gamedata_version": "20261218133354", "session": ""}

        with mock.patch.object(soh, "OFFICIAL_STATE", off_state), \
             mock.patch.object(soh, "ANALYSIS_EXPORT_DIR", export_dir), \
             mock.patch.object(soh, "GAMEDATA_OUT_DIR", gd_out):
            changed, info = soh._sync_gamedata(server_cfg, trace_info, {}, check_only=True, force=False)
        self.assertTrue(changed)
        self.assertGreaterEqual(int(info.get("changed_dbs") or 0), 1)

    def test_cdn_prefix_hash_fallback_resolves_drifted_bundle_and_blocks_collisions(self):
        fake_repo = os.path.join(self.tmp, "pfx_repo")
        cdn_root = os.path.join(self.tmp, "pfx_cdn")
        gd_root = os.path.join(self.tmp, "pfx_gd")
        addr_dir = os.path.join(fake_repo, "client", "state", "private", "com.unity.addressables")
        cache_root = os.path.join(fake_repo, "client", "state", "private", "BundleCache")
        os.makedirs(cdn_root, exist_ok=True)
        os.makedirs(gd_root, exist_ok=True)
        os.makedirs(addr_dir, exist_ok=True)

        target_data = os.path.join(cache_root, "9dfbe76a9a86aa5d462625b80ab97827", "e85b54823f46200fe09faa4c0ffe3f1d", "__data")
        dup1_data = os.path.join(cache_root, "dup1", "11111111111111111111111111111111", "__data")
        dup2_data = os.path.join(cache_root, "dup2", "22222222222222222222222222222222", "__data")
        for fp, payload in (
            (target_data, b"HOTFIX-CUTSCENE-4292"),
            (dup1_data, b"DUP1"),
            (dup2_data, b"DUP2"),
        ):
            os.makedirs(os.path.dirname(fp), exist_ok=True)
            with open(fp, "wb") as f:
                f.write(payload)

        fj_doc = {
            "version": "20261218114747",
            "bundles": [
                {
                    "bundleName": "9dfbe76a9a86aa5d462625b80ab97827",
                    "hash": "e85b54823f46200fe09faa4c0ffe3f1d",
                    "readableName": "common-cutscenes-character_assets_cutscenes/character/char004292/skeletondata/cutscene_char004292_e85b54823f46200fe09faa4c0ffe3f1d",
                    "size": 20,
                },
                {
                    "bundleName": "dup1",
                    "hash": "11111111111111111111111111111111",
                    "readableName": "common/collide_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
                    "size": 4,
                },
                {
                    "bundleName": "dup2",
                    "hash": "22222222222222222222222222222222",
                    "readableName": "common/collide_bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
                    "size": 4,
                },
            ],
        }
        with open(os.path.join(addr_dir, "file.json"), "w", encoding="utf-8") as f:
            json.dump(fj_doc, f)

        fake_home = os.path.join(self.tmp, "pfx_home")
        os.makedirs(fake_home, exist_ok=True)
        fake_cfg = _FakeConfig(cdn_root, gd_root, mirror_ver="20261218115003", version="20261218115003")

        with mock.patch.object(app_mod, "config", fake_cfg), \
             mock.patch.object(app_mod, "_REPO_ROOT", fake_repo), \
             mock.patch.dict(os.environ, {"USERPROFILE": fake_home, "BD2_GAME_DIR": "", "BD2_CACHE_DIR": ""}, clear=False):
            app_mod.Handler._bundle_cache_index_sig = None
            app_mod.Handler._bundle_cache_index_map = {}
            app_mod.Handler._bundle_cache_prefix_map = {}

            # 1) 旧 StreamingAssets hash 精确请求未命中，应唯一前缀命中新版 __data
            p_hit, _, tag = app_mod.Handler._resolve_cdn_static(
                "ServerData/StandaloneWindows64/HD/20261218115003/common-cutscenes-character_assets_cutscenes/character/char004292/skeletondata/cutscene_char004292_9c34f0ee5999bf0d805d3699fe51f7cb.bundle"
            )
            self.assertEqual(os.path.realpath(p_hit), os.path.realpath(target_data))
            self.assertEqual(tag, "fallback=cache_prefix")

            # 2) 同前缀存在多个不同 bundle 时必须拒绝模糊匹配
            p_col, _, _ = app_mod.Handler._resolve_cdn_static(
                "ServerData/StandaloneWindows64/HD/20261218115003/common/collide_cccccccccccccccccccccccccccccccc.bundle"
            )
            self.assertIsNone(p_col)

    def test_cdn_streaming_stub_does_not_shadow_real_hotfix_addr_catalog(self):
        fake_repo = os.path.join(self.tmp, "stub_repo")
        cdn_root = os.path.join(self.tmp, "stub_cdn")
        gd_root = os.path.join(self.tmp, "stub_gd")
        game_dir = os.path.join(self.tmp, "stub_game")
        fake_home = os.path.join(self.tmp, "stub_home")
        sa_cat = os.path.join(game_dir, "BrownDust II_Data", "StreamingAssets", "aa", "catalog.json")
        cdn_ver_dir = os.path.join(cdn_root, "StandaloneWindows64", "HD", "20261218115003")
        priv_addr = os.path.join(fake_repo, "client", "state", "private", "com.unity.addressables")
        for d in (cdn_ver_dir, gd_root, os.path.dirname(sa_cat), priv_addr, fake_home):
            os.makedirs(d, exist_ok=True)

        sa_hash = b"5487f50e041d12f8d344e7439e5621cf"
        sa_body = b'{"m_BuildResultHash":"5487f50e041d12f8d344e7439e5621cf","src":"sa"}'
        with open(sa_cat, "wb") as f:
            f.write(sa_body)
        # server/cdn 中是 StreamingAssets 兜底桩（即使同时带了 catalog_alpha_file_hash.json，只要 hash == sa_hash 也应视为兜底桩）
        with open(os.path.join(cdn_ver_dir, "catalog_alpha.hash"), "wb") as f:
            f.write(sa_hash)
        with open(os.path.join(cdn_ver_dir, "catalog_alpha.json"), "wb") as f:
            f.write(sa_body)
        with open(os.path.join(cdn_ver_dir, "catalog_alpha_file_hash.json"), "wb") as f:
            f.write(b'{"version":"20261218114747","bundles":[]}')

        # private/com.unity.addressables 中有真实热更目录
        real_hash = b"b316c1e6ae5a20a97213eb67686cd122"
        real_cat = os.path.join(priv_addr, "catalog_alpha.json")
        real_hash_file = os.path.join(priv_addr, "catalog_alpha.hash")
        with open(real_hash_file, "wb") as f:
            f.write(real_hash)
        with open(real_cat, "wb") as f:
            f.write(b'{"m_BuildResultHash":"0f5248f5f4a6d6e1dec35e98cb5f0f22","src":"hotfix"}')
        with open(os.path.join(priv_addr, "file.json"), "wb") as f:
            f.write(b'{"version":"20261218114747","bundles":[]}')

        fake_cfg = _FakeConfig(cdn_root, gd_root, mirror_ver="20261218115003", version="20261218115003")
        with mock.patch.object(app_mod, "config", fake_cfg), \
             mock.patch.object(app_mod, "_REPO_ROOT", fake_repo), \
             mock.patch.dict(os.environ, {"USERPROFILE": fake_home, "BD2_GAME_DIR": game_dir, "BD2_CACHE_DIR": ""}, clear=False):
            app_mod.Handler._sa_catalog_hash_sig = None
            app_mod.Handler._sa_catalog_hash_bytes = None

            p_h, _, tag_h = app_mod.Handler._resolve_cdn_static("ServerData/StandaloneWindows64/HD/20261218115003/catalog_alpha.hash")
            p_c, _, tag_c = app_mod.Handler._resolve_cdn_static("ServerData/StandaloneWindows64/HD/20261218115003/catalog_alpha.json")
            self.assertEqual(os.path.realpath(p_h), os.path.realpath(real_hash_file))
            self.assertEqual(tag_h, "fallback=addr")
            self.assertEqual(os.path.realpath(p_c), os.path.realpath(real_cat))
            self.assertEqual(tag_c, "fallback=addr")

    def test_sync_addressables_falls_back_to_private_real_hotfix_over_streaming_assets(self):
        fake_root = os.path.join(self.tmp, "priv_src_ws")
        off_state = os.path.join(fake_root, "client", "state", "official")
        priv_state = os.path.join(fake_root, "client", "state", "private")
        priv_addr = os.path.join(priv_state, "com.unity.addressables")
        cdn_root = os.path.join(fake_root, "cdn")
        game_dir = os.path.join(fake_root, "game")
        sa_cat = os.path.join(game_dir, "BrownDust II_Data", "StreamingAssets", "aa", "catalog.json")
        for d in (off_state, priv_addr, cdn_root, os.path.dirname(sa_cat)):
            os.makedirs(d, exist_ok=True)

        with open(sa_cat, "wb") as f:
            f.write(b'{"m_BuildResultHash":"5487f50e041d12f8d344e7439e5621cf","src":"sa"}')
        real_hash = "b316c1e6ae5a20a97213eb67686cd122"
        with open(os.path.join(priv_addr, "catalog_alpha.hash"), "w", encoding="utf-8") as f:
            f.write(real_hash)
        with open(os.path.join(priv_addr, "catalog_alpha.json"), "wb") as f:
            f.write(b'{"m_BuildResultHash":"0f5248f5f4a6d6e1dec35e98cb5f0f22","src":"hotfix"}')
        with open(os.path.join(priv_addr, "file.json"), "w", encoding="utf-8") as f:
            json.dump({"version": "20261218114747", "bundles": []}, f)

        # 同时验证：官服出现更新的热更目录（无 file.json）时，不应被较旧的私服完整目录压过
        import time as _t
        off_addr = os.path.join(off_state, "com.unity.addressables")
        os.makedirs(off_addr, exist_ok=True)
        newer_hash = "cccccccccccccccccccccccccccccccc"
        with open(os.path.join(off_addr, "catalog_alpha.hash"), "w", encoding="utf-8") as f:
            f.write(newer_hash)
        off_cat = os.path.join(off_addr, "catalog_alpha.json")
        with open(off_cat, "wb") as f:
            f.write(b'{"m_BuildResultHash":"ffffffffffffffffffffffffffffffff","src":"newer_official"}')
        old_ts = _t.time() - 3600
        os.utime(os.path.join(priv_addr, "catalog_alpha.json"), (old_ts, old_ts))
        with mock.patch.object(soh, "OFFICIAL_STATE", off_state), \
             mock.patch.object(soh, "PRIVATE_STATE", priv_state), \
             mock.patch.object(soh, "LL_GAME_DIR", os.path.join(fake_root, "nonexistent_ll")):
            sel_dir, sel_fj, is_fb = soh._select_addressables_source(sa_cat)
            self.assertFalse(is_fb)
            self.assertEqual(os.path.realpath(sel_dir), os.path.realpath(off_addr))
            self.assertEqual(sel_fj, "")
        shutil.rmtree(off_addr)

        srv_cfg = {
            "cdn": {
                "version": "20261218115003",
                "version_sd": "20261218115003",
                "resolution": "HD",
                "mirror_version": "20261218115003",
            }
        }
        trace_info = {"client_version": "", "bundle_version": "", "gamedata_version": "", "session": ""}
        with mock.patch.object(soh, "ROOT_DIR", fake_root), \
             mock.patch.object(soh, "OFFICIAL_STATE", off_state), \
             mock.patch.object(soh, "PRIVATE_STATE", priv_state), \
             mock.patch.object(soh, "CDN_ROOT", cdn_root), \
             mock.patch.object(soh, "GAME_DIR", game_dir), \
             mock.patch.object(soh, "LL_GAME_DIR", os.path.join(fake_root, "nonexistent_ll")), \
             mock.patch.object(soh, "_read_official_playerprefs_bundle_info", return_value=("HD", "")):
            changed, info = soh._sync_addressables(srv_cfg, trace_info, {}, check_only=False, force=False)
            self.assertTrue(changed)
            self.assertEqual(info["catalog_hash"], real_hash)
            self.assertEqual(os.path.realpath(info["addr_src_dir"]), os.path.realpath(priv_addr))
            out_dir = os.path.join(cdn_root, "StandaloneWindows64", "HD", "20261218115003")
            with open(os.path.join(out_dir, "catalog_alpha.hash"), "r", encoding="utf-8") as f:
                self.assertEqual(f.read().strip(), real_hash)
            self.assertTrue(os.path.isfile(os.path.join(out_dir, "catalog_alpha_file_hash.json")))

    def test_sync_bundle_cache_resyncs_when_official_cache_grows_under_same_catalog_hash(self):
        fake_root = os.path.join(self.tmp, "grow_ws")
        off_state = os.path.join(fake_root, "client", "state", "official")
        priv_state = os.path.join(fake_root, "client", "state", "private")
        off_addr = os.path.join(off_state, "com.unity.addressables")
        off_cache = os.path.join(fake_root, "Gamfs_BrownDust II")
        priv_cache = os.path.join(priv_state, "BundleCache")
        cdn_root = os.path.join(fake_root, "cdn")
        for d in (off_addr, off_cache, priv_cache, cdn_root):
            os.makedirs(d, exist_ok=True)

        cat_hash = "b316c1e6ae5a20a97213eb67686cd122"
        fj_doc = {
            "version": "20261218114747",
            "bundles": [
                {"bundleName": "b999", "hash": "h999", "readableName": "common/pack_new", "size": 8}
            ],
        }
        with open(os.path.join(off_addr, "file.json"), "w", encoding="utf-8") as f:
            json.dump(fj_doc, f)

        cdn_info = {"catalog_hash": cat_hash, "version": "20261218115003", "addr_src_dir": off_addr}
        with mock.patch.object(soh, "OFFICIAL_STATE", off_state), \
             mock.patch.object(soh, "PRIVATE_STATE", priv_state), \
             mock.patch.object(soh, "OFFICIAL_BUNDLE_CACHE", off_cache), \
             mock.patch.object(soh, "PRIVATE_BUNDLE_CACHE", priv_cache), \
             mock.patch.object(soh, "CDN_ROOT", cdn_root):
            # 官服「全部下载」补齐 bundle：先在已有 b999 目录内补齐新哈希 h999（顶层目录数不变，catalog_hash 不变）
            os.makedirs(os.path.join(off_cache, "b999"), exist_ok=True)
            ch1, info1 = soh._sync_private_bundle_cache(cdn_info, {}, check_only=False, force=False, force_cache=False)
            self.assertTrue(ch1)
            self.assertEqual(info1["missing"], 1)
            prev_state = {
                "bundle_cache_catalog_hash": info1["catalog_hash"],
                "bundle_cache_missing": info1["missing"],
                "official_cache_entries": info1["official_cache_entries"],
            }

            # 官服在已有 b999 目录内补齐 h999/__data（顶层目录数仍为 1，catalog_hash 不变）
            src_data = os.path.join(off_cache, "b999", "h999", "__data")
            os.makedirs(os.path.dirname(src_data), exist_ok=True)
            with open(src_data, "wb") as f:
                f.write(b"PACKDATA")

            # 第二次：即使 catalog_hash 相同，也应检测到官方缓存增长并硬链同步
            ch2, info2 = soh._sync_private_bundle_cache(cdn_info, prev_state, check_only=False, force=False, force_cache=False)
            self.assertTrue(ch2)
            self.assertEqual(info2["linked"], 1)
            self.assertEqual(info2["missing"], 0)
            dst_data = os.path.join(priv_cache, "b999", "h999", "__data")
            self.assertTrue(os.path.isfile(dst_data))
            self.assertTrue(os.path.samefile(src_data, dst_data))


if __name__ == "__main__":
    unittest.main()
