# -*- coding: utf-8 -*-
"""阶段 3 复现测试：只读 Projector 零写库、物品路由不混官方模板、换装清除旧穿戴标记。"""
from __future__ import annotations

from tests.fixtures.sandbox import IsolatedTestCase


class TestSsotProjectors(IsolatedTestCase):
    def test_readonly_projectors_perform_zero_db_writes(self):
        import projectors
        import store
        from store.repos import world_repo

        slot = self.env.seed_fresh_account("纯读投影")
        aid = int(slot["id"])
        # 先构造缺失 pack_1 的存档状态，确认投影只读查询不执行写库副作用
        conn = store.get_conn()
        with store.uow.tx() as c:
            c.execute("DELETE FROM pack_state WHERE account_id=? AND pack_id=1", (aid,))
        conn.commit()
        before_changes = conn.total_changes

        projectors.project_costume_info(aid)
        projectors.project_item_info(aid)
        projectors.project_deck_info(aid)
        projectors.project_pack_info(aid)

        self.assertEqual(
            conn.total_changes,
            before_changes,
            "只读 Projector 在查询期间执行了写库副作用（破坏了纯读语义与事务隔离）！",
        )

    def test_item_routes_do_not_inflate_with_template_data(self):
        import context
        import dispatch
        from store.repos import economy_repo

        slot = self.env.seed_fresh_account("零模板混入")
        aid = int(slot["id"])
        owner = int(slot["owner_index"])
        key = str(slot["user_key"])

        # 清空玩家全部钓鱼饵料/鱼竿后查询 FishingItemInfo，不得叠加官方模板里的虚假数量
        for it in economy_repo.list_items(aid):
            if int(it.get("Type") or 0) in (57, 58):
                economy_repo.consume_item_by_inven(aid, int(it["InvenIndex"]), int(it.get("Count") or 1))

        req = self.env.make_request("FishingItemInfo", key, account_id=aid, owner_index=owner)
        with context.use_context(req.ctx):
            resp = dispatch.handle("FishingItemInfo", req)
        _, obj = self.env.decode_response("FishingItemInfo", key, resp)
        self.assertEqual(obj.get("ItemInfo") or [], [], "FishingItemInfo 混入了官方成熟账号模板饵料！")

    def test_use_costume_clears_previous_costume_use_char(self):
        from domain import economy as economy_dom
        from domain import roster as roster_dom
        from store.repos import roster_repo

        slot = self.env.seed_fresh_account("换装清理")
        aid = int(slot["id"])
        ch = roster_repo.list_chars(aid)[0]
        c_inv = int(ch["InvenIndex"])
        # 给主角发两件可穿戴服装（如已有第 1 件，再构造第 2 件服装）
        existing_cos = [c for c in roster_repo.list_costumes(aid) if int(c.get("UseChar") or 0) == c_inv]
        self.assertTrue(existing_cos)
        old_cos_inv = int(existing_cos[0]["InvenIndex"])

        new_cos_inv = old_cos_inv + 50000
        roster_repo.upsert_costume(aid, {
            **existing_cos[0],
            "InvenIndex": new_cos_inv,
            "Id": int(existing_cos[0]["Id"]) + 1000,
            "UseChar": 0,
        })
        roster_dom.use_costume(aid, [{"CharIndex": c_inv, "CostumeIndex": new_cos_inv}])
        old_after = roster_repo.get_costume(aid, old_cos_inv)
        self.assertEqual(int(old_after.get("UseChar") or 0), 0, "roster.use_costume 换装后旧服装仍残留 UseChar！")
