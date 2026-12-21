# -*- coding: utf-8 -*-
"""Issue #10 综合单元测试：全品类拥有状态/筛选、2.41.13 版本识别、卡池名称/StepUp 拦截/横幅图标记。"""
from __future__ import annotations

import http.cookiejar
import json
import os
import threading
import time
import urllib.request
from http.server import ThreadingHTTPServer
from unittest import mock

from tests.fixtures.sandbox import IsolatedTestCase


class TestIssue10Fixes(IsolatedTestCase):
    def setUp(self):
        super().setUp()
        self.slot = self.env.seed_fresh_account("Issue10测试")
        self.aid = int(self.slot["id"])

    def test_gacha_catalog_names_stepup_excluded_and_banner_art_flag(self):
        import gamedata

        cat = gamedata.gacha_catalog()
        by_id = {int(r["GroupId"]): r for r in cat}

        # 无名特殊池现应解析 NameTextTable 中文名
        for gid in (1009, 1021, 30012, 30013):
            self.assertIn(gid, by_id, f"缺少普通/特殊卡池 {gid}")
            title = str(by_id[gid]["Title"])
            self.assertNotIn("卡池 #", title, f"Group {gid} 仍未解析真实名称: {title}")

        # Step-Up 子阶段（GachaSubType == 4）全部排除
        for bad_gid in (20134, 20135, 20136):
            self.assertNotIn(bad_gid, by_id, f"StepUp 子阶段 {bad_gid} 不应进入普通卡池目录")
        self.assertFalse(any(int(r.get("GachaSubType") or 0) == 4 for r in cat))

        # 横幅资源标记：189 奇迹紫罗兰正常，182 帕莱特·惊悚之梦为 dummy 占位图
        self.assertTrue(by_id[189]["HasBannerArt"])
        self.assertFalse(by_id[182]["HasBannerArt"])

    def test_live_ops_blocks_and_filters_stepup_banners(self):
        import live_ops

        with self.assertRaisesRegex(ValueError, "StepUp"):
            live_ops.upsert_gacha_banner({"GroupId": 20134, "duration_days": 30, "IsActive": True})

        now_ms = int(time.time() * 1000)
        raw = {
            "version": 1,
            "gacha": {
                "enabled": True,
                "schedules": [
                    {"GroupId": 216, "StartTime": now_ms - 1000, "EndTime": now_ms + 86400_000, "IsActive": True},
                    {"GroupId": 20134, "StartTime": now_ms - 1000, "EndTime": now_ms + 86400_000, "IsActive": True},
                ],
            },
        }
        with open(self.env.live_ops_path, "w", encoding="utf-8") as f:
            json.dump(raw, f)
        live_ops.reload()
        active_ids = [int(b["GroupId"]) for b in live_ops.active_gacha_schedules(now_ms)]
        self.assertIn(216, active_ids)
        self.assertNotIn(20134, active_ids)

    def test_auth_maintenance_info_prefers_manifest_client_version(self):
        from config import config
        from routes import auth as auth_route

        orig_get = config.get

        def fake_get(key, default=None):
            if key == "market.client_version":
                return "2.40.16"
            return orig_get(key, default)

        with mock.patch.object(config, "get", side_effect=fake_get):
            self.assertEqual(auth_route._effective_client_version(), "2.41.13")

    def test_admin_mail_catalog_owned_flags_for_cosmetic_equip_and_other(self):
        import admin
        from domain import auth_accounts, side_life
        from store import repo
        from store.repos import account_repo, economy_repo
        from store.uow import UnitOfWork

        now_ms = int(time.time() * 1000)
        with UnitOfWork(self.aid):
            # 1) 至臻皮肤（section prestige:skins）
            repo.save_section(self.aid, "prestige:skins", {
                "296": {"CostumeId": 206, "CostumeDesignId": 296, "IsSet": False},
            })
            # 2) 小屋奖杯（section myroom:trophies）
            repo.save_section(self.aid, "myroom:trophies", {
                "1": {"Id": 1, "InvenIndex": 1, "ContentsType": 0, "Season": 0, "UseCount": 0},
            })
            # 3) 大厅背景（Type=25, Id=1）
            economy_repo.add_item(self.aid, 25, 1, 1, next_inven_fn=lambda: account_repo.next_inven_index(self.aid))
            # 4) 装备（Id=10010, 2 件）
            for _ in range(2):
                economy_repo.upsert_equip(self.aid, {
                    "InvenIndex": account_repo.next_inven_index(self.aid),
                    "BaseInfo": {"Id": 10010, "Level": 1},
                })
            # 5) 票券（Type=19，未过期 Id=11 与已过期 Id=12）
            economy_repo.upsert_content_ticket(
                self.aid, 11, now_ms + 86400_000,
                next_inven_fn=lambda: account_repo.next_inven_index(self.aid),
            )
            economy_repo.upsert_content_ticket(
                self.aid, 12, now_ms - 86400_000,
                next_inven_fn=lambda: account_repo.next_inven_index(self.aid),
            )
            # 6) 生活魔力神器（Type=74）
            la = side_life._la_state(self.aid)
            la["collection_ids"] = [111]
            repo.save_section(self.aid, side_life.SEC_LIFE_ACTION, la)

        auth_accounts.ensure_default_admin()
        cj = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(cj))
        with ThreadingHTTPServer(("127.0.0.1", 0), admin.Handler) as srv:
            th = threading.Thread(target=srv.serve_forever, daemon=True)
            th.start()
            base = f"http://127.0.0.1:{srv.server_port}"

            def get_json(path: str) -> dict:
                with opener.open(base + path, timeout=10) as r:
                    return json.loads(r.read().decode("utf-8"))

            try:
                pw = admin.config.get("auth.default_admin_password", "admin123")
                req = urllib.request.Request(
                    base + "/auth/api/login",
                    data=json.dumps({"username": "admin", "password": pw}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                )
                with opener.open(req, timeout=10) as r:
                    self.assertEqual(r.status, 200)

                cos = get_json("/admin/mail/catalog?category=cosmetic")["items"]
                cos_map = {(int(x["Type"]), int(x["Id"])): x for x in cos}
                self.assertTrue(cos_map[(45, 296)]["owned"])
                self.assertTrue(cos_map[(28, 1)]["owned"])
                self.assertTrue(cos_map[(25, 1)]["owned"])
                unowned_cos = next(x for x in cos if not x["owned"])
                self.assertEqual(unowned_cos["owned_count"], 0)

                eqs = get_json("/admin/mail/catalog?category=equip")["items"]
                eq_map = {int(x["Id"]): x for x in eqs}
                self.assertTrue(eq_map[10010]["owned"])
                self.assertEqual(eq_map[10010]["owned_count"], 2)

                oth = get_json("/admin/mail/catalog?category=other")["items"]
                oth_map = {(int(x["Type"]), int(x["Id"])): x for x in oth}
                self.assertTrue(oth_map[(19, 11)]["owned"])
                self.assertFalse(oth_map[(19, 12)]["owned"])
                self.assertTrue(oth_map[(74, 111)]["owned"])
            finally:
                srv.shutdown()
                th.join(timeout=5)
