# -*- coding: utf-8 -*-
"""Issue #4.1（Type=25 大厅背景/特别视频邮件直发防卡死及旧档自动修复）集成回归测试。"""
from __future__ import annotations

import base64
import json

from tests.fixtures.sandbox import IsolatedTestCase


class TestIssue4MailLobbyDecoFixes(IsolatedTestCase):
    def setUp(self):
        super().setUp()
        from routes import load_routes
        load_routes()
        self.slot = self.env.seed_fresh_account("Issue4测试")
        self.aid = int(self.slot["id"])
        self.owner_index = int(self.slot["owner_index"])
        self.key = str(self.slot["user_key"])

    def _call(
        self,
        endpoint: str,
        payload: dict | None = None,
        *,
        plain_req: bool = False,
        resp_key: str | None = None,
    ) -> tuple[int, dict]:
        import context
        import dispatch
        import protocol
        from routes import Request

        key = self.key
        use_resp_key = protocol.FIXED_KEY if plain_req else (resp_key or key)
        if payload is None:
            body_bytes = b""
        else:
            raw_pb = protocol.encode(f"{endpoint}Request", payload)
            inner_b64 = base64.b64encode(raw_pb).decode("ascii")
            if plain_req:
                body_bytes = inner_b64.encode("ascii")
            else:
                enc_key = protocol.FIXED_KEY if endpoint in protocol.FIXED_KEY_PACKETS else key
                body_bytes = protocol.aes.encrypt(inner_b64, enc_key).encode("ascii")

        req_tpl = self.env.make_request(endpoint, key, account_id=self.aid, owner_index=self.owner_index)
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
        self.assertEqual(err, 0, f"{endpoint} 返回错误: {env}")
        data_b64 = str(env.get("data") or "")
        if not data_b64:
            return err, {}
        if plain_req or endpoint in protocol.PLAIN_PACKETS:
            raw_resp = base64.b64decode(data_b64)
        else:
            dec_key = protocol.FIXED_KEY if endpoint in protocol.FIXED_KEY_PACKETS else use_resp_key
            inner_resp = protocol.strip_pkcs7(protocol.aes.decrypt(data_b64, dec_key))
            raw_resp = base64.b64decode(inner_resp.strip())
        return err, protocol.decode(f"{endpoint}Response", raw_resp)

    def test_1_send_admin_mail_direct_grants_lobby_deco_without_inserting_mail(self):
        from domain import mail_shop as mail_dom
        from store.repos import economy_repo, mail_mission_repo

        # 纯 Type=25 (阿尔卡迪亚（白天）, Id=2067) -> 改为直接发放至背包，不落 player_mail
        res = mail_dom.send_admin_mail(self.aid, {
            "title": "补给：阿尔卡迪亚（白天） x1",
            "items": [{"Type": 25, "Id": 2067, "Count": 1}],
        })
        self.assertTrue(res.get("ok"))
        self.assertTrue(res.get("direct_only"))
        self.assertEqual(int(res.get("direct_granted") or 0), 1)
        self.assertIn("直发", str(res.get("notice") or ""))
        self.assertEqual(economy_repo.item_count(self.aid, 25, 2067), 1)
        self.assertEqual(len(mail_mission_repo.list_all_mails(self.aid)), 0)

        # 重复直发幂等，不重复堆叠 Type=25
        res_dup = mail_dom.send_admin_mail(self.aid, {
            "title": "重复：阿尔卡迪亚（白天）",
            "items": [{"Type": 25, "Id": 2067, "Count": 1}],
        })
        self.assertTrue(res_dup.get("ok"))
        self.assertEqual(economy_repo.item_count(self.aid, 25, 2067), 1)

        # 混合发送 Type=25 + Type=4 金币 -> Type=25 直发，邮件仅保留 Type=4
        res_mix = mail_dom.send_admin_mail(self.aid, {
            "title": "混合补给",
            "items": [
                {"Type": 25, "Id": 2068, "Count": 1},
                {"Type": 4, "Id": 0, "Count": 500},
            ],
        })
        self.assertTrue(res_mix.get("ok"))
        self.assertEqual(int(res_mix.get("direct_granted") or 0), 1)
        self.assertIn("直发", str(res_mix.get("notice") or ""))
        self.assertEqual(economy_repo.item_count(self.aid, 25, 2068), 1)

        _, mi = self._call("MailInfo", {"Seq": 1, "StartInvenIndex": 0, "SelectCount": 100})
        mails = mi.get("MailInfo") or []
        self.assertEqual(len(mails), 1)
        self.assertEqual(list(mails[0].get("ItemType") or []), [4])
        self.assertEqual(list(mails[0].get("ItemCount") or []), [500])

        # 直接调用 enqueue_mail 传入 Type=25 也必须拦截
        with self.assertRaises(ValueError):
            mail_dom.enqueue_mail(self.aid, [{"Type": 25, "Id": 2069, "Count": 1}])

    def test_2_legacy_stuck_lobby_deco_mails_filtered_readonly_and_repaired_on_login(self):
        import time
        from store.repos import account_repo, economy_repo, mail_mission_repo

        now = int(time.time() * 1000)
        exp = now + 7 * 86400 * 1000

        # 模拟旧版 1.3.2 存档遗留：
        # 1) 未读纯 Type=25 邮件（阿尔卡迪亚（白天） 2067）
        # 2) 未读混合邮件（Type=25 Id=2069 + Type=3 Id=0 x100 钻石）
        # 3) 已领取历史邮件中残留 Type=25 Id=2070（历史页同样会调用 MailLoopScrollItem 崩溃）
        idx1 = account_repo.next_inven_index(self.aid)
        idx2 = account_repo.next_inven_index(self.aid)
        idx3 = account_repo.next_inven_index(self.aid)
        mail_mission_repo.insert_mail(self.aid, {
            "InvenIndex": idx1, "Type": 2, "MailId": 0,
            "SenderText": "自建服管理台", "TitleText": "阿尔卡迪亚（白天）",
            "MessageText": "旧档卡死邮件", "RewardExpireTime": exp,
            "ItemType": [25], "ItemId": [2067], "ItemCount": [1],
            "IsOpen": False, "OpenTime": 0, "CreateTime": now, "HistoryDeleteTime": 0, "IsCash": False,
        })
        mail_mission_repo.insert_mail(self.aid, {
            "InvenIndex": idx2, "Type": 2, "MailId": 0,
            "SenderText": "自建服管理台", "TitleText": "混合旧档邮件",
            "MessageText": "含背景与钻石", "RewardExpireTime": exp,
            "ItemType": [25, 3], "ItemId": [2069, 0], "ItemCount": [1, 100],
            "IsOpen": False, "OpenTime": 0, "CreateTime": now, "HistoryDeleteTime": 0, "IsCash": False,
        })
        mail_mission_repo.insert_mail(self.aid, {
            "InvenIndex": idx3, "Type": 2, "MailId": 0,
            "SenderText": "自建服管理台", "TitleText": "已领历史背景邮件",
            "MessageText": "历史残留", "RewardExpireTime": exp,
            "ItemType": [25], "ItemId": [2070], "ItemCount": [1],
            "IsOpen": True, "OpenTime": now, "CreateTime": now, "HistoryDeleteTime": exp, "IsCash": False,
        })

        # 修复前直接查 MailInfo / MailHistoryInfo：只读投影必须已经过滤掉所有 Type=25 附件，避免崩溃且不写库
        _, mi_before = self._call("MailInfo", {"Seq": 1, "StartInvenIndex": 0, "SelectCount": 100})
        before_active = mi_before.get("MailInfo") or []
        self.assertEqual(len(before_active), 1)
        self.assertEqual(int(before_active[0]["InvenIndex"]), idx2)
        self.assertEqual(list(before_active[0].get("ItemType") or []), [3])

        _, mh_before = self._call("MailHistoryInfo", {"Seq": 2, "StartInvenIndex": 0, "SelectCount": 20})
        self.assertEqual(len(mh_before.get("MailInfo") or []), 0)
        self.assertEqual(len(mail_mission_repo.list_all_mails(self.aid)), 3, "只读接口不得修改数据库")

        # LoginUser 触发自动迁移：补发未读 Type=25 (2067, 2069)，剔除混合邮件的 Type=25，删除纯 Type=25 未读与历史邮件
        self._call("LoginUser", {"AccessToken": "", "UserOs": 1, "Version": "2.40.16"})

        self.assertEqual(economy_repo.item_count(self.aid, 25, 2067), 1)
        self.assertEqual(economy_repo.item_count(self.aid, 25, 2069), 1)
        self.assertEqual(economy_repo.item_count(self.aid, 25, 2070), 0, "已打开的历史邮件不再重复补发")

        all_after = mail_mission_repo.list_all_mails(self.aid)
        self.assertEqual(len(all_after), 1)
        self.assertEqual(int(all_after[0]["InvenIndex"]), idx2)
        self.assertEqual(list(all_after[0]["ItemType"]), [3])
        self.assertEqual(list(all_after[0]["ItemId"]), [0])
        self.assertEqual(list(all_after[0]["ItemCount"]), [100])

        # 登录后领取该混合邮件钻石，历史记录同样干净无 Type=25
        self._call("MailOpen", {"Seq": 3, "InvenIndex": [idx2]})
        _, mh_after = self._call("MailHistoryInfo", {"Seq": 4, "StartInvenIndex": 0, "SelectCount": 20})
        hist_after = mh_after.get("MailInfo") or []
        self.assertEqual(len(hist_after), 1)
        self.assertEqual(list(hist_after[0].get("ItemType") or []), [3])


if __name__ == "__main__":
    import unittest
    unittest.main()
