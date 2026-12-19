# -*- coding: utf-8 -*-
"""Issue #4 后续修复回归测试：废弃大厅条目 211、钓鱼等级上限 35、ScheduleInfo 多周期滚动与 DailyChallengeInfo。"""
from __future__ import annotations

import json
import os
from unittest import mock

from tests.fixtures.sandbox import IsolatedTestCase


def _make_req(endpoint: str, key: str, body: dict | None = None):
    import base64
    import protocol
    from routes import Request

    raw_body = b""
    if body is not None:
        raw = protocol.encode(endpoint + "Request", body)
        inner = base64.b64encode(raw).decode("ascii")
        raw_body = protocol.aes.encrypt(inner, key).encode("ascii")
    return Request(
        method="PUT",
        path="/" + endpoint,
        endpoint=endpoint,
        headers={},
        body=raw_body,
        session_token="test-token",
        user={"UserKey": key},
    )


def _decode_resp(endpoint: str, resp, key: str) -> dict:
    import base64
    import protocol

    env = json.loads(resp.body.decode("utf-8"))
    assert env.get("errorType", 0) == 0, f"{endpoint} returned error: {env}"
    data = env.get("data") or ""
    if not data:
        return {}
    if key:
        try:
            inner = protocol.aes.decrypt(data, key)
            raw = base64.b64decode(inner.strip())
        except Exception:
            raw = base64.b64decode(data)
    else:
        raw = base64.b64decode(data)
    return protocol.decode(endpoint + "Response", raw) if raw else {}


class TestIssue4DailyLobbyFixes(IsolatedTestCase):
    def setUp(self):
        super().setUp()
        self.acct = self.env.seed_fresh_account("Issue4修复测试")
        self.aid = int(self.acct["id"])
        self.owner = int(self.acct["owner_index"])
        self.uid = str(self.acct["user_id"])
        self.key = str(self.acct["user_key"])

    def _login(self):
        import protocol
        from routes import ROUTES

        req = _make_req("LoginUser", protocol.FIXED_KEY, {})
        # _resolve_login_account looks up by accessToken/owner; patch cleanly to return our account
        with mock.patch("routes.auth._resolve_login_account", return_value=self.acct):
            resp = ROUTES["LoginUser"](req)
        return _decode_resp("LoginUser", resp, protocol.FIXED_KEY)

    def test_bug_a_excludes_unshipped_lobby_211_and_cleans_legacy_save(self):
        import gamedata
        from domain import progression
        from store.repos import account_repo, economy_repo
        from store.uow import UnitOfWork

        self.assertIn(211, gamedata.unshipped_lobby_setting_ids())
        cosmetic_lobby_ids = {
            int(r["Id"])
            for r in gamedata.mail_catalog_items("cosmetic")
            if int(r.get("Type") or 0) == 25
        }
        self.assertNotIn(211, cosmetic_lobby_ids)
        prog_lobby_ids = {
            int(r["Id"])
            for r in gamedata.progression_cosmetic_catalog()["lobby"]
        }
        self.assertNotIn(211, prog_lobby_ids)

        progression.max_cosmetics(self.aid, {"lobby": True})
        owned = {it["Id"] for it in economy_repo.list_items(self.aid) if it["Type"] == 25 and it["Count"] > 0}
        self.assertNotIn(211, owned)
        self.assertIn(210, owned)
        self.assertIn(212, owned)

        # 模拟老存档已持有 211，验证 LoginUser 自动清理且保留 210 / 212
        with UnitOfWork(self.aid):
            economy_repo.add_item(
                self.aid, 25, 211, 1,
                next_inven_fn=lambda: account_repo.next_inven_index(self.aid),
            )
        self.assertEqual(economy_repo.item_count(self.aid, 25, 211), 1)

        self._login()

        self.assertEqual(economy_repo.item_count(self.aid, 25, 211), 0)
        self.assertGreater(economy_repo.item_count(self.aid, 25, 210), 0)
        self.assertGreater(economy_repo.item_count(self.aid, 25, 212), 0)

    def test_bug_b_fishing_level_capped_to_35_and_repairs_legacy_save(self):
        import gamedata
        from domain import progression, side_fishing_ib
        from store import repo

        max_lv = gamedata.fishing_char_max_level()
        self.assertEqual(max_lv, 35)
        max_boat = int(gamedata.fishing_unlock_catalog()["boat_max_level"])
        self.assertEqual(max_boat, 5)

        progression.max_unlocks(self.aid, {"fishing_max": True})
        st = repo.get_section(self.aid, side_fishing_ib.SEC_FISHING)
        self.assertEqual(st["level"], 35)
        self.assertEqual(st["exp"], 0)
        self.assertEqual(st["boat_level"], 5)

        # 模拟老存档被写成 Lv.50 / exp=999 / boat_level=9
        st["level"] = 50
        st["exp"] = 999
        st["boat_level"] = 9
        repo.save_section(self.aid, side_fishing_ib.SEC_FISHING, st)

        self._login()

        repaired = repo.get_section(self.aid, side_fishing_ib.SEC_FISHING)
        self.assertEqual((repaired["level"], repaired["exp"], repaired["boat_level"]), (35, 0, 5))

        info = side_fishing_ib.fishing_info(self.aid)["FishInfo"]
        self.assertEqual((info["Level"], info["Exp"], info["BoatLevel"]), (35, 0, 5))

        trap = side_fishing_ib.fishing_trap_info(self.aid)
        self.assertEqual((trap["AfterLevel"], trap["AfterExp"], trap["TotalAddExp"]), (35, 0, 0))

        # 再次加经验或领取渔笼升级船只，不能越界
        lv, exp = side_fishing_ib._add_fish_exp(repaired, 99999)
        self.assertEqual((lv, exp), (35, 0))
        claimed = side_fishing_ib.fishing_trap_claim(self.aid, upgrade_boat=True)
        self.assertEqual(claimed["Level"], 5)
        self.assertEqual(claimed["FishingLevel"], 35)
        self.assertEqual(claimed["FishingExp"], 0)
        self.assertEqual(claimed["TotalAddExp"], 0)

    def test_bug_c_schedule_info_multi_period_alignment_and_daily_challenge_info(self):
        import gamedata
        from routes import ROUTES, schedule as rs
        from templates import templates

        base_now = int((templates.obj("ScheduleInfo") or {})["ScheduleInfo"][0]["CurrentSeason"]["EndTime"])
        col_max_season = max(
            int(r["Id"])
            for r in gamedata._load_jsonl(os.path.join(gamedata.COMMON_TABLE_DIR, "ColosseumSeasonTable.jsonl"))
        )
        ib_max_season = max(
            int(r["Id"])
            for r in gamedata._load_jsonl(os.path.join(gamedata.COMMON_TABLE_DIR, "IBSeasonTable.jsonl"))
        )
        for label, fake_now in (
            ("base+13d", base_now + 13 * 86_400_000),
            ("base+60d", base_now + 60 * 86_400_000),
            ("base+400d", base_now + 400 * 86_400_000),
        ):
            with mock.patch.object(rs, "now_ms", return_value=fake_now):
                resp = ROUTES["ScheduleInfo"](_make_req("ScheduleInfo", self.key))
            obj = _decode_resp("ScheduleInfo", resp, self.key)
            calc_ms = int(obj.get("ScheduleCalculateMileSeconds") or rs.DEFAULT_CALC_MS)
            for item in obj.get("ScheduleInfo") or []:
                cid = int(item["ContentId"])
                cur = item.get("CurrentSeason") or {}
                nxt = item.get("NextSeason") or {}
                c_start, c_end = rs._signed(cur.get("StartTime")), rs._signed(cur.get("EndTime"))
                if c_end >= rs.INF_THRESHOLD:
                    continue
                self.assertTrue(
                    c_start <= fake_now < c_end,
                    f"{label} cid={cid}: current window [{c_start}, {c_end}) does not cover now={fake_now}",
                )
                n_start, n_end = rs._signed(nxt.get("StartTime")), rs._signed(nxt.get("EndTime"))
                if 0 < n_start < rs.INF_THRESHOLD and int(nxt.get("Season") or 0) < 999999:
                    self.assertGreater(
                        n_start, c_end + calc_ms,
                        f"{label} cid={cid}: next start {n_start} must be > cur end + calc {c_end + calc_ms}",
                    )
                    self.assertGreater(n_end, n_start, f"{label} cid={cid}: next end must be > next start")
                if cid == 8:
                    self.assertLessEqual(int(cur["Season"]), col_max_season)
                if cid == 9:
                    self.assertLessEqual(int(cur["Season"]), ib_max_season)

        dc_resp = ROUTES["DailyChallengeInfo"](_make_req("DailyChallengeInfo", self.key))
        dc = _decode_resp("DailyChallengeInfo", dc_resp, self.key)
        for key in ("Pvp", "Colosseum", "MonsterHunt", "GuildRaid", "RogueLike", "TacticsBingo", "Ib", "EvilCastle", "TotalWar"):
            self.assertIn(key, dc, f"DailyChallengeInfoResponse 缺少字段 {key}")
        self.assertGreaterEqual(int(dc["Pvp"]["Vp"]), 0)
        self.assertGreaterEqual(int(dc["Colosseum"]["Vp"]), 0)
        self.assertTrue(len(dc["Ib"]["SeasonDungeonId"]) > 0)
        self.assertEqual(int(dc["TacticsBingo"]["TotalStageCount"]), 25)
