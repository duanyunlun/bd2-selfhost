# -*- coding: utf-8 -*-
"""阶段 2 复现测试：多账号会话隔离、全局 player.data 退役、登出/改密注销与日志隔离。"""
from __future__ import annotations

import json
import threading
import time
import urllib.request
from http.server import ThreadingHTTPServer

from tests.fixtures.sandbox import IsolatedTestCase


class TestMultiAccountIsolation(IsolatedTestCase):
    def test_global_player_data_does_not_leak_across_accounts_on_routes(self):
        import context
        import dispatch
        import protocol
        from state.player import player
        from store.repos import account_repo

        a = self.env.seed_fresh_account("账号A", activate=True)
        b = self.env.seed_fresh_account("账号B", activate=False)
        aid_a, aid_b = int(a["id"]), int(b["id"])
        owner_a, owner_b = int(a["owner_index"]), int(b["owner_index"])
        key_a, key_b = str(a["user_key"]), str(b["user_key"])

        # 污染全局 player.data["progress"] / section —— 不应影响按 RequestContext 访问的账号
        player.load()
        player.data["progress"] = {
            "achievement_values": {"1": 999999},
            "pass_exp": {"1": 88888},
        }
        # 给账号 A/B 各自不同的 Achievement/PassInfo 数据
        from store import repo as legacy_repo
        legacy_repo.save_section(aid_a, "AchievementInfo", {"AchievementInfo": [{"GroupId": 1, "Value": 10}]})
        legacy_repo.save_section(aid_b, "AchievementInfo", {"AchievementInfo": [{"GroupId": 1, "Value": 20}]})
        legacy_repo.save_section(aid_a, "PassInfo", {"PassInfo": [{"Id": 1, "Exp": 111, "ActivePremium1": False}], "PassRewardInfo": []})
        legacy_repo.save_section(aid_b, "PassInfo", {"PassInfo": [{"Id": 1, "Exp": 222, "ActivePremium1": False}], "PassRewardInfo": []})

        req_a = self.env.make_request("AchievementInfo", key_a, account_id=aid_a, owner_index=owner_a)
        with context.use_context(req_a.ctx):
            resp_a = dispatch.handle("AchievementInfo", req_a)
        _env_a, ach_a = self.env.decode_response("AchievementInfo", key_a, resp_a)
        self.assertEqual(int(ach_a["AchievementInfo"][0]["Value"]), 10, "全局 player.data 覆写了账号 A 成就进度！")

        req_b = self.env.make_request("PassInfo", key_b, account_id=aid_b, owner_index=owner_b)
        with context.use_context(req_b.ctx):
            resp_b = dispatch.handle("PassInfo", req_b)
        _env_b, pass_b = self.env.decode_response("PassInfo", key_b, resp_b)
        row_b = next(x for x in pass_b["PassInfo"] if int(x["Id"]) == 1)
        self.assertEqual(int(row_b["Exp"]), 222, "全局 player.data 覆写了账号 B 通行证经验！")

        # 确认 player.account_id 优先随 RequestContext 切换而不是锁死全局缓存
        with context.use_context(req_b.ctx):
            self.assertEqual(player.account_id, aid_b)
            self.assertEqual(player.owner_index, owner_b)

    def test_switch_slot_does_not_kick_other_accounts_sessions_and_invalid_cookie_rejected(self):
        import app
        from domain import auth_accounts as auth_dom
        from domain import slots
        from routes import load_routes
        from state.store import store
        from store.repos import account_repo

        load_routes()
        adm_slot = self.env.seed_fresh_account("Admin主力", activate=True)
        adm_2 = slots.create_fresh_slot("Admin小号")
        u_bob = auth_dom.register_user("bob_iso", "bobpass123", role="player")
        bob_aid = int(u_bob["account_id"])
        bob_acct = account_repo.get_account_by_id(bob_aid)

        # 为 Admin 主力槽位与 Bob 槽位分别签发游戏 Cookie
        tok_adm = store.new_session(store.user_for_account(adm_slot))
        tok_bob = store.new_session(store.user_for_account(bob_acct))

        # Admin 切到 Admin小号：只能踢受影响旧槽位，绝不能踢 Bob 的会话！
        slots.switch_slot(int(adm_2["id"]))
        self.assertIsNotNone(store.user_by_session(tok_bob), "switch_slot 全局清除了所有玩家的游戏会话！")

        # 启动真实 HTTP 服务器验证 Cookie 严格校对 + LogoutUser 撤消会话
        srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        try:
            def put_ep(ep: str, cookie: str | None = None):
                req = urllib.request.Request(f"{base}/{ep}", data=b"", method="PUT")
                if cookie:
                    req.add_header("Cookie", f"s={cookie}")
                with urllib.request.urlopen(req, timeout=5) as r:
                    return json.loads(r.read().decode("utf-8"))

            # 1) 携带伪造/失效/已踢 Cookie 不得静默回退至 Admin 槽位！
            bad_env = put_ep("UserInfo", cookie="stale_invalid_cookie_999")
            self.assertNotEqual(bad_env.get("errorType"), 0, "无效 Cookie 访问竟回退到了当前 Admin 槽位！")

            # 2) 无 Cookie 单机直连仍保持兼容返回 errorType=0
            anon_env = put_ep("ServerNowTime", cookie=None)
            self.assertEqual(anon_env.get("errorType"), 0)

            # 3) Bob 有效 Cookie 正常，调用 LogoutUser 后该会话必须立即失效
            ok_env = put_ep("UserInfo", cookie=tok_bob)
            self.assertEqual(ok_env.get("errorType"), 0)

            logout_env = put_ep("LogoutUser", cookie=tok_bob)
            self.assertEqual(logout_env.get("errorType"), 0)
            after_logout = put_ep("UserInfo", cookie=tok_bob)
            self.assertNotEqual(after_logout.get("errorType"), 0, "LogoutUser 未撤销会话 Cookie！")
        finally:
            srv.shutdown()
            srv.server_close()

    def test_session_ttl_change_password_and_custom_logs_isolation(self):
        from domain import auth_accounts as auth_dom
        from domain import cheats as cheats_dom
        from state.store import store
        from store.repos import auth_repo

        a = self.env.seed_fresh_account("日志A")
        b = self.env.seed_fresh_account("日志B")
        ua = store.user_for_account(a)
        tok_expired = store.new_session(ua, ttl_ms=-1000)
        self.assertIsNone(store.user_by_session(tok_expired), "已过期游戏会话未被拒绝！")

        # 改密应撤销既有 Web 会话
        u = auth_dom.register_user("pwuser", "oldpass123")
        sid = auth_dom.create_web_session(int(u["id"]))
        self.assertIsNotNone(auth_repo.get_session(sid))
        auth_dom.change_password(int(u["id"]), "oldpass123", "newpass456")
        self.assertIsNone(auth_repo.get_session(sid), "change_password 后旧 Web 会话未撤销！")

        # client_custom_log 按账号隔离
        cheats_dom.clear_client_custom_logs()
        cheats_dom.record_client_custom_log(int(a["id"]), "secret_A")
        cheats_dom.record_client_custom_log(int(b["id"]), "secret_B")
        logs_a = cheats_dom.list_client_custom_logs(50, account_id=int(a["id"]))
        self.assertEqual([x["log_data"] for x in logs_a], ["secret_A"])
        cheats_dom.clear_client_custom_logs(account_id=int(a["id"]))
        logs_b = cheats_dom.list_client_custom_logs(50, account_id=int(b["id"]))
        self.assertEqual([x["log_data"] for x in logs_b], ["secret_B"])
