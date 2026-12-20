"""阶段 5：架构边界、分层依赖、缓存/索引/日志治理与模块化兼容性测试。"""

import ast
import os
import sqlite3
import subprocess
import sys
import unittest

SERVER_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
ROOT_DIR = os.path.abspath(os.path.join(SERVER_DIR, ".."))
if SERVER_DIR not in sys.path:
    sys.path.insert(0, SERVER_DIR)

from tests.fixtures.sandbox import IsolatedServerEnv  # noqa: E402


class TestArchitectureBoundaries(unittest.TestCase):
    def test_no_domain_to_routes_or_dispatch_inversions(self):
        """P2-03: 禁止 domain 层反向依赖 routes 或 dispatch。"""
        domain_dir = os.path.join(SERVER_DIR, "domain")
        violations = []
        for root_p, _dirs, files in os.walk(domain_dir):
            for fn in files:
                if not fn.endswith(".py"):
                    continue
                fp = os.path.join(root_p, fn)
                with open(fp, "r", encoding="utf-8") as f:
                    tree = ast.parse(f.read(), filename=fp)
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        for alias in node.names:
                            top = alias.name.split(".")[0]
                            if top in ("routes", "dispatch"):
                                violations.append(f"{os.path.relpath(fp, SERVER_DIR)}:{node.lineno} import {alias.name}")
                    elif isinstance(node, ast.ImportFrom):
                        mod = node.module or ""
                        top = mod.split(".")[0]
                        if top in ("routes", "dispatch"):
                            violations.append(f"{os.path.relpath(fp, SERVER_DIR)}:{node.lineno} from {mod}")
        self.assertEqual(violations, [], f"发现域层反向依赖: {violations}")

    def test_domain_init_avoids_eager_circular_imports(self):
        """P2-02: import domain 不应在顶层急切加载全部子模块（使用 PEP 562 __getattr__ 惰性导出）。"""
        init_py = os.path.join(SERVER_DIR, "domain", "__init__.py")
        with open(init_py, "r", encoding="utf-8") as f:
            src = f.read()
        self.assertIn("def __getattr__", src, "domain/__init__.py 应使用 __getattr__ 按需加载子模块")

        code = "import sys; sys.path.insert(0, r'%s'); import domain; print('Loaded:', sorted(k for k in sys.modules if k.startswith('domain.')))" % SERVER_DIR
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
        self.assertIn("Loaded: []", r.stdout, f"仅 import domain 不应预加载子模块: {r.stdout}")

    def test_app_static_path_uses_commonpath_and_log_rotation(self):
        """P2-14 / P3: app.py 静态文件越界校验应使用 os.path.commonpath，且日志具备大小轮转上限。"""
        with open(os.path.join(SERVER_DIR, "app.py"), "r", encoding="utf-8") as f:
            src = f.read()
        self.assertIn("commonpath", src, "app.py _serve_static 应使用 os.path.commonpath 防目录穿越")
        self.assertIn("_append_rotating_log", src, "app.py 应为 cdn.log / Recorder 提供轮转保护")

    def test_packdata_and_starter_cache_jsonl(self):
        """P2-05: packdata 与 starter 读取静态配表必须带内存缓存。"""
        with open(os.path.join(SERVER_DIR, "packdata.py"), "r", encoding="utf-8") as f:
            p_src = f.read()
        with open(os.path.join(SERVER_DIR, "starter.py"), "r", encoding="utf-8") as f:
            s_src = f.read()
        self.assertTrue("lru_cache" in p_src or "_CACHE" in p_src, "packdata.py 应缓存静态表读取")
        self.assertTrue("lru_cache" in s_src or "_CACHE" in s_src, "starter.py 应缓存初始角色/服装表读取")

    def test_schema_version_and_secondary_indexes(self):
        """P2-12 / P2-13: 新库及升级库必须含 schema_meta 版本号与核心高频二级索引。"""
        with IsolatedServerEnv("arch-schema") as env:
            env.seed_fresh_account()
            conn = sqlite3.connect(env.db_path)
            try:
                ver_row = conn.execute("SELECT value FROM schema_meta WHERE key='schema_version'").fetchone()
                self.assertIsNotNone(ver_row, "缺少 schema_meta.schema_version")
                self.assertGreaterEqual(int(ver_row[0]), 3)
                indexes = {
                    r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()
                }
            finally:
                conn.close()
            expected_idx = {
                "idx_char_acct_cid",
                "idx_costume_acct_cid",
                "idx_item_acct_type_id",
                "idx_equip_acct_use",
                "idx_mail_acct_open",
                "idx_mission_acct_gt",
                "idx_quest_acct_pack",
                "idx_field_obj_acct_pack",
                "idx_reward_log_acct_kind",
                "idx_guild_member_guild",
            }
            missing = sorted(expected_idx - indexes)
            self.assertEqual(missing, [], f"缺少二级索引: {missing}")

    def test_gamedata_and_economy_modular_exports_compat(self):
        """P2-06 / P2-07: gamedata 与 domain.economy 拆分为多文件包后必须保持公开 API 向后兼容。"""
        gd_dir = os.path.join(SERVER_DIR, "gamedata")
        gd_py = [fn for fn in os.listdir(gd_dir) if fn.endswith(".py") and fn != "__init__.py"]
        self.assertGreaterEqual(len(gd_py), 4, f"server/gamedata 应拆分为逻辑子模块: {gd_py}")

        econ_dir = os.path.join(SERVER_DIR, "domain", "economy")
        self.assertTrue(os.path.isdir(econ_dir), "server/domain/economy 应升级为分模块包")
        self.assertFalse(os.path.exists(os.path.join(SERVER_DIR, "domain", "economy.py")), "旧单体 economy.py 应移除")
        econ_py = [fn for fn in os.listdir(econ_dir) if fn.endswith(".py") and fn != "__init__.py"]
        self.assertGreaterEqual(len(econ_py), 4, f"server/domain/economy 应拆分为逻辑子模块: {econ_py}")

        import gamedata
        from domain import economy

        for attr in ("COMMON_TABLE_DIR", "char_row", "costume_row", "open_random_box", "product_row", "cash_product_row", "mission_section_reward_row"):
            self.assertTrue(hasattr(gamedata, attr), f"gamedata 缺少导出: {attr}")
        for attr in (
            "grant_rewards", "consume_currency", "grant_item_admin",
            "shop_buy", "shop_sell", "cash_shop_buy",
            "equip_making", "equip_upgrade", "equip_smelting", "equip_option_reroll_confirm", "item_storage_update",
        ):
            self.assertTrue(hasattr(economy, attr), f"domain.economy 缺少导出: {attr}")

    def test_admin_assets_and_launcher_src_and_release_packaging(self):
        """P2-08 / P2-09: admin_ui 拆分 CSS/JS、启动器拆分 launcher/src/*.cs、build_release 脚本同步更新。"""
        assets_dir = os.path.join(SERVER_DIR, "admin_assets")
        self.assertTrue(os.path.isfile(os.path.join(assets_dir, "admin.css")), "缺少 server/admin_assets/admin.css")
        self.assertTrue(os.path.isfile(os.path.join(assets_dir, "admin.js")), "缺少 server/admin_assets/admin.js")
        with open(os.path.join(SERVER_DIR, "admin_ui.html"), "r", encoding="utf-8") as f:
            ui_html = f.read()
        self.assertIn("/admin/assets/admin.css", ui_html)
        self.assertIn("/admin/assets/admin.js", ui_html)
        self.assertLess(len(ui_html), 70000, "提取 CSS/JS 后 admin_ui.html 应保持纯结构体积精简")

        src_dir = os.path.join(ROOT_DIR, "launcher", "src")
        self.assertTrue(os.path.isdir(src_dir), "缺少 launcher/src 目录")
        cs_files = [fn for fn in os.listdir(src_dir) if fn.endswith(".cs")]
        self.assertGreaterEqual(len(cs_files), 4, f"launcher/src 应包含拆分后的 C# 模块: {cs_files}")

        with open(os.path.join(ROOT_DIR, "launcher", "build_release.ps1"), "r", encoding="utf-8") as f:
            rel_ps = f.read()
        self.assertIn("'admin_assets'", rel_ps, "build_release.ps1 必须打包 server/admin_assets")
        self.assertIn("gamedata", rel_ps)
        self.assertIn("*.py", rel_ps, "build_release.ps1 应打包 server/gamedata/*.py 全部子模块")


if __name__ == "__main__":
    unittest.main()
