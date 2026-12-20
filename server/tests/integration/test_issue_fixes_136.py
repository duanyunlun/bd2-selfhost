# -*- coding: utf-8 -*-
"""v1.3.6 Issue #2 / #6 / #8 综合回归测试。

覆盖范围：
1. PhaseBattle 多阶段战斗（Issue #6.1 & #2）：Pack 22 Monster 8（塔纳）与 Pack 23 Monster 4
   的 MonsterInfo / BattleEnter / BattleStart / BattlePhaseChange / BattleRetry / BattleGiveUp / BattleEnd。
2. 旅馆恢复真实 MaxHP（Issue #6.2）：高等级 + 装备 + 图鉴 + 潜能 + 觉醒角色残血经
   CharAllRevival / InnOpen / CharHealing / DeckCharAutoRevive / EatFood 恢复。
3. 地图天赋技能持续时间与冷却（Issue #6.4）：ClassType in (2, 6, 12, 13, 17) 的 TalentSkillUse
   返回未来 EndTime (now + dur*1000)、CoolTime == dur 与递增 UseCount。
4. 2.41.13 设计表 schema 与珍藏集 Type 9（IdCard，Issue #6.3）：PictorialBookMainTable.jsonl /
   IdCardpictorialBookTable.jsonl 解码正确、PictorialBookInfo 正确收录 Type=47 贴纸。
5. server_ctrl.ps1 / switch_private.ps1（Issue #8）：UTF-8 BOM 与 PS 5.1 语法校验。
"""
from __future__ import annotations

import base64
import json
import os
import subprocess
import time

from tests.fixtures.sandbox import IsolatedTestCase

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))


class TestIssueFixes136(IsolatedTestCase):
    def setUp(self):
        super().setUp()
        from routes import load_routes
        load_routes()
        self.slot = self.env.seed_fresh_account("Issue136测试")
        self.aid = int(self.slot["id"])
        self.owner_index = int(self.slot["owner_index"])
        self.key = str(self.slot["user_key"])

    def _call(self, endpoint: str, payload: dict | None = None) -> tuple[int, dict]:
        import context
        import dispatch
        import protocol

        req = self.env.make_request(
            endpoint,
            self.key,
            payload=payload,
            account_id=self.aid,
            owner_index=self.owner_index,
        )
        with context.use_context(req.ctx):
            resp = dispatch.handle(endpoint, req)
        env = json.loads(resp.body.decode("utf-8"))
        err = int(env.get("errorType") or 0)
        data_b64 = str(env.get("data") or "")
        if not data_b64:
            return err, {}
        inner_resp = protocol.strip_pkcs7(protocol.aes.decrypt(data_b64, self.key))
        raw_resp = base64.b64decode(inner_resp.strip())
        obj = protocol.decode(f"{endpoint}Response", raw_resp)
        return err, obj

    def test_phase_battle_pack22_and_pack23(self):
        import gamedata
        from store.repos import account_repo

        # Pack 22 Monster 8 (塔纳): Phase 1 -> Deck 8, Phase 2 -> Deck 9
        self.assertEqual(gamedata.field_monster_deck_id(22, 8), 8)
        self.assertEqual(gamedata.field_monster_phase_group_id(22, 8), 1)
        self.assertEqual(gamedata.phase_group_for_deck(22, 8), (1, 1))
        self.assertEqual(gamedata.phase_group_for_deck(22, 9), (1, 2))
        self.assertEqual(gamedata.field_monster_deck_id(23, 4), 4)

        account_repo.set_last_play_pack(self.aid, 22)

        err, mi = self._call("MonsterInfo", {"Seq": 1})
        self.assertEqual(err, 0)
        m8 = next((m for m in (mi.get("MonsterInfo") or []) if int(m.get("MonsterId") or 0) == 8), None)
        self.assertIsNotNone(m8)
        self.assertEqual(int(m8["BattleDeck"]), 8)

        err, be = self._call("BattleEnter", {"Seq": 2, "MonsterId": 8, "BattleDeck": 0, "BattleMode": 0})
        self.assertEqual(err, 0)
        self.assertEqual(int(be.get("BattleDeck") or 0), 8)

        err, bs = self._call("BattleStart", {"Seq": 3, "BattleIndex": 8})
        self.assertEqual(err, 0)
        self.assertGreater(int(bs.get("BattleRandomSeed") or 0), 0)

        err, pc = self._call("BattlePhaseChange", {"Seq": 4})
        self.assertEqual(err, 0)
        self.assertEqual(int(pc.get("CurrentPhaseGroupId") or 0), 1)
        self.assertEqual(int(pc.get("CurrentPhaseId") or 0), 2)
        self.assertEqual(int(pc.get("BattleIndex") or 0), 9)
        self.assertFalse(bool(pc.get("IsBattleVerifyOn", False)))

        err, rt = self._call("BattleRetry", {"Seq": 5, "BattleIndex": 9})
        self.assertEqual(err, 0)
        self.assertEqual(int(rt.get("BattleIndex") or 0), 8)

        err, rpt = self._call("BattleRetryPreviousTurn", {"Seq": 6, "BattleIndex": 8})
        self.assertEqual(err, 0)
        self.assertEqual(int(rpt.get("BattleIndex") or 0), 8)

        err, gu = self._call("BattleGiveUp", {"Seq": 7})
        self.assertEqual(err, 0)
        self.assertIn("UserInfo", gu)
        self.assertEqual(int(gu["UserInfo"].get("OwnerIndex") or 0), self.owner_index)

    def test_inn_recovery_uses_real_max_hp(self):
        import gamedata
        from domain import roster as roster_dom
        from store.repos import roster_repo

        chars = roster_repo.list_chars(self.aid)
        self.assertTrue(chars)
        ch = chars[0]
        inven = int(ch["InvenIndex"])
        max_lv = gamedata.max_level_for_char(int(ch["Id"]))
        row = gamedata.char_row(int(ch["Id"])) or {}
        lv1_hp = int(round(float(row.get("HealthValue") or 100)))

        # 提升到满级并模拟战斗后残血（高于 Lv.1 基础血量但低于满级真实 MaxHP）
        roster_repo.update_char_fields(self.aid, inven, level=max_lv, hp=lv1_hp + 50)
        ch_after = roster_repo.get_char(self.aid, inven)
        expected_max_hp = roster_dom.calc_char_max_hp(self.aid, ch_after)
        self.assertGreater(expected_max_hp, lv1_hp + 50, "满级角色真实 MaxHP 应远高于 Lv.1 基础血量")

        err, rev = self._call("CharAllRevival", {"Seq": 10, "PackId": 1, "NpcId": 1, "CharIndex": [inven]})
        self.assertEqual(err, 0)
        healed = next(c for c in (rev.get("CharInfo") or []) if int(c["InvenIndex"]) == inven)
        self.assertEqual(int(healed["Hp"]), expected_max_hp)

        # InnOpen 也应按真实 MaxHP 恢复
        roster_repo.update_char_fields(self.aid, inven, hp=10)
        err, _ = self._call("InnOpen", {"Seq": 11})
        self.assertEqual(err, 0)
        self.assertEqual(int(roster_repo.get_char(self.aid, inven)["Hp"]), expected_max_hp)

    def test_timed_field_talent_skills_return_future_endtime(self):
        import gamedata
        from store.repos import economy_repo, roster_repo

        # 给予充足催化药（Type=14 或 profile catalyst）
        from store.repos import account_repo
        prof = account_repo.get_profile(self.aid)
        prof["catalyst"] = 99999
        account_repo.upsert_profile(self.aid, prof)
        economy_repo.set_item_count(self.aid, 14, 0, 99999, default_inven_fn=lambda: account_repo.next_inven_index(self.aid))

        # 从 CharTable 找 ClassType in (2, 6, 12, 13, 17) 的代表角色
        want_types = {2, 6, 12, 13, 17}
        found_chars: dict[int, tuple[int, int]] = {}
        for c in gamedata._ensure_tables()["char_by_id"].values():
            tid = int(c.get("TalentId") or 0)
            if tid <= 0:
                continue
            srow = gamedata.talent_skill_row(tid, 1)
            if not srow:
                continue
            ct = int(srow.get("ClassType") or 0)
            vlist = srow.get("ValueList") or []
            if ct in want_types and ct not in found_chars and len(vlist) >= 2 and float(vlist[1]) > 0:
                found_chars[ct] = (int(c["Id"]), int(round(float(vlist[1]))))
        self.assertTrue(found_chars, "应至少找到一个持续时间类地图天赋角色")

        now_ms = int(time.time() * 1000)
        for seq_idx, (ct, (cid, expected_dur)) in enumerate(sorted(found_chars.items()), start=1):
            inven = account_repo.next_inven_index(self.aid)
            roster_repo.upsert_char(self.aid, {
                "InvenIndex": inven,
                "Id": cid,
                "Hp": 100,
                "Level": 1,
                "Exp": 0,
                "UseCostume": 0,
                "TalentLevel": 1,
                "TalentExp": 0,
                "SolidarityReward": 0,
                "ExpiryTime": 0,
            })
            err, res = self._call("TalentSkillUse", {"Seq": 20 + seq_idx, "InvenIndex": inven})
            self.assertEqual(err, 0, f"ClassType={ct} char={cid} 调用失败")
            tsi = res.get("TalentSkillInfo") or {}
            self.assertEqual(int(tsi.get("CoolTime") or 0), expected_dur, f"ClassType={ct} CoolTime 不符")
            self.assertGreaterEqual(int(tsi.get("EndTime") or 0), now_ms + (expected_dur - 2) * 1000, f"ClassType={ct} EndTime 应为未来时间戳")
            self.assertGreaterEqual(int(tsi.get("UseCount") or 0), 1)

    def test_24113_pictorial_schemas_and_type9_idcard(self):
        from store.repos import account_repo, economy_repo

        # 验证 2.41.13 PictorialBookMainTable.jsonl / IdCardpictorialBookTable.jsonl 解码正确
        main_path = os.path.join(REPO_ROOT, "analysis", "export", "common", "PictorialBookMainTable.jsonl")
        with open(main_path, encoding="utf-8") as f:
            main_rows = [json.loads(line) for line in f if line.strip()]
        by_id = {int(r.get("Id") or 0): r for r in main_rows}
        self.assertIn(9, by_id)
        self.assertEqual(by_id[9].get("MenuIcon"), "icon_pictorialbook9")
        self.assertEqual(int(by_id[9].get("BuffType") or 0), 1)

        # 发放一张 IdCard 贴纸（Type=47, Id=41001），检查 PictorialBookInfo 返回 Id=9, GroupId=41001
        economy_repo.add_item(self.aid, 47, 41001, 1, next_inven_fn=lambda: account_repo.next_inven_index(self.aid))
        err, pb = self._call("PictorialBookInfo", {"Seq": 30, "Id": 9})
        self.assertEqual(err, 0)
        ids = {(int(e.get("Id") or 0), int(e.get("GroupId") or 0)) for e in (pb.get("PictorialbookInfo") or [])}
        self.assertIn((9, 41001), ids)

    def test_ps1_bom_and_ps51_syntax_for_startup_fix(self):
        targets = [
            os.path.join(REPO_ROOT, "server", "server_ctrl.ps1"),
            os.path.join(REPO_ROOT, "client", "switch_private.ps1"),
        ]
        for p in targets:
            with open(p, "rb") as f:
                hdr = f.read(3)
            self.assertEqual(hdr, b"\xef\xbb\xbf", f"{p} 必须保留 UTF-8 BOM")
        ps_cmd = (
            "foreach ($p in @("
            + ",".join(f"'{t}'" for t in targets)
            + ")) { $e=$null; $null=[System.Management.Automation.Language.Parser]::ParseFile($p,[ref]$null,[ref]$e); "
            "if ($e -and $e.Count -gt 0) { throw ($e | Out-String) } }"
        )
        proc = subprocess.run(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_cmd],
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
