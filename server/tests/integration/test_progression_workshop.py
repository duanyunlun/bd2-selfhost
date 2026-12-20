# -*- coding: utf-8 -*-
"""满练度工坊：隔离存档中的领域操作、客户端投影和批量事务。"""
from __future__ import annotations

import json
import os
import sqlite3
import time
from collections import Counter
from contextlib import closing
from pathlib import Path
from unittest import mock

from tests.fixtures.sandbox import IsolatedTestCase


class TestProgressionWorkshop(IsolatedTestCase):
    def setUp(self):
        super().setUp()  # IsolatedServerEnv 必须早于服务端模块导入、建档及自动备份。
        import live_ops
        import store
        from domain import baseline, progression

        self.assertEqual(Path(store.DB_PATH), self.env.db_path)
        self.assertEqual(Path(live_ops.path()), self.env.live_ops_path)
        self.assertEqual(Path(baseline.backups_dir()), self.env.backups_dir)
        self.aid = int(self.env.seed_fresh_account("工坊测试")["id"])
        self.progression = progression

    def _dump(self):
        import store
        return list(store.get_conn().iterdump())

    def _single(self, name, **options):
        def apply():
            return self.progression.apply_progression(
                self.aid, single_module=name, single_options=options, auto_backup=False)

        first = apply()
        self.assertEqual(list(first["results"]), [name])
        self.assertIsNone(first["backup"])
        snapshot = self._dump()
        second = apply()
        self.assertEqual(self._dump(), snapshot, f"{name} 重复执行改变了数据库")
        self.assertEqual(second["status"], first["status"])
        return first

    def test_roster_permanent_chars_costumes_prestige_and_imprints(self):
        import gamedata
        import projectors
        from store import repo
        from store.repos import account_repo, roster_repo
        from store.uow import UnitOfWork

        aid = self.aid
        with UnitOfWork(aid):
            temp = roster_repo.upsert_char(aid, {
                "InvenIndex": account_repo.next_inven_index(aid), "Id": 10011, "Level": 2, "Exp": 9,
            })
            repo.save_section(aid, "prestige:skins", {"296": {
                "CostumeId": 206, "CostumeDesignId": 296, "IsSet": True, "TimeValue": 123,
            }})
        self.assertTrue(gamedata.is_temp_char(temp["Id"]))
        self._single("roster")
        self.assertEqual(roster_repo.get_char(aid, temp["InvenIndex"]), temp)
        chars = projectors.project_char_info(aid)["CharInfo"]
        self.assertEqual(len(chars), 88)
        self.assertEqual({gamedata.unique_char_id(ch["Id"]) for ch in chars},
                         {r["UniqueCharId"] for r in gamedata.playable_costumes()})
        awake = repo.get_section(aid, "roster:awake")
        self.assertEqual(len(awake), 88)
        costumes = {co["InvenIndex"]: co for co in projectors.project_costume_info(aid)["CostumeInfo"]}
        self.assertEqual(len(costumes), 194)
        self.assertEqual(sum(len(co["PotentialId"]) for co in costumes.values()), 3192)
        for co in costumes.values():
            self.assertEqual(co["Level"], 5)
            group = gamedata.costume_row(co["Id"]).get("CostumeNodeGroupId") or co["Id"]
            self.assertEqual(co["PotentialId"], gamedata.costume_node_ids(group))
        for ch in chars:
            cid = ch["Id"]
            uid = gamedata.unique_char_id(cid)
            self.assertFalse(gamedata.char_row(cid).get("NextCharId"))
            self.assertEqual(ch["Level"], gamedata.max_level_for_char(cid))
            self.assertEqual(ch["TalentLevel"], gamedata.char_max_talent_level(cid))
            self.assertEqual(ch["SolidarityReward"], 10)
            self.assertTrue(ch["IsAwake"] and awake[str(uid)]["IsAwake"])
            self.assertEqual(tuple(awake[str(uid)][f"ImprintSlot{i}Level"] for i in (1, 2, 3)),
                             gamedata.char_imprint_max_levels(uid))
            self.assertEqual(costumes[ch["UseCostume"]]["UseChar"], ch["InvenIndex"])
        skins = repo.get_section(aid, "prestige:skins")
        self.assertEqual(len(skins), 21)
        self.assertTrue(skins["296"]["IsSet"])
        self.assertEqual(skins["296"]["TimeValue"], 123)
        rows = gamedata.prestige_skin_rows()
        lobby = {r["LobbySettingItemId"] for r in rows if r.get("LobbySettingItemId")}
        self.assertEqual(len(lobby), 7)
        owned = {(it["Type"], it.get("Id")) for it in projectors.project_item_info(aid)["ItemInfo"] if it["Count"]}
        self.assertTrue({(45, r["Id"]) for r in rows} <= owned)
        self.assertTrue({(25, lid) for lid in lobby} <= owned)

    def test_currencies_safe_targets_and_legacy_cafeteria_migration(self):
        import projectors
        from domain import economy, side_life
        from store.repos import account_repo, economy_repo
        from store.uow import UnitOfWork

        aid = self.aid
        with UnitOfWork(aid):
            economy_repo.set_item_count(aid, 40, 0, 200_000)
            economy_repo.set_item_count(aid, 3, 0, 2_000_000)
        balances = self._single("currencies")["status"]["currencies"]
        self.assertEqual(len(balances), 35)
        self.assertTrue(all(9999 <= v < 2**31 for v in balances.values()))
        profile = account_repo.get_profile(aid)
        user = projectors.project_login_user(aid)["UserInfo"]
        for kind, key, dto, target in ((3, "free_jewelry", "FreeJewelry", 2_000_000),
                                       (4, "gold", "Gold", 999_999_999)):
            self.assertEqual(profile[key], target)
            self.assertEqual(user[dto], target)
            self.assertEqual(economy_repo.item_count(aid, kind), target)
        self.assertEqual(user["CafeteriaCoin"], 200_000)
        self.assertEqual(profile["extra_user"]["CafeteriaCoin"], 200_000)
        self.assertEqual(side_life._life_state(aid)["coin"], 99_999)
        self.assertEqual(side_life._la_state(aid)["mana_crystal"], 99_999)
        profile_only = {2, 12, 20, 64, 73} | set(economy.EXTRA_USER_CURRENCY_FIELD)
        self.assertFalse(profile_only & {it["Type"] for it in economy_repo.list_items(aid)})
        self.assertFalse({3, 4, 40} & {it["Type"] for it in projectors.project_item_info(aid)["ItemInfo"]})

    def test_items_whitelist_and_optional_recipes_patterns(self):
        import gamedata
        import projectors
        from store.repos import economy_repo

        aid = self.aid
        def counts():
            return {(r["Type"], r.get("Id", 0)): r["Count"] for r in economy_repo.list_items(aid)}

        before = counts()
        self._single("items")
        after = counts()
        granted = {k for k, v in after.items() if v > before.get(k, 0)}
        self.assertEqual(len(granted), 86)
        for kind, iid in granted:
            self.assertNotIn(kind, {63, 19, 13, 9})
            self.assertIn(kind, {8, 14, 69})
            self.assertEqual(after[kind, iid], {14: 10, 69: 99}.get(kind, 9999))
            if kind == 8:
                self.assertNotEqual(iid, 602)
                sort = gamedata.resource_row(iid)["SortType"]
                self.assertIn(sort, {3, 4, 8, 9})
                if sort == 8:
                    self.assertFalse(2000 <= iid <= 6999)
                    self.assertTrue(iid >= 7000 or iid in {1, 2, 10, 16, 17, 1002, 1003, 1004})
                if sort == 9:
                    self.assertEqual(iid, 1000)
        self._single("items", core_materials=False, food_and_recipes=True, costume_patterns=True)
        recipes = projectors.project_recipe_info(aid)["RecipeId"]
        self.assertEqual(len(set(recipes)), 59)
        items = counts()
        self.assertTrue(all(items[7, iid] == 1 for iid in recipes))
        self.assertEqual(sum(gamedata.resource_row(iid).get("SortType") == 7
                             for kind, iid in items if kind == 8), 290)
        self.assertGreaterEqual(projectors.project_login_user(aid)["UserInfo"]["InvenSlot"], len(items) + 100)

    def test_equips_max_ranks_copies_and_slots(self):
        import gamedata
        import projectors
        from store.repos import economy_repo

        self._single("equips", regular_ur4_copies=5, regular_ur3=True)
        rows = projectors.project_equip_info(self.aid)["EquipInfo"]
        self.assertEqual(len(rows), 282)
        self.assertEqual(len(economy_repo.list_equips(self.aid)), 282)
        counts = Counter(row["BaseInfo"]["Id"] for row in rows)
        for group, ids in gamedata.progression_equip_catalog().items():
            self.assertTrue(all(counts[eid] == (3 if group == "regular_ur4" else 1) for eid in ids))
        for row in rows:
            base = row["BaseInfo"]
            self.assertEqual(base["Level"], 9)
            self.assertEqual(len(base["SubOption"]), 3)
            self.assertEqual(base["Rank"], [4, 4, 4])
            self.assertEqual(len(base["MainOption"]), len(gamedata.equip_row(base["Id"])["MainOptionGroupId"]))
            self.assertIsInstance(base["PrivateOption"], dict)
        user = projectors.project_login_user(self.aid)["UserInfo"]
        self.assertGreaterEqual(user["EquipSlot"], max(500, len(rows) + 100))
        self.assertGreaterEqual(user["EquipStorageSlot"], 200)

    def test_pictorial_union_counts_each_buff_once_without_granting_equips(self):
        import gamedata
        import projectors
        from domain import singleplayer_qol as qol
        from store import repo
        from store.repos import economy_repo

        aid = self.aid
        before = economy_repo.list_equips(aid)
        status = self._single("pictorial")["status"]["pictorial"]
        self.assertEqual(economy_repo.list_equips(aid), before)
        self.assertEqual(projectors.project_equip_info(aid)["EquipInfo"], before)
        self.assertEqual(status["fishing"], {"cur": 84, "total": 84})
        self.assertEqual(status["life"], {"cur": 45, "total": 45})
        stored = repo.get_section(aid, "pictorial:unlocked")
        self.assertEqual(len(stored), 9)
        expected = Counter()
        for group, rows in gamedata.pictorial_book_entries().items():
            self.assertEqual(set(map(int, stored[group])), {r["Id"] for r in rows})
            for row in rows:
                if group == "costume":
                    self.assertEqual(stored[group][str(row["Id"])], max(row["EnhanceValue"]))
                buffs = row.get("CollectionBuffId", 0)
                expected.update(b for b in (buffs if isinstance(buffs, list) else [buffs]) if b > 0)
        entries, ids = qol._pictorial_collect(aid)
        self.assertEqual(len(entries), 2084)
        self.assertEqual(Counter(ids), expected)
        stats = qol.pictorial_buff_stats(aid)
        self.assertTrue(stats)
        self.progression.apply_progression(aid, {"roster": True, "equips": {"regular_ur3": True},
                                                "items": {"food_and_recipes": True}}, auto_backup=False)
        self.assertEqual(qol._pictorial_collect(aid), (entries, ids))
        self.assertEqual(qol.pictorial_buff_stats(aid), stats)

    def test_cosmetics_independent_groups_and_trophy_indices(self):
        import projectors
        from store import repo
        from store.repos import economy_repo

        aid = self.aid
        self._single("cosmetics", titles=False, lobby=False, myroom=False, avatar=False)
        trophies = repo.get_section(aid, "myroom:trophies")
        self.assertEqual(len(trophies), 324)
        bag = {it["Id"]: it["InvenIndex"] for it in economy_repo.list_items(aid) if it["Type"] == 28}
        self.assertEqual(len(bag), 324)
        for tid, idx in bag.items():
            self.assertEqual(trophies[str(tid)], {"Id": tid, "InvenIndex": idx, "ContentsType": 0,
                                                  "Season": 0, "UseCount": 0})
        self.assertIsNone(repo.get_section(aid, "pictorial:unlocked"))
        self._single("cosmetics")
        items = projectors.project_item_info(aid)["ItemInfo"]
        self.assertFalse(any(it["Type"] in (47, 62) for it in items))
        result = self._single("cosmetics", idcards=True)["status"]["cosmetics"]
        for key, total in dict(titles=357, lobby=600, myroom=354, trophies=324, avatar=371, idcards=1963).items():
            self.assertEqual(result[key], {"cur": total, "total": total})
        import gamedata
        inter_lobby_ids = {
            int(r["Id"])
            for r in gamedata._load_jsonl(os.path.join(gamedata.COMMON_TABLE_DIR, "LobbySettingItemTable.jsonl"))
            if int(r.get("InteractionId") or 0) > 0
        }
        self.assertEqual(len(inter_lobby_ids), 24)
        owned_lobby_ids = {it["Id"] for it in economy_repo.list_items(aid) if it["Type"] == 25 and it["Count"] > 0}
        self.assertTrue(inter_lobby_ids <= owned_lobby_ids)
        self.assertNotIn(211, owned_lobby_ids)
        self.assertGreaterEqual(projectors.project_login_user(aid)["UserInfo"]["InvenSlot"],
                                len(economy_repo.list_items(aid)) + 100)

    def test_unlocks_refresh_expired_tickets_global_lock_and_side_games(self):
        import gamedata
        import live_ops
        import projectors
        from store import repo
        from store.repos import account_repo, economy_repo
        from store.uow import UnitOfWork

        aid = self.aid
        live_ops.save_content_open_config({"unlock_all_features": False, "force_lock_tickets": [42],
                                           "force_open_tickets": []})
        with UnitOfWork(aid):
            economy_repo.upsert_content_ticket(aid, 36, 1, next_inven_fn=lambda: account_repo.next_inven_index(aid))
        start = int(time.time() * 1000)
        result = self._single("unlocks", cafeteria=True, dating=True, fishing_max=True,
                              life_max=True, skip_tutorials=True)
        self.assertIn("42", str(result["warnings"]))
        status = result["status"]["unlocks"]
        self.assertEqual(status["tickets"], {"cur": 90, "total": 90})
        self.assertEqual(status["force_locked_tickets"], [42])
        tickets = {row["Id"]: row for row in economy_repo.list_items(aid) if row["Type"] == 19}
        self.assertEqual(set(tickets), {r["TicketId"] for r in gamedata.content_open_catalog()})
        self.assertGreaterEqual(tickets[36]["ExpiryTime"], start + 365 * 86400_000)
        projected = projectors.project_item_info(aid)["ItemInfo"]
        self.assertNotIn(42, {it["Id"] for it in projected if it["Type"] == 19})
        self.assertEqual(len([p for p in projectors.project_pack_info(aid)["PackInfo"] if p["IsBuy"]]), 52)
        self.assertEqual(set(projectors.project_tutorial_info(aid)["TutorialClearId"]), set(gamedata.focus_tutorial_ids()))
        self.assertEqual(status["tutorials"]["cur"], 156)
        user = projectors.project_login_user(aid)["UserInfo"]
        self.assertGreaterEqual(user["LevelReward"], 60)
        self.assertGreaterEqual(user["Exp"], 150_000)
        self.assertGreaterEqual(user["DatingApFree"], 999)
        for field in ("InvenSlot", "StorageSlot", "EquipSlot", "EquipStorageSlot"):
            self.assertGreaterEqual(user[field], 1000)
        caf = repo.get_section(aid, "life:cafeteria")
        self.assertEqual(caf["level"], 30)
        facilities, timers = gamedata.cafeteria_all_manage_ids()
        self.assertTrue(set(facilities) <= set(caf["facilities"]))
        self.assertTrue(set(timers) <= set(caf["part_timers"]))
        episodes = repo.get_section(aid, "life:dating")["episodes"]
        self.assertEqual(sum(ep["LastClearId"] for ep in episodes.values()), 194)
        for gid, expected in gamedata.dating_episode_summary().items():
            ep = episodes[str(gid)]
            self.assertEqual((ep["LastClearId"], ep["DatingPoint"]), expected)
        self.assertEqual(result["results"]["unlocks"]["dating_rewards"], 83)
        dating_lobby_ids = {32, 36, 50, 53, 59, 73, 94, 105, 114, 127, 138, 153, 184, 225, 261, 326}
        owned_keys = {(it["Type"], it.get("Id", 0)) for it in economy_repo.list_items(aid) if it["Count"] > 0}
        self.assertTrue(set(gamedata.dating_unlock_rewards()) <= owned_keys)
        self.assertTrue({(25, lid) for lid in dating_lobby_ids} <= owned_keys)
        self.assertEqual(self.progression.max_unlocks(aid, {"dating": True})["dating_rewards"], 0)
        fish = repo.get_section(aid, "side:fishing")
        catalog = gamedata.fishing_unlock_catalog()
        self.assertEqual(catalog["char_max_level"], 35)
        self.assertEqual((fish["level"], fish["boat_level"]), (catalog["char_max_level"], catalog["boat_max_level"]))
        self.assertEqual(fish["maps"], catalog["map_ids"])
        self.assertTrue(set(catalog["boat_skin_ids"]) <= set(fish["skins"]))
        for kind, field in ((57, "rod_ids"), (58, "fishing_item_ids")):
            self.assertTrue(set(catalog[field]) <= {it["Id"] for it in projected if it["Type"] == kind})
        life = repo.get_section(aid, "side:life")
        data = gamedata.life_unlock_catalog()
        self.assertTrue(set(data["chunk_ids"]) <= set(life["chunks"]))
        for skill in ("LoggingLevel", "MiningLevel", "FarmingLevel"):
            self.assertEqual(life["char_level"][skill], 10)
        for gid, level in data["tool_max_by_group"].items():
            self.assertEqual(life["tools"][str(gid)], level)
        self.assertEqual(len(repo.get_section(aid, "side:life_action")["artifacts"]), 72)
        live_ops.save_content_open_config({"force_open_tickets": [42]})
        self.assertFalse(self.progression.max_unlocks(aid)["warnings"])

    def test_cross_module_idempotency_keeps_decks_and_worn_inventory(self):
        import gamedata
        from store.repos import account_repo, economy_repo, roster_repo
        from store.uow import UnitOfWork

        aid = self.aid
        original = roster_repo.list_chars(aid)
        costumes = roster_repo.list_costumes(aid)
        decks = {k: roster_repo.list_deck(aid, k) for k in ("field", "battle")}
        with UnitOfWork(aid):
            idx = account_repo.next_inven_index(aid)
            eid = gamedata.progression_equip_catalog()["exclusive"][0]
            economy_repo.upsert_equip(aid, {"InvenIndex": idx, "BaseInfo": {"Id": eid, "Level": 1},
                                            "UseChar": original[0]["InvenIndex"], "KeepFlag": 1, "LockFlag": 1})
        p = self.progression
        p.max_roster(aid)
        p.max_equips(aid)
        before = self._dump()
        p.max_roster(aid)
        self.assertEqual(before, self._dump())
        self.assertEqual(len(economy_repo.list_equips(aid)), 118)
        plan = {"cosmetics": {"idcards": True}, "pictorial": True, "equips": {"regular_ur3": True},
                "items": {"food_and_recipes": True, "costume_patterns": True}, "roster": True,
                "currencies": True, "unlocks": dict(cafeteria=True, dating=True, fishing_max=True,
                                                   life_max=True, skip_tutorials=True)}
        first = p.apply_progression(aid, plan, auto_backup=False)
        self.assertEqual(list(first["results"]), ["unlocks", "currencies", "roster", "equips", "items", "pictorial", "cosmetics"])
        snapshot = self._dump()
        second = p.apply_progression(aid, plan, auto_backup=False)
        self.assertEqual(snapshot, self._dump())
        self.assertEqual(first["status"], second["status"])
        for kind, deck in decks.items():
            self.assertEqual(roster_repo.list_deck(aid, kind), deck)
        for ch in original:
            self.assertEqual(roster_repo.get_char(aid, ch["InvenIndex"])["UseCostume"], ch["UseCostume"])
        for co in costumes:
            self.assertEqual(roster_repo.get_costume(aid, co["InvenIndex"])["UseChar"], co["UseChar"])
        eq = economy_repo.get_equip(aid, idx)
        self.assertEqual((eq["UseChar"], eq["LockFlag"], eq["KeepFlag"]), (original[0]["InvenIndex"], 1, 1))
        self.assertEqual(eq["BaseInfo"]["Level"], 9)

    def test_batch_rollback_after_earlier_module_writes(self):
        from store.repos import economy_repo

        before = self._dump()
        with self.assertRaises(ValueError):
            self.progression.apply_progression(self.aid, {"unknown": True}, auto_backup=False)
        with mock.patch.object(economy_repo, "upsert_equip", side_effect=RuntimeError("模拟装备写入失败")) as fail:
            with self.assertRaisesRegex(RuntimeError, "模拟装备写入失败"):
                self.progression.apply_progression(self.aid, {"unlocks": True, "roster": True}, auto_backup=False)
            fail.assert_called_once()
        self.assertEqual(self._dump(), before)

    def test_auto_backup_contains_complete_pre_transaction_database(self):
        before = self._dump()
        result = self.progression.apply_progression(self.aid, single_module="items", auto_backup=True)
        self.assertNotEqual(self._dump(), before)
        folder = self.env.backups_dir / result["backup"]["id"]
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["name"], "满练度前自动备份")
        self.assertEqual(manifest["note"], f"account={self.aid}")
        self.assertTrue(manifest["has_db"])
        uri = (folder / "bd2.sqlite3").as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(list(db.iterdump()), before)

    def test_admin_http_permissions_target_isolation_and_assets(self):
        import http.cookiejar
        import threading
        import urllib.error
        import urllib.request
        from http.server import ThreadingHTTPServer

        import admin
        from domain import auth_accounts

        status_path = "/admin/progression/status"
        apply_path = "/admin/progression/apply"
        admin_user = auth_accounts.ensure_default_admin()
        self.assertEqual(admin_user["account_id"], self.aid)
        alice = auth_accounts.register_user("workshop_a", "alice-workshop")
        bob = auth_accounts.register_user("workshop_b", "bob-workshop")
        cookies = http.cookiejar.CookieJar()
        client = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(cookies))
        with ThreadingHTTPServer(("127.0.0.1", 0), admin.Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = f"http://127.0.0.1:{server.server_port}"

            def request(path, body=None, *, target=None, expect=200):
                headers = {"Content-Type": "application/json"}
                if target:
                    headers["X-Target-User-Id"] = str(target["id"])
                data = None if body is None else json.dumps(body).encode()
                req = urllib.request.Request(base + path, data=data, headers=headers)
                try:
                    response = client.open(req, timeout=20)
                except urllib.error.HTTPError as err:
                    response = err
                with response:
                    text = response.read().decode("utf-8")
                    self.assertEqual(response.status, expect, text[:500])
                    return json.loads(text) if response.headers.get_content_type() == "application/json" else text

            try:
                html = request("/admin/")
                self.assertIn('id="view-progression"', html)
                self.assertRegex(html, r'<button[^>]+data-tab="progression"[^>]+data-admin-only="1"')
                js = request("/admin/assets/admin.js")
                self.assertIn(status_path, js)
                self.assertIn(apply_path, js)
                self.assertIn(".prog-grid", request("/admin/assets/admin.css"))
                for path, body in ((status_path, None), (apply_path, {"module": "roster"})):
                    self.assertEqual(request(path, body, expect=401)["error"], "unauthorized")
                login = request("/auth/api/login", {"username": "workshop_a", "password": "alice-workshop"})
                self.assertEqual(login["user"]["role"], "player")
                for path, body in ((status_path, None), (apply_path, {"module": "items"})):
                    denied = request(path, body, target=bob, expect=403)
                    self.assertEqual(denied["error"], "forbidden: admin only")
                cookies.clear()
                login = request("/auth/api/login", {"username": "admin", "password": admin.config.get(
                    "auth.default_admin_password", "admin123")})
                self.assertEqual(login["user"]["role"], "admin")
                self.assertEqual(request(status_path)["account_id"], self.aid)
                own = request(apply_path, {"module": "currencies", "options": {"ap": False}, "auto_backup": False})
                self.assertEqual(own["summary"]["slot"]["id"], self.aid)
                self.assertEqual(own["status"]["currencies"]["gold"], 999_999_999)
                self.assertIsNone(own["backup"])
                before_a = request(status_path, target=alice)
                before_b = request(status_path, target=bob)
                self.assertEqual(before_b["account_id"], bob["account_id"])
                self.assertNotEqual(before_a["currencies"]["gold"], 999_999_999)
                self.assertNotEqual(before_b["currencies"]["gold"], 999_999_999)
                request(apply_path, {"module": "unknown"}, expect=400)
                request(apply_path, {"module": "roster", "expected_account_id": self.aid}, target=bob, expect=400)
                self.assertEqual(request(status_path, target=bob), before_b)
                changed = request(apply_path, {"modules": {"pictorial": True, "roster": True},
                                              "expected_account_id": bob["account_id"]}, target=bob)
                self.assertTrue(changed["ok"] and changed["backup"]["has_db"])
                self.assertEqual(changed["summary"]["slot"]["id"], bob["account_id"])
                self.assertEqual(changed["status"]["roster"]["chars"]["cur"], 88)
                self.assertEqual(changed["status"]["pictorial"]["core"]["cur"], 2084)
                self.assertEqual(request(status_path, target=bob), {"ok": True, **changed["status"]})
                self.assertEqual(request(status_path, target=alice), before_a)
                self.assertEqual(request(status_path), {"ok": True, **own["status"]})

                # 严格参数与目标校验（禁止静默回退与 TypeError 500）
                req_bad = lambda p, raw, hdr=None, exp=400: self._raw_http_expect(client, base + p, raw, hdr, exp)
                self.assertEqual(req_bad(status_path, None, {"X-Target-User-Id": "999999"})["error"], "目标账号不存在: 999999")
                self.assertIn("无效", req_bad(status_path, None, {"X-Target-User-Id": "bad-id"})["error"])
                self.assertIn("无效", req_bad(status_path, None, {"X-Target-User-Id": "0"})["error"])
                self.assertIn("无效", req_bad(apply_path, json.dumps({"module": "items", "target_user_id": 0}).encode())["error"])
                self.assertIn("布尔值", req_bad(apply_path, json.dumps({"module": "unlocks", "options": {"skip_tutorials": "false"}}).encode())["error"])
                self.assertIn("布尔值", req_bad(apply_path, json.dumps({"modules": {"items": {"enabled": "false"}}}).encode())["error"])
                self.assertIn("JSON", req_bad(apply_path, b"{bad json")["error"])
                self.assertIn("JSON 对象", req_bad(apply_path, b"[]")["error"])
                self.assertIn("JSON 对象", req_bad(apply_path, b"null")["error"])
                self.assertIn("auto_backup", req_bad(apply_path, json.dumps({"module": "items", "auto_backup": "false"}).encode())["error"])
                self.assertIn("options", req_bad(apply_path, json.dumps({"module": "items", "options": []}).encode())["error"])
                self.assertIn("同时指定", req_bad(apply_path, json.dumps({"module": "items", "modules": {"items": True}}).encode())["error"])
                self.assertIn("整数", req_bad(apply_path, json.dumps({"module": "items", "options": {"count": None}}).encode())["error"])
                self.assertIn("整数", req_bad(apply_path, json.dumps({"module": "equips", "options": {"regular_ur4_copies": None}}).encode())["error"])
            finally:
                server.shutdown()
                thread.join(timeout=5)

    def _raw_http_expect(self, client, url, raw_bytes, extra_headers, expect_status):
        import urllib.error
        import urllib.request

        headers = {"Content-Type": "application/json", **(extra_headers or {})}
        req = urllib.request.Request(url, data=raw_bytes, headers=headers)
        try:
            resp = client.open(req, timeout=20)
        except urllib.error.HTTPError as err:
            resp = err
        with resp:
            self.assertEqual(resp.status, expect_status)
            return json.loads(resp.read().decode("utf-8"))

    def test_edge_cases_fishing_rod_life_artifacts_equip_opt_and_nested_backup(self):
        import gamedata
        from domain import side_fishing_ib, side_life
        from routes.item import fishing_item_info
        from routes import Request
        from store import repo
        from store.repos import account_repo, economy_repo
        from store.uow import UnitOfWork

        aid = self.aid
        # 1. 批量关闭 upgrade_existing 时不应强化已有专属装备
        excl_id = gamedata.progression_equip_catalog()["exclusive"][0]
        with UnitOfWork(aid):
            idx = account_repo.next_inven_index(aid)
            economy_repo.upsert_equip(aid, {"InvenIndex": idx, "BaseInfo": {"Id": excl_id, "Level": 2}})
        self.progression.apply_progression(
            aid,
            {"roster": {"exclusive_equips": True}, "equips": {"upgrade_existing": False}},
            auto_backup=False,
        )
        self.assertEqual(economy_repo.get_equip(aid, idx)["BaseInfo"]["Level"], 2)

        # 2. 旧档存在神器实例但遗漏 collection_ids 且 next_art 落后
        first_art = gamedata.life_unlock_catalog()["artifact_ids"][0]
        with UnitOfWork(aid):
            la = side_life._la_state(aid)
            la["artifacts"] = {"5": side_life._make_artifact(5, first_art)}
            la["collection_ids"] = []
            la["next_art"] = 1
            repo.save_section(aid, side_life.SEC_LIFE_ACTION, la)
        self.progression.max_unlocks(aid, {"content_tickets": False, "packs": False,
                                           "expand_slots": False, "account_level": False,
                                           "fishing_max": True, "life_max": True})

        # 校验神器既无覆盖也无重复
        la_after = repo.get_section(aid, side_life.SEC_LIFE_ACTION)
        self.assertEqual(len(la_after["artifacts"]), 72)
        self.assertEqual(la_after["artifacts"]["5"]["Artifact"]["ArtifactId"], first_art)
        self.assertGreater(la_after["next_art"], 72)

        # 校验钓鱼当前使用钓竿必须在 FishingItemInfo.RodInfo 的真实库存内
        fish_st = side_fishing_ib._fish_state(aid)
        rod_invens = {it["InvenIndex"] for it in economy_repo.list_items(aid) if it["Type"] == 57}
        self.assertIn(fish_st["rod_inven"], rod_invens)

        # 3. 禁止在外层事务中进行 auto_backup=True（防止意外提前提交外层事务）
        before_outer = self._dump()
        with self.assertRaisesRegex(RuntimeError, "abort outer"):
            with UnitOfWork(aid):
                economy_repo.set_item_count(aid, 8, 1000, 123, default_inven_fn=lambda: account_repo.next_inven_index(aid))
                with self.assertRaisesRegex(RuntimeError, "外层事务"):
                    self.progression.apply_progression(aid, single_module="items", auto_backup=True)
                raise RuntimeError("abort outer")
        self.assertEqual(self._dump(), before_outer)
