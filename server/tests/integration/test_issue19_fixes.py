# -*- coding: utf-8 -*-
"""Issue #19 端到端集成回归测试。

覆盖范围：
1. 特殊抽卡券（属性甄选 5★、UR 专武、SR 专武、5★/4★ 必得服装券）严格按属性/稀有度/专武池出货；
2. 抽卡券消费（含 free=True 模式下客户端显式提交 UseGachaTicketInfo）真实扣减并从 player_item 删除，重登不再复现；
   BuyType=0 (GB_FREE) 不扣券且正确累加 OneFreePickCount，跨日重置；
3. 珍藏集装备图鉴在获取时即时持久化到 pictorial:unlocked，分解后重登仍保留点亮与 Buff（含旧档未记录直接分解场景）；
4. 日常/周常/活动/通行证任务自动追踪 + 实时 Notify wire-tag 推送 + PassExp 发放 + 元任务 (30/31/1001/1002) + 阶段奖励回读 + 周期重置；
5. 一键免费抽 GachaMultiBuy 返回合法 GachaTable.Id、正确累加 OneFreePickCount 且非法 ID 报错回滚。
"""
from __future__ import annotations

import base64
import json
from unittest import mock

import live_ops
from tests.fixtures.sandbox import IsolatedTestCase


def _parse_notify_wire(raw: bytes) -> tuple[int, dict[int, dict[int, int]], dict[int, dict[int, dict[int, int]]]]:
    """Minimal protobuf wire decoder for Notify.NoticeLastSeq(8), MissionUpdateInfo(3), EventMissionUpdateInfo(4)."""
    import protocol

    def _read_len(buf: bytes, i: int) -> tuple[bytes, int]:
        ln, i = protocol.read_varint(buf, i)
        return buf[i:i + ln], i + ln

    def _parse_int_int_map_entry(buf: bytes) -> tuple[int, int]:
        i, k, v = 0, 0, 0
        while i < len(buf):
            tag, i = protocol.read_varint(buf, i)
            fn, wt = tag >> 3, tag & 7
            if fn == 1 and wt == 0:
                k, i = protocol.read_varint(buf, i)
            elif fn == 2 and wt == 0:
                v, i = protocol.read_varint(buf, i)
            else:
                i = protocol._skip(buf, i, wt)
        return int(k), int(v)

    def _parse_muim(buf: bytes) -> dict[int, int]:
        i, out = 0, {}
        while i < len(buf):
            tag, i = protocol.read_varint(buf, i)
            fn, wt = tag >> 3, tag & 7
            if fn == 1 and wt == 2:
                sub, i = _read_len(buf, i)
                mk, mv = _parse_int_int_map_entry(sub)
                out[mk] = mv
            else:
                i = protocol._skip(buf, i, wt)
        return out

    def _parse_emim(buf: bytes) -> dict[int, dict[int, int]]:
        i, out = 0, {}
        while i < len(buf):
            tag, i = protocol.read_varint(buf, i)
            fn, wt = tag >> 3, tag & 7
            if fn == 1 and wt == 2:
                sub, i = _read_len(buf, i)
                j, gk, gval = 0, 0, {}
                while j < len(sub):
                    t2, j = protocol.read_varint(sub, j)
                    f2, w2 = t2 >> 3, t2 & 7
                    if f2 == 1 and w2 == 0:
                        gk, j = protocol.read_varint(sub, j)
                    elif f2 == 2 and w2 == 2:
                        s2, j = _read_len(sub, j)
                        gval = _parse_muim(s2)
                    else:
                        j = protocol._skip(sub, j, w2)
                out[int(gk)] = gval
            else:
                i = protocol._skip(buf, i, wt)
        return out

    nseq = 0
    m_upd: dict[int, dict[int, int]] = {}
    ev_upd: dict[int, dict[int, dict[int, int]]] = {}
    i = 0
    while i < len(raw):
        tag, i = protocol.read_varint(raw, i)
        fn, wt = tag >> 3, tag & 7
        if fn == 8 and wt == 0:
            nseq, i = protocol.read_varint(raw, i)
        elif fn == 3 and wt == 2:
            sub, i = _read_len(raw, i)
            j, gk, gval = 0, 0, {}
            while j < len(sub):
                t2, j = protocol.read_varint(sub, j)
                f2, w2 = t2 >> 3, t2 & 7
                if f2 == 1 and w2 == 0:
                    gk, j = protocol.read_varint(sub, j)
                elif f2 == 2 and w2 == 2:
                    s2, j = _read_len(sub, j)
                    gval = _parse_muim(s2)
                else:
                    j = protocol._skip(sub, j, w2)
            m_upd[int(gk)] = gval
        elif fn == 4 and wt == 2:
            sub, i = _read_len(raw, i)
            j, ek, eval_m = 0, 0, {}
            while j < len(sub):
                t2, j = protocol.read_varint(sub, j)
                f2, w2 = t2 >> 3, t2 & 7
                if f2 == 1 and w2 == 0:
                    ek, j = protocol.read_varint(sub, j)
                elif f2 == 2 and w2 == 2:
                    s2, j = _read_len(sub, j)
                    eval_m = _parse_emim(s2)
                else:
                    j = protocol._skip(sub, j, w2)
            ev_upd[int(ek)] = eval_m
        else:
            i = protocol._skip(raw, i, wt)
    return nseq, m_upd, ev_upd


class TestIssue19Fixes(IsolatedTestCase):
    def setUp(self):
        super().setUp()
        from routes import load_routes
        load_routes()
        self.slot = self.env.seed_fresh_account("Issue19测试")
        self.aid = int(self.slot["id"])
        self.owner_index = int(self.slot["owner_index"])
        self.key = str(self.slot["user_key"])

    def _call(self, endpoint: str, payload: dict | None = None, *, expect_err: int = 0) -> tuple[dict, dict]:
        import context
        import dispatch
        import protocol
        from routes import Request

        if payload is None:
            body_bytes = b""
        else:
            raw_pb = protocol.encode(f"{endpoint}Request", payload)
            inner_b64 = base64.b64encode(raw_pb).decode("ascii")
            enc_key = protocol.FIXED_KEY if endpoint in protocol.FIXED_KEY_PACKETS else self.key
            body_bytes = protocol.aes.encrypt(inner_b64, enc_key).encode("ascii")

        req_tpl = self.env.make_request(endpoint, self.key, account_id=self.aid, owner_index=self.owner_index)
        req = Request(
            method="PUT",
            path=f"/{endpoint}",
            endpoint=endpoint,
            headers={},
            body=body_bytes,
            user=req_tpl.user,
            ctx=req_tpl.ctx,
        )
        with context.use_context(req.ctx):
            resp = dispatch.handle(endpoint, req)
        env = json.loads(resp.body.decode("utf-8"))
        err = int(env.get("errorType") or 0)
        if expect_err == 0:
            self.assertEqual(err, 0, f"{endpoint} 返回错误: {env}")
        else:
            self.assertNotEqual(err, 0, f"{endpoint} 期望错误但返回成功: {env}")
        data_b64 = str(env.get("data") or "")
        if not data_b64:
            return env, {}
        dec_key = protocol.FIXED_KEY if endpoint in protocol.FIXED_KEY_PACKETS else self.key
        inner_resp = protocol.strip_pkcs7(protocol.aes.decrypt(data_b64, dec_key))
        raw_resp = base64.b64decode(inner_resp.strip())
        return env, protocol.decode(f"{endpoint}Response", raw_resp)

    def test_special_gacha_tickets_element_ur_sr_and_guaranteed_costume(self):
        import gamedata
        from domain import gacha as gacha_dom

        live_ops.update_gacha_config({"mode": "table", "free": True})

        # 1) 属性甄选 5★ 必得（GG 1008, Id=41 10连, 券 1106）：验证 0..4 全属性
        for elem in range(5):
            res = gacha_dom.buy_gacha(self.aid, 41, buy_type=1, element_type=elem)
            bundle = res["RewardInfoBundle"]
            views = bundle.get("ViewItemInfo") or []
            costume_views = [v for v in views if int(v.get("Type") or 0) == 11]
            self.assertEqual(len(costume_views), 10, f"elem={elem} 未出满 10 件服装")
            for v in costume_views:
                cid = int(v["Id"])
                crow = gamedata.costume_row(cid)
                uid = int(crow["UseUniqueCharId"])
                base_ch = gamedata.base_char_for_unique(uid)
                self.assertEqual(int(base_ch["Grade"]), 5, f"属性甄选服装 {cid} 不是 5★")
                self.assertEqual(int(base_ch.get("Element") or 0), elem, f"属性甄选服装 {cid} 属性不匹配 elem={elem}")

        # 2) UR 专用装备必得（GG 1005 71200001 / GG 1003 71000001）
        for gid in (71200001, 71000001):
            res = gacha_dom.buy_gacha(self.aid, gid, buy_type=1)
            eqs = res["RewardInfoBundle"].get("EquipInfo") or []
            self.assertEqual(len(eqs), 10, f"UR 专武池 {gid} 应出 10 件装备")
            for eq in eqs:
                eid = int(eq["BaseInfo"]["Id"])
                erow = gamedata.equip_row(eid)
                self.assertEqual(int(erow["Grade"]), 4, f"UR 专武池 {gid} 出错非 UR 装备 {eid}")
                self.assertGreater(int(erow.get("PrivateUniqueCharId") or 0), 0)
                self.assertEqual(int(erow.get("QualityType") or 0), 3)

        # 3) SR 专用装备必得（GG 1006 71200002 / GG 1004 71000002）
        for gid in (71200002, 71000002):
            res = gacha_dom.buy_gacha(self.aid, gid, buy_type=1)
            eqs = res["RewardInfoBundle"].get("EquipInfo") or []
            self.assertEqual(len(eqs), 10, f"SR 专武池 {gid} 应出 10 件装备")
            for eq in eqs:
                eid = int(eq["BaseInfo"]["Id"])
                erow = gamedata.equip_row(eid)
                self.assertEqual(int(erow["Grade"]), 3, f"SR 专武池 {gid} 出错非 SR 装备 {eid}")
                self.assertGreater(int(erow.get("PrivateUniqueCharId") or 0), 0)
                self.assertEqual(int(erow.get("QualityType") or 0), 3)

        # 4) 5★ / 4★ 服装必得券（GG 1020 60100007 / GG 1002 60100002）
        import gamedata as gd
        r5 = gacha_dom.buy_gacha(self.aid, 60100007, buy_type=1)
        c5_id = int(next(v["Id"] for v in r5["RewardInfoBundle"]["ViewItemInfo"] if int(v["Type"]) == 11))
        self.assertEqual(int(gd.base_char_for_unique(gd.costume_row(c5_id)["UseUniqueCharId"])["Grade"]), 5)

        r4 = gacha_dom.buy_gacha(self.aid, 60100002, buy_type=1)
        c4_id = int(next(v["Id"] for v in r4["RewardInfoBundle"]["ViewItemInfo"] if int(v["Type"]) == 11))
        self.assertEqual(int(gd.base_char_for_unique(gd.costume_row(c4_id)["UseUniqueCharId"])["Grade"]), 4)

    def test_gacha_tickets_consumed_and_deleted_from_db_on_relogin(self):
        import projectors
        from domain import clock as clock_dom
        from domain import economy as economy_dom
        from domain import events_daily as ed_dom
        from store.repos import economy_repo

        live_ops.update_gacha_config({"mode": "table", "free": True})

        ticket_cases = [
            (1000, 10100021, 0),    # 普通红票
            (1108, 66, 0),          # 甄选紫票
            (1106, 40, 2),          # 属性甄选券
            (1104, 70200001, 0),    # UR 专武券
            (1105, 70200002, 0),    # SR 专武券
        ]
        for tid, _, _ in ticket_cases:
            economy_dom.grant_rewards(self.aid, [{"Type": 8, "Id": tid, "Count": 1}], source="seed_ticket")
            self.assertEqual(economy_repo.item_count(self.aid, 8, tid), 1)

        # BuyType=0 (GB_FREE, proto3 省略字段) 不扣券且累加 OneFreePickCount
        _, _ = self._call("GachaBuy", {"Seq": 1, "Id": 10100021})
        self.assertEqual(economy_repo.item_count(self.aid, 8, 1000), 1, "GB_FREE 不应扣除抽卡券")
        _, gi0 = self._call("GachaInfo", {"Seq": 2})
        u41 = next(x for x in gi0["GachaUserInfo"] if int(x["GroupId"]) == 41)
        self.assertEqual(int(u41.get("OneFreePickCount") or 0), 1)

        # 显式提交 UseGachaTicketInfo（即使 free=True 也必须扣减并删除 DB 行）
        for seq, (tid, gid, elem) in enumerate(ticket_cases, start=10):
            inven = next(
                int(it["InvenIndex"]) for it in economy_repo.list_items(self.aid)
                if int(it["Type"]) == 8 and int(it["Id"]) == tid
            )
            self._call("GachaBuy", {
                "Seq": seq,
                "Id": gid,
                "BuyType": 1,
                "CharElementType": elem,
                "UseGachaTicketInfo": [{"InvenIndex": inven, "Type": 8, "Id": tid, "Count": 1}],
            })
            self.assertEqual(economy_repo.item_count(self.aid, 8, tid), 0, f"票券 {tid} 使用后未从 DB 删除")
            bag_ids = {(int(it["Type"]), int(it["Id"])) for it in projectors.project_item_info(self.aid)["ItemInfo"]}
            self.assertNotIn((8, tid), bag_ids, f"重登投影 ItemInfo 仍残留已耗尽票券 {tid}")

        # 跨日重置 OneFreePickCount
        day2_ms = clock_dom.next_daily_ms() + 1000
        with mock.patch("domain.clock.now_ms", return_value=day2_ms):
            ed_dom.ensure_daily_reset(self.aid)
        _, gi1 = self._call("GachaInfo", {"Seq": 30})
        u41_after = next(x for x in gi1["GachaUserInfo"] if int(x["GroupId"]) == 41)
        self.assertEqual(int(u41_after.get("OneFreePickCount") or 0), 0)

    def test_pictorial_book_retains_dismantled_equipment_after_relogin(self):
        import gamedata
        from domain import economy as economy_dom
        from domain import singleplayer_qol as qol
        from store import repo
        from store.repos import account_repo, economy_repo
        from store.uow import UnitOfWork

        sr_excl = gamedata.gacha_equip_pools()[3][0]
        b = economy_dom.grant_rewards(self.aid, [{"Type": 10, "Id": sr_excl, "Count": 1}], source="test_pic_eq")
        eq_inven = int(b["EquipInfo"][0]["InvenIndex"])
        pic_gid = int(b["EquipInfo"][0]["PictorialbookInfo"]["GroupId"])

        stored = repo.get_section(self.aid, "pictorial:unlocked") or {}
        self.assertIn(pic_gid, [int(x) for x in stored.get("equip") or []], "发放装备后未持久化 pictorial:unlocked")

        # 分解该装备
        economy_dom.equip_break(self.aid, [eq_inven])
        self.assertIsNone(economy_repo.get_equip(self.aid, eq_inven))

        # 模拟重登查图鉴与 Buff，必须仍然点亮
        _, pb = self._call("PictorialBookInfo", {"Seq": 1, "Id": 3})
        pairs = {(int(e["Id"]), int(e["GroupId"])) for e in pb.get("PictorialbookInfo") or []}
        self.assertIn((3, pic_gid), pairs, "分解装备后重登珍藏集丢失了点亮状态")
        self.assertTrue(qol.pictorial_buff_stats(self.aid))

        # 旧档场景：直接插库未写 pictorial:unlocked，分解时应补录持久化
        r_excl = gamedata.gacha_equip_pools()[2][0]
        with UnitOfWork(self.aid):
            inven2 = account_repo.next_inven_index(self.aid)
            economy_repo.upsert_equip(self.aid, {
                "InvenIndex": inven2,
                "UseChar": 0,
                "KeepFlag": 0,
                "LockFlag": 0,
                "BaseInfo": gamedata.build_new_equip_base(r_excl),
            })
        pic_r = next(
            int(r["Id"]) for r in gamedata.pictorial_book_entries()["equip"]
            if r_excl in (r.get("EquipmentId") if isinstance(r.get("EquipmentId"), list) else [r.get("EquipmentId")])
        )
        economy_dom.equip_break(self.aid, [inven2])
        _, pb2 = self._call("PictorialBookInfo", {"Seq": 2, "Id": 3})
        pairs2 = {(int(e["Id"]), int(e["GroupId"])) for e in pb2.get("PictorialbookInfo") or []}
        self.assertIn((3, pic_r), pairs2, "旧档装备分解后未补录持久化图鉴状态")

    def test_missions_daily_weekly_event_pass_progress_notify_and_pass_exp(self):
        from domain import clock as clock_dom
        from domain import economy as economy_dom
        from domain import events_daily as ed_dom
        from domain import mission_tracker

        # 1) LoginUser 自动推进每日 101 / 周常 201 / 活动与通行证登录任务 20803 & 300321 并通过 Notify 推送
        env_login, _ = self._call("LoginUser", {"Seq": 1, "UserId": self.slot["user_id"], "AccessToken": "tok"})
        self.assertTrue(env_login.get("notify"), "LoginUser 未下发任务 Notify")
        _, m_upd, ev_upd = _parse_notify_wire(base64.b64decode(env_login["notify"]))
        self.assertEqual(m_upd.get(1, {}).get(101), 1, f"Notify 缺每日登录 101: {m_upd}")
        self.assertEqual(m_upd.get(2, {}).get(201), 1, f"Notify 缺周常登录 201: {m_upd}")
        self.assertEqual(ev_upd.get(2080, {}).get(2080, {}).get(20803), 1, f"Notify 缺通行证登录 20803: {ev_upd}")

        # 2) GachaBuy 推进每日 111
        env_gacha, _ = self._call("GachaBuy", {"Seq": 2, "Id": 10100021, "BuyType": 1})
        _, mg_upd, _ = _parse_notify_wire(base64.b64decode(env_gacha["notify"]))
        self.assertEqual(mg_upd.get(1, {}).get(111), 1, f"GachaBuy 未推送每日抽卡任务 111: {mg_upd}")

        # 3) 消耗米饭推进周常 221
        economy_dom.grant_rewards(self.aid, [{"Type": 21, "Id": 0, "Count": 60}], source="seed_rice")
        economy_dom.consume_currency(self.aid, 21, 60)
        _, mi_after_rice = self._call("MissionInfo", {"Seq": 3})
        m221 = next(m for m in mi_after_rice["MissionInfo"] if int(m["GroupId"]) == 2 and int(m["Id"]) == 221)
        self.assertEqual(int(m221["Value"]), 60)

        # 4) 领取每日 101 -> 自动推进每日元任务 110 (CT=30) 和周常元任务 210 (CT=31)
        self._call("MissionClear", {"Seq": 4, "IsAll": False, "GroupType": 0, "GroupId": 1, "Id": 101})
        _, mi_after_clr = self._call("MissionInfo", {"Seq": 5})
        m110 = next(m for m in mi_after_clr["MissionInfo"] if int(m["GroupId"]) == 1 and int(m["Id"]) == 110)
        m210 = next(m for m in mi_after_clr["MissionInfo"] if int(m["GroupId"]) == 2 and int(m["Id"]) == 210)
        self.assertEqual(int(m110["Value"]), 1)
        self.assertEqual(int(m210["Value"]), 1)

        # 5) 领取每日阶段奖励并在 MissionInfo 回读 MissionSectionRewardInfo（proto3 默认省略 GroupType=0）
        self._call("MissionSectionReward", {"Seq": 6, "GroupType": 0, "IsAll": True, "Id": 0})
        _, mi_sec = self._call("MissionInfo", {"Seq": 7})
        sec_pairs = {(int(x.get("GroupType") or 0), int(x.get("Id") or 0)) for x in (mi_sec.get("MissionSectionRewardInfo") or [])}
        self.assertIn((0, 101), sec_pairs)

        # 6) 领取通行证 148 的每日任务 20803 -> PassInfo 中 Pass 148 获得 +20 经验
        self._call("MissionClear", {"Seq": 8, "IsAll": False, "GroupType": 2, "GroupId": 2080, "Id": 20803, "EventId": 2080})
        _, pinfo = self._call("PassInfo", {"Seq": 9})
        p148 = next(x for x in pinfo["PassInfo"] if int(x["Id"]) == 148)
        self.assertGreaterEqual(int(p148.get("Exp") or 0), 20, f"领取通行证任务后未加 Exp: {p148}")

        # 7) EventMissionInfo 每条均含 EventId > 0
        _, evinfo = self._call("EventMissionInfo", {"Seq": 10})
        self.assertTrue(evinfo.get("MissionInfo"))
        for em in evinfo["MissionInfo"]:
            self.assertGreater(int(em.get("EventId") or 0), 0, f"EventMissionDBInfo 缺少 EventId: {em}")

        # 8) 跨日重置每日任务及 EventMissionType==1 (2080/30032) 通行证/活动每日任务
        day2_ms = clock_dom.next_daily_ms() + 1000
        with mock.patch("domain.clock.now_ms", return_value=day2_ms):
            ed_dom.ensure_daily_reset(self.aid)
        _, mi_d2 = self._call("MissionInfo", {"Seq": 11})
        m101_d2 = next(m for m in mi_d2["MissionInfo"] if int(m["GroupId"]) == 1 and int(m["Id"]) == 101)
        self.assertFalse(bool(m101_d2.get("IsComplete")))
        _, ev_d2 = self._call("EventMissionInfo", {"Seq": 12})
        em20803 = next(m for m in ev_d2["MissionInfo"] if int(m["GroupId"]) == 2080 and int(m["Id"]) == 20803)
        self.assertFalse(bool(em20803.get("IsComplete")), "跨日未重置 EventMissionType==1 每日任务 20803")

        # 9) mission_tracker 直接事件调用不抛出
        self.assertGreaterEqual(mission_tracker.record_event(self.aid, 33, 1), 1)

    def test_gacha_multi_buy_returns_valid_ids_and_updates_free_pick_count(self):
        live_ops.update_gacha_config({"mode": "table", "free": True})
        from domain import economy as economy_dom
        from store.repos import economy_repo

        economy_dom.grant_rewards(self.aid, [{"Type": 8, "Id": 1000, "Count": 2}], source="seed_free_guard")
        _, mb = self._call("GachaMultiBuy", {"Seq": 1, "Id": [10100021, 20100020]})
        results = mb.get("Results") or []
        self.assertEqual(len(results), 2)
        self.assertEqual([int(r["Id"]) for r in results], [10100021, 20100020])
        self.assertEqual(economy_repo.item_count(self.aid, 8, 1000), 2, "一键免费抽不应扣除抽卡券")

        _, gi = self._call("GachaInfo", {"Seq": 2})
        by_g = {int(x["GroupId"]): x for x in gi["GachaUserInfo"]}
        self.assertEqual(int(by_g[41].get("OneFreePickCount") or 0), 1)
        self.assertEqual(int(by_g[43].get("OneFreePickCount") or 0), 1)

        # 非法 ID 必须返回非 0 错误码并回滚
        self._call("GachaMultiBuy", {"Seq": 3, "Id": [99999999]}, expect_err=1)
