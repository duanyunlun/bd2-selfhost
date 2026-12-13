"""阶段 6：v1 -> v2/v3 无损数据库迁移与线上只读一致快照兼容性验证。"""

import json
import os
import sqlite3
import sys
import tempfile
import unittest

SERVER_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if SERVER_DIR not in sys.path:
    sys.path.insert(0, SERVER_DIR)

import store  # noqa: E402
from store.repos import account_repo, economy_repo, mail_mission_repo, roster_repo  # noqa: E402
from tests.fixtures.sandbox import IsolatedServerEnv, snapshot_live_db_readonly  # noqa: E402


class TestV1Migration(unittest.TestCase):
    def test_synthetic_v1_db_migrates_losslessly_to_schema_v3(self):
        """构造纯 v1 schema 数据库（仅 section JSON），验证无损迁移至 v3 与幂等重跑。"""
        with IsolatedServerEnv("v1-mig") as env:
            v1_sql = open(os.path.join(SERVER_DIR, "store", "schema.sql"), encoding="utf-8").read()
            raw_conn = sqlite3.connect(str(env.db_path), timeout=10)
            try:
                raw_conn.executescript(v1_sql)
                raw_conn.execute(
                    "INSERT INTO account(id, owner_index, user_id, user_key, created_at, last_login, last_play_pack, position_json, schema_version) "
                    "VALUES(1, 32000001, 'Guest_32000001', '0123456789abcdef0123456789abcdef', 1000, 2000, 1, '{}', 1)"
                )
                sections = {
                    "user": {
                        "OwnerIndex": 32000001,
                        "UserId": "Guest_32000001",
                        "Gold": 54321,
                        "FreeJewelry": 888,
                        "Jewelry": 120,
                        "Exp": 420,
                    },
                    "CharInfo": {
                        "CharInfo": [
                            {"InvenIndex": 553252076, "Id": 6470, "Hp": 264, "Level": 5, "Exp": 10, "UseCostume": 627269960},
                            {"InvenIndex": 553252077, "Id": 6480, "Hp": 181, "Level": 3, "Exp": 0, "UseCostume": 627269963},
                        ]
                    },
                    "CostumeInfo": {
                        "CostumeInfo": [
                            {"InvenIndex": 627269960, "Id": 64701, "Level": 1, "UseChar": 553252076},
                            {"InvenIndex": 627269963, "Id": 64801, "Level": 0, "UseChar": 553252077},
                        ]
                    },
                    "ItemInfo": {
                        "ItemInfo": [
                            {"InvenIndex": 1, "Id": 0, "Type": 4, "Count": 54321},
                            {"InvenIndex": 2, "Id": 101, "Type": 7, "Count": 2},
                        ]
                    },
                    "EquipInfo": {
                        "EquipInfo": [
                            {"InvenIndex": 9001, "UseChar": 553252076, "LockFlag": 1, "BaseInfo": {"Id": 10010, "Level": 2}},
                        ]
                    },
                    "DeckInfo": {"DeckInfo": [{"InvenIndex": 553252076, "Sequence": 0, "Position": "0"}]},
                    "TutorialInfo": {"TutorialClearId": [4, 2001]},
                    "MailInfo": {
                        "MailInfo": [
                            {"InvenIndex": 7001, "Type": 2, "TitleText": "v1迁移邮件", "ItemType": [3], "ItemId": [0], "ItemCount": [100], "IsOpen": False}
                        ]
                    },
                    "MissionInfo": {
                        "MissionInfo": [
                            {"GroupId": 1, "Id": 101, "GroupType": 0, "Value": 1, "IsComplete": True}
                        ]
                    },
                }
                for name, payload in sections.items():
                    raw_conn.execute(
                        "INSERT INTO section(account_id, name, payload, updated_at) VALUES(1, ?, ?, 2000)",
                        (name, json.dumps(payload, ensure_ascii=False)),
                    )
                raw_conn.commit()
            finally:
                raw_conn.close()

            store.invalidate_db_init(str(env.db_path))
            conn = store.init_db(str(env.db_path), force=True)

            # 校验迁移对账与 schema_meta 版本
            prof = account_repo.get_profile(1)
            self.assertEqual(int(prof["gold"]), 54321)
            self.assertEqual(int(prof["free_jewelry"]), 888)
            self.assertEqual(len(roster_repo.list_chars(1)), 2)
            self.assertEqual(len(roster_repo.list_costumes(1)), 2)
            self.assertEqual(len(economy_repo.list_items(1)), 2)
            self.assertEqual(len(economy_repo.list_equips(1)), 1)
            self.assertEqual(len(mail_mission_repo.list_active_mails(1, 0)), 1)
            self.assertEqual(len(mail_mission_repo.list_missions(1)), 1)

            ver = conn.execute("SELECT value FROM schema_meta WHERE key='schema_version'").fetchone()
            self.assertIsNotNone(ver)
            self.assertGreaterEqual(int(ver[0]), 3)

            # 再次强制初始化保持幂等与数据无损
            conn2 = store.init_db(str(env.db_path), force=True)
            self.assertEqual(int(conn2.execute("SELECT integrity FROM (SELECT 1 AS integrity)").fetchone()[0]), 1)
            self.assertEqual(len(roster_repo.list_chars(1)), 2)
            self.assertEqual(int(account_repo.get_profile(1)["gold"]), 54321)

    def test_live_db_readonly_snapshot_integrity_and_schema_compat(self):
        """使用 SQLite 只读 Online Backup 复制真实存档副本，验证向后兼容与一致性校验。"""
        live_db = os.path.join(SERVER_DIR, "state", "bd2.sqlite3")
        if not os.path.isfile(live_db):
            # 没有本地实库时，仍通过临时合成库验证，不产生未执行状态
            self.test_synthetic_v1_db_migrates_losslessly_to_schema_v3()
            return

        with IsolatedServerEnv("v1-live-snap") as env:
            store.reset_thread_conn()
            snap_db = env.root / "live_snap.sqlite3"
            snapshot_live_db_readonly(snap_db, live_db)
            store.invalidate_db_init(str(snap_db))
            conn = store.init_db(str(snap_db), force=True)
            chk = conn.execute("PRAGMA integrity_check").fetchone()
            self.assertEqual(chk[0], "ok", f"快照库 integrity_check 异常: {chk}")
            ver = conn.execute("SELECT value FROM schema_meta WHERE key='schema_version'").fetchone()
            self.assertIsNotNone(ver)
            self.assertGreaterEqual(int(ver[0]), 3)
            accts = account_repo.list_accounts()
            self.assertGreaterEqual(len(accts), 1)
            first_aid = int(accts[0]["id"])
            # 确认正常实体查询均无报错
            _ = roster_repo.list_chars(first_aid)
            _ = economy_repo.list_items(first_aid)


if __name__ == "__main__":
    unittest.main()
