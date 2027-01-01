# -*- coding: utf-8 -*-
"""管理台「装备编辑」回归测试：就地修改、合法性校验、并发保护。"""
from __future__ import annotations

from tests.fixtures.sandbox import IsolatedTestCase


class TestGearEditor(IsolatedTestCase):
    INVEN = 910001

    def setUp(self):
        super().setUp()
        import gamedata
        from store.repos import economy_repo, roster_repo

        self.aid = int(self.env.seed_fresh_account("GearTester")["id"])
        self.char = int(roster_repo.list_chars(self.aid)[0]["InvenIndex"])
        eid = next(i for i in range(1, 200000) if len((gamedata.equip_row(i) or {}).get("SubOptionGroupId") or []) == 3)
        economy_repo.upsert_equip(self.aid, {
            "InvenIndex": self.INVEN, "UseChar": self.char, "BaseInfo": gamedata.ensure_equip_base({"Id": eid})})

    def _piece(self) -> dict:
        from domain import gear_editor
        chars = gear_editor.list_equipped(self.aid)["chars"]
        return next(g for c in chars for g in c["gear"] if g["inven"] == self.INVEN)

    def _edit(self, piece: dict, **want) -> dict:
        from domain import gear_editor
        before = {k: piece[k] for k in ("level", "main", "sub", "ranks")}
        return gear_editor.edit_equipped(
            self.aid, {"inven": self.INVEN, "char": self.char, "before": before, **{**before, **want}})

    def test_edit_in_place_keeps_wearer_and_inventory(self):
        from store.repos import economy_repo

        count = len(economy_repo.list_equips(self.aid))
        g = self._piece()
        subs = [o[-1]["id"] for o in g["sub_options"]]
        main = [o[-1]["id"] for o in g["main_options"]]
        saved = self._edit(g, level=9, main=main, sub=subs, ranks=[4, 4, 4])
        self.assertEqual((saved["level"], saved["main"], saved["sub"], saved["ranks"]), (9, main, subs, [4, 4, 4]))
        self.assertEqual(self._piece(), saved)
        self.assertEqual(len(economy_repo.list_equips(self.aid)), count)
        self.assertEqual(int(economy_repo.get_equip(self.aid, self.INVEN)["UseChar"]), self.char)

    def test_invalid_or_stale_edits_are_refused(self):
        g = self._piece()
        subs = [o[0]["id"] for o in g["sub_options"]]
        main = [o[0]["id"] for o in g["main_options"]]
        for bad in (
            {"level": 10, "main": main}, {"level": True, "main": main}, {"main": [99] * len(main)},
            {"level": 9, "main": main, "sub": subs, "ranks": [5, 1, 1]},
            {"level": 3, "main": main, "sub": subs, "ranks": [1, 1, 1]},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self._edit(g, **bad)
        self.assertEqual(self._piece(), g)
        self._edit(g, level=3, main=main, sub=subs[:1], ranks=[1])
        with self.assertRaises(ValueError):
            self._edit(g, level=0, main=main)
