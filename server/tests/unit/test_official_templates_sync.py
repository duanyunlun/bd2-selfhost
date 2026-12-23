# -*- coding: utf-8 -*-
"""官方运营模板同步工具、live_ops.sync_from_templates 与动态后台数量单元测试（全隔离临时目录）。"""
from __future__ import annotations

import base64
import json
import os
import sys
import tempfile
import unittest

SERVER_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if SERVER_DIR not in sys.path:
    sys.path.insert(0, SERVER_DIR)

import live_ops  # noqa: E402
import protocol  # noqa: E402
import store  # noqa: E402
from domain import progression, slots  # noqa: E402
from templates import templates  # noqa: E402
from tools import sync_official_templates as sot  # noqa: E402


def _enc_env(ep: str, obj: dict, key: str, *, plain: bool = False, packet_code: int = 0) -> str:
    pb = protocol.encode(ep + "Response", obj)
    inner = base64.b64encode(pb)
    if plain:
        data_b64 = base64.b64encode(pb).decode("ascii")
    else:
        padded = protocol.pkcs7_pad(inner) if hasattr(protocol, "pkcs7_pad") else _pkcs7_pad(inner)
        data_b64 = protocol.aes.encrypt(padded, key)
    return json.dumps({
        "packetCode": packet_code,
        "errorType": 0,
        "length": len(inner),
        "data": data_b64,
    })


def _pkcs7_pad(raw: bytes) -> bytes:
    pad = 16 - (len(raw) % 16)
    return raw + bytes([pad]) * pad


class OfficialTemplatesSyncTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = self._tmp.name
        self._orig_ops = os.environ.get("BD2_LIVE_OPS_PATH")
        self._orig_db = os.environ.get("BD2_STATE_DB")
        self._orig_bkp = os.environ.get("BD2_BACKUPS_DIR")
        self._orig_profile_dir = templates.profile_dir
        self._orig_raw_dir = templates.raw_dir

        self.ops_path = os.path.join(self.tmp_dir, "live_ops.json")
        self.db_path = os.path.join(self.tmp_dir, "bd2.sqlite3")
        self.bkp_dir = os.path.join(self.tmp_dir, "backups")
        self.profile_dir = os.path.join(self.tmp_dir, "profile")
        self.templates_dir = os.path.join(self.tmp_dir, "templates")
        os.makedirs(self.profile_dir, exist_ok=True)
        os.makedirs(self.templates_dir, exist_ok=True)

        os.environ["BD2_LIVE_OPS_PATH"] = self.ops_path
        os.environ["BD2_STATE_DB"] = self.db_path
        os.environ["BD2_BACKUPS_DIR"] = self.bkp_dir
        store.DB_PATH = self.db_path
        store.reset_thread_conn()
        store.invalidate_db_init()
        store.init_db(force=True)
        live_ops.reload()

    def tearDown(self):
        templates.profile_dir = self._orig_profile_dir
        templates.raw_dir = self._orig_raw_dir
        templates.reload()
        if self._orig_ops is None:
            os.environ.pop("BD2_LIVE_OPS_PATH", None)
        else:
            os.environ["BD2_LIVE_OPS_PATH"] = self._orig_ops
        if self._orig_db is None:
            os.environ.pop("BD2_STATE_DB", None)
        else:
            os.environ["BD2_STATE_DB"] = self._orig_db
        if self._orig_bkp is None:
            os.environ.pop("BD2_BACKUPS_DIR", None)
        else:
            os.environ["BD2_BACKUPS_DIR"] = self._orig_bkp
        store.reset_thread_conn()
        store.invalidate_db_init()
        live_ops.reload()
        self._tmp.cleanup()

    def test_sync_from_official_trace_whitelist_and_sanitize(self):
        uk = "0123456789abcdef0123456789abcdef"
        trace_dir = os.path.join(self.tmp_dir, "official-20261219-130000")
        os.makedirs(trace_dir, exist_ok=True)
        now_ms = 1800000000000
        end_ms = now_ms + 30 * 86400 * 1000

        events = [
            {
                "kind": "resp", "status": 200,
                "url": "https://api.bd2.pmang.cloud/LoginUser",
                "body": _enc_env("LoginUser", {"UserInfo": {"OwnerIndex": 1, "UserKey": uk}}, protocol.FIXED_KEY, packet_code=1),
            },
            {
                "kind": "resp", "status": 200,
                "url": "https://api.bd2.pmang.cloud/GachaInfo",
                "body": _enc_env("GachaInfo", {
                    "ScheduleInfo": [{"GroupId": 216, "StartTime": now_ms, "EndTime": end_ms}],
                    "StepUpScheduleInfo": [],
                }, uk, packet_code=10),
            },
            {
                "kind": "resp", "status": 200,
                "url": "https://api.bd2.pmang.cloud/EventScheduleInfo",
                "body": _enc_env("EventScheduleInfo", {
                    "EventScheduleInfo": [{"Id": 9991, "EventType": 4, "EventId": 30033, "EventSubId": 0,
                                           "StartDate": now_ms, "EndDate": end_ms, "IsActive": True}],
                }, uk, packet_code=11),
            },
            {
                "kind": "resp", "status": 200,
                "url": "https://api.bd2.pmang.cloud/EventHubInfo",
                "body": _enc_env("EventHubInfo", {
                    "EventHubInfo": [{"Uid": 82, "HubId": 65, "StartTime": now_ms,
                                      "PlayEndTime": end_ms, "EndTime": end_ms, "SettingInfo": []}],
                }, uk, packet_code=12),
            },
            {
                "kind": "resp", "status": 200,
                "url": "https://api.bd2.pmang.cloud/NoticeInfo",
                "body": _enc_env("NoticeInfo", {
                    "NoticeInfo": [{"Id": 15000, "NoticeType": 0, "Title": "Winter 2.41.13 Notice",
                                    "StartTime": now_ms, "EndTime": end_ms, "IsPin": True, "Sort": 1}],
                }, uk, plain=True, packet_code=0),
            },
            {
                "kind": "resp", "status": 200,
                "url": "https://api.bd2.pmang.cloud/Attendance",
                "body": _enc_env("Attendance", {
                    "AttendanceAlwaysInfo": [{"EventScheduleId": 1, "AttendanceGroupId": 119, "AttendanceCount": 7}],
                    "AttendanceLimitInfo": [{"LimitEventScheduleId": 500, "AttendanceLimitInfo": [{"GroupId": 20, "Id": 5}]}],
                    "SubscribeAttendanceInfo": [{"TicketId": 1, "ReservedDate": now_ms}],
                    "AttendanceEventRewardObtainInfo": [{"EventScheduleId": 500, "GroupId": 20, "Id": 5}],
                }, uk, packet_code=20),
            },
            {
                "kind": "resp", "status": 200,
                "url": "https://api.bd2.pmang.cloud/EventExchangeInfo",
                "body": _enc_env("EventExchangeInfo", {
                    "EventExchangeInfo": [{"EventUid": 888, "GroupId": 31, "Page": 3, "KeyCount": 42,
                                           "FreeRemainCount": 2, "FreeResetTime": end_ms}],
                    "EventExchangeRewardInfo": [{"EventUid": 888, "GroupId": 31, "Id": 1, "Count": 5}],
                }, uk, packet_code=21),
            },
            {
                "kind": "resp", "status": 200,
                "url": "https://api.bd2.pmang.cloud/EventMissionInfo",
                "body": _enc_env("EventMissionInfo", {
                    "MissionInfo": [{"GroupId": 30033, "Id": 1, "GroupType": 2, "Value": 99, "IsComplete": True}],
                }, uk, packet_code=22),
            },
            {
                "kind": "resp", "status": 200,
                "url": "https://api.bd2.pmang.cloud/PassInfo",
                "body": _enc_env("PassInfo", {
                    "PassInfo": [{"Id": 153, "Exp": 5000, "ActivePremium1": True}],
                    "PassRewardInfo": [{"PassId": 153, "Id": 1, "Basic": True, "Premium1": True}],
                }, uk, packet_code=23),
            },
            {
                "kind": "resp", "status": 200,
                "url": "https://api.bd2.pmang.cloud/MonsterHuntUserInfo",
                "body": _enc_env("MonsterHuntUserInfo", {
                    "MonsterHuntUserInfo": {
                        "Season": 86, "MonsterHuntId": 80, "Level": 12, "StartHp": 2000000,
                        "HighestFirstTurnDamage": 999999, "SeasonReward": True, "DailyRewardLevel": 12,
                    },
                }, uk, packet_code=24),
            },
            # 敏感个人端点（绝不能落盘）
            {
                "kind": "resp", "status": 200,
                "url": "https://api.bd2.pmang.cloud/CharInfo",
                "body": _enc_env("CharInfo", {"CharInfo": []}, uk, packet_code=30),
            },
            {
                "kind": "resp", "status": 200,
                "url": "https://api.bd2.pmang.cloud/MailInfo",
                "body": _enc_env("MailInfo", {"MailInfo": []}, uk, packet_code=31),
            },
        ]

        with open(os.path.join(trace_dir, "traffic.jsonl"), "w", encoding="utf-8") as f:
            for ev in events:
                f.write(json.dumps(ev) + "\n")

        res = sot.sync_from_official_trace(
            trace_dir,
            profile_dir=self.profile_dir,
            templates_dir=self.templates_dir,
            update_live_ops=False,
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["failed"], [])
        self.assertEqual(res["ignored_non_ops_events"], 3)  # LoginUser, CharInfo, MailInfo

        # 敏感个人端点绝不生成模板
        for bad in ("CharInfo", "MailInfo", "LoginUser"):
            self.assertFalse(os.path.exists(os.path.join(self.profile_dir, f"{bad}.json")))
            self.assertFalse(os.path.exists(os.path.join(self.templates_dir, f"{bad}.bin")))

        # index.json 不得泄露真实 UserKey
        with open(os.path.join(self.templates_dir, "index.json"), encoding="utf-8") as f:
            idx_text = f.read()
        self.assertNotIn(uk, idx_text)

        # 校验脱敏字段归零，且 .bin 与 .json 一致
        with open(os.path.join(self.profile_dir, "Attendance.json"), encoding="utf-8") as f:
            att = json.load(f)
        self.assertEqual(att["AttendanceAlwaysInfo"][0]["AttendanceCount"], 0)
        self.assertEqual(att["AttendanceLimitInfo"][0]["AttendanceLimitInfo"][0]["Id"], 0)
        self.assertEqual(att["SubscribeAttendanceInfo"], [])
        self.assertEqual(att["AttendanceEventRewardObtainInfo"], [])

        with open(os.path.join(self.profile_dir, "EventExchangeInfo.json"), encoding="utf-8") as f:
            ex = json.load(f)
        self.assertEqual(ex["EventExchangeInfo"][0]["Page"], 1)
        self.assertEqual(ex["EventExchangeInfo"][0]["KeyCount"], 0)
        self.assertEqual(ex["EventExchangeRewardInfo"], [])

        with open(os.path.join(self.profile_dir, "EventMissionInfo.json"), encoding="utf-8") as f:
            em = json.load(f)
        self.assertEqual(em["MissionInfo"][0]["Value"], 0)
        self.assertFalse(em["MissionInfo"][0]["IsComplete"])

        with open(os.path.join(self.profile_dir, "PassInfo.json"), encoding="utf-8") as f:
            ps = json.load(f)
        self.assertEqual(ps["PassInfo"], [{"Id": 153, "Exp": 0, "ActivePremium1": False}])
        self.assertEqual(ps["PassRewardInfo"], [])

        with open(os.path.join(self.profile_dir, "MonsterHuntUserInfo.json"), encoding="utf-8") as f:
            mh = json.load(f)
        self.assertEqual(mh["MonsterHuntUserInfo"]["Season"], 86)
        self.assertEqual(mh["MonsterHuntUserInfo"]["MonsterHuntId"], 80)
        self.assertEqual(mh["MonsterHuntUserInfo"]["Level"], 1)
        self.assertEqual(mh["MonsterHuntUserInfo"]["HighestFirstTurnDamage"], 0)
        self.assertFalse(mh["MonsterHuntUserInfo"]["SeasonReward"])

        # 验证 live_ops.sync_from_templates 保留个性化开关与 custom 公告
        live_ops.update_gacha_config({"free": False, "rate_multiplier": 3.5})
        live_ops.save_overrides({"shop_free": True, "unlock_all": True})
        live_ops.save_content_open_config({"unlock_all_features": True})
        live_ops.save_notice_mode("custom")
        live_ops.upsert_notice({"Id": 9999, "Title": "My Custom Notice", "Contents": "keep me"})
        before_notice_ids = [n["Id"] for n in live_ops.get_notice_config()["items"]]

        templates.profile_dir = self.profile_dir
        templates.raw_dir = self.templates_dir
        sync_res = live_ops.sync_from_templates(preserve_custom_notices=True, sync_passes=True)
        ops = sync_res["ops"]
        summary = sync_res["summary"]

        self.assertEqual([b["GroupId"] for b in ops["gacha"]["schedules"]], [216])
        self.assertEqual([h["HubId"] for h in ops["events"]["hubs"]], [65])
        self.assertEqual([e["EventId"] for e in ops["events"]["schedules"]], [30033])
        self.assertEqual(ops["passes"]["active_ids"], [153])
        self.assertTrue(summary["notices_preserved_custom"])
        self.assertEqual([n["Id"] for n in ops["notices"]["items"]], before_notice_ids)
        self.assertIn(9999, before_notice_ids)
        self.assertNotIn(15000, before_notice_ids)
        # 个性化配置完整保留
        self.assertFalse(ops["gacha"]["free"])
        self.assertAlmostEqual(ops["gacha"]["rate_multiplier"], 3.5)
        self.assertTrue(ops["overrides"]["shop_free"])
        self.assertTrue(ops["overrides"]["unlock_all"])
        self.assertTrue(ops["content_open"]["unlock_all_features"])

        # 切换回 template 模式后同步应替换公告
        live_ops.save_notice_mode("template")
        sync_res2 = live_ops.sync_from_templates(preserve_custom_notices=True, sync_passes=True)
        self.assertFalse(sync_res2["summary"]["notices_preserved_custom"])
        self.assertEqual([n["Id"] for n in sync_res2["ops"]["notices"]["items"]], [15000])

    def test_admin_ui_dynamic_counts_and_progression_potential(self):
        with open(os.path.join(SERVER_DIR, "admin_ui.html"), encoding="utf-8") as f:
            html = f.read()
        with open(os.path.join(SERVER_DIR, "admin_assets", "admin.js"), encoding="utf-8") as f:
            js = f.read()
        for stale in ("387 卡池", "387 池", "65套", "193 件服装", "3175 个潜能", "19 款至臻", "593", "1931"):
            self.assertNotIn(stale, html, f"admin_ui.html still contains stale hardcoded string: {stale}")
        self.assertNotIn("1931", js)
        self.assertIn("/admin/ops/sync_templates", js)

        aid = slots.get_active_slot()["id"]
        st = progression.get_progression_status(aid)
        self.assertIn("potential", st["roster"])
        self.assertGreater(st["roster"]["potential"]["total"], 0)
        self.assertIn("fishing_max_level", st["unlocks"])
        self.assertGreaterEqual(st["unlocks"]["fishing_max_level"], 35)

    def test_custom_dirs_and_check_flag_do_not_mutate_live_ops(self):
        from unittest import mock

        live_ops.upsert_gacha_banner({"GroupId": 77777, "Name": "custom-keep"})
        self.assertIn(77777, [b["GroupId"] for b in live_ops.get_all()["gacha"]["schedules"]])
        with open(self.ops_path, "r", encoding="utf-8") as f:
            before_ops = f.read()

        uk = "0123456789abcdef0123456789abcdef"
        trace_dir = os.path.join(self.tmp_dir, "official-20261220-120000")
        os.makedirs(trace_dir, exist_ok=True)
        now_ms = 1800000000000
        events = [
            {
                "kind": "resp", "status": 200,
                "url": "https://api.bd2.pmang.cloud/LoginUser",
                "body": _enc_env("LoginUser", {"UserInfo": {"OwnerIndex": 1, "UserKey": uk}}, protocol.FIXED_KEY, packet_code=1),
            },
            {
                "kind": "resp", "status": 200,
                "url": "https://api.bd2.pmang.cloud/GachaInfo",
                "body": _enc_env("GachaInfo", {
                    "ScheduleInfo": [{"GroupId": 216, "StartTime": now_ms, "EndTime": now_ms + 86400000}],
                    "StepUpScheduleInfo": [],
                }, uk, packet_code=10),
            },
        ]
        with open(os.path.join(trace_dir, "traffic.jsonl"), "w", encoding="utf-8") as f:
            for ev in events:
                f.write(json.dumps(ev) + "\n")

        res = sot.sync_from_official_trace(
            trace_dir,
            profile_dir=self.profile_dir,
            templates_dir=self.templates_dir,
            update_live_ops=True,
        )
        self.assertTrue(res["ok"])
        self.assertIsNone(res["live_ops"])
        with open(self.ops_path, "r", encoding="utf-8") as f:
            after_custom = f.read()
        self.assertEqual(after_custom, before_ops)
        self.assertIn(77777, [b["GroupId"] for b in live_ops.get_all()["gacha"]["schedules"]])

        with mock.patch.object(sys, "argv", ["sync_official_templates.py", "--check", "--sync-live-ops-only"]):
            rc = sot.main()
        self.assertEqual(rc, 0)
        with open(self.ops_path, "r", encoding="utf-8") as f:
            after_check = f.read()
        self.assertEqual(after_check, before_ops)
        self.assertIn(77777, [b["GroupId"] for b in live_ops.get_all()["gacha"]["schedules"]])

    def test_shipped_gacha_template_has_valze_216_and_excludes_text_colliding_banners(self):
        import gamedata
        from domain import gacha as gacha_dom

        gi_json_path = os.path.join(SERVER_DIR, "data", "profile", "GachaInfo.json")
        gi_bin_path = os.path.join(SERVER_DIR, "data", "templates", "GachaInfo.bin")
        with open(gi_json_path, encoding="utf-8") as f:
            gi_json = json.load(f)
        with open(gi_bin_path, "rb") as f:
            gi_bin = protocol.decode("GachaInfoResponse", f.read())

        json_gids = [int(s["GroupId"]) for s in (gi_json.get("ScheduleInfo") or [])]
        bin_gids = [int(s["GroupId"]) for s in (gi_bin.get("ScheduleInfo") or [])]
        self.assertEqual(json_gids, bin_gids)

        gid_set = set(json_gids)
        for required_gid in (216, 212, 214, 189, 183, 44, 46):
            self.assertIn(required_gid, gid_set, f"内置 GachaInfo 模板缺少 {required_gid}")
        for colliding_gid in (215, 185, 59):
            self.assertNotIn(colliding_gid, gid_set, f"内置 GachaInfo 模板不应保留文案撞车旧池 {colliding_gid}")

        self.assertEqual(int(gamedata.gacha_group_row(216)["PickUpItemId"]), 68002)
        _, _, resolved_gid = gacha_dom._resolve_banner_and_table(10100155, 1)
        self.assertEqual(resolved_gid, 216)


if __name__ == "__main__":
    unittest.main()
