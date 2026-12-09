# -*- coding: utf-8 -*-
"""整套养成系统全链路隔离验证。

覆盖：图鉴精准映射（UniqueCharId/多人群组/Item分类/增益计算/领奖即时点亮）、
CharGrowth（史莱姆升级/单步升星/一键满星满级与金币双向扣减）、觉醒刻印、
服装万能强化(+0->+1)/潜能解放/绑定/锁定、天赋升级、装备同部位互斥穿戴/连续强化/精炼/洗炼/分解。
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import sys
import tempfile

TMP_DIR = tempfile.mkdtemp(prefix="bd2-growth-verify-")
TMP_DB = os.path.join(TMP_DIR, "bd2.sqlite3")
TMP_OPS = os.path.join(TMP_DIR, "live_ops.json")

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER_DIR = os.path.dirname(HERE)
if SERVER_DIR not in sys.path:
    sys.path.insert(0, SERVER_DIR)

SRC_DB = os.path.join(SERVER_DIR, "state", "bd2.sqlite3")
if os.path.exists(SRC_DB):
    shutil.copyfile(SRC_DB, TMP_DB)

os.environ["BD2_STATE_DB"] = TMP_DB
os.environ["BD2_LIVE_OPS_PATH"] = TMP_OPS

import dispatch  # noqa: E402
import gamedata  # noqa: E402
import live_ops  # noqa: E402
import protocol  # noqa: E402
import store  # noqa: E402
from domain import economy as economy_dom  # noqa: E402
from domain import mail_shop as mail_dom  # noqa: E402
from domain import slots  # noqa: E402
from routes import Request, load_routes  # noqa: E402
from store.repos import account_repo, economy_repo, roster_repo  # noqa: E402
from store.uow import UnitOfWork  # noqa: E402

load_routes()

fails: list[str] = []


def check(cond: bool, msg: str) -> None:
    print(("  OK  " if cond else "  !!  ") + msg)
    if not cond:
        fails.append(msg)


def _req(ep: str, key: str, body: dict | None = None) -> Request:
    if body is None:
        raw = b""
    else:
        pb = protocol.encode(ep + "Request", body)
        raw = protocol.aes.encrypt(base64.b64encode(pb), key).encode("ascii")
    return Request(method="PUT", path="/" + ep, endpoint=ep, headers={}, body=raw, user={"UserKey": key})


def call(ep: str, key: str, body: dict | None = None) -> tuple[int, dict]:
    dec_key = protocol.FIXED_KEY if ep in protocol.FIXED_KEY_PACKETS else key
    resp = dispatch.envelope(ep, _req(ep, dec_key, body))
    env = json.loads(resp.decode("utf-8"))
    err = int(env.get("errorType") or 0)
    data = env.get("data") or ""
    if not data:
        return err, {}
    raw_b64 = protocol.aes.decrypt(data, dec_key).strip()
    return err, protocol.decode(ep + "Response", base64.b64decode(raw_b64))


def simulate_relogin() -> None:
    store.reset_thread_conn()
    store.init_db(TMP_DB)
    live_ops.reload()


try:
    slot = slots.create_fresh_slot("养成系统全量验证", activate=True)
    aid = int(slot["id"])
    key = str(account_repo.get_account_by_id(aid)["user_key"])

    # 1. 图鉴精准度 + 领奖即时点亮 + 珍藏集增益
    print("\n[1] 珍藏集图鉴精准度 / 领奖即时点亮 / AllCharRefresh 增益")
    # 空白档(Pack21) 仅有 5 名初期 3★，没有 Schera(GroupId=6)，更没有 Sylvia(GroupId=12)
    _, pb0 = call("PictorialBookInfo", key, {"Seq": 1, "Id": 0})
    char_gids0 = {int(x.get("GroupId") or 0) for x in (pb0.get("PictorialbookInfo") or []) if int(x.get("Id") or 0) == 1}
    check({31, 32, 33, 34, 35}.issubset(char_gids0) and 6 not in char_gids0 and 12 not in char_gids0,
          f"初始角色图鉴精确不含席比雅(12)与未拥有莎赫拉查德(6): char_gids={sorted(char_gids0)}")

    # 通过邮件发放莎赫拉查德(Costume=306)并在客户端领奖
    mail_dom.send_admin_mail(aid, {"title": "发放莎赫拉查德", "items": [{"Type": 11, "Id": 306, "Count": 1}]})
    _, mi = call("MailInfo", key, {"Seq": 2})
    m_inv = int(((mi.get("MailInfo") or [])[0]).get("InvenIndex") or 0)
    err_mo, mo = call("MailOpen", key, {"Seq": 3, "InvenIndex": [m_inv]})
    rw_b = mo.get("RewardInfoBundle") or {}
    grant_ch = (rw_b.get("CharInfo") or [{}])[0]
    grant_co = (rw_b.get("CostumeInfo") or [{}])[0]
    ch_pic = {(int(p.get("Id") or 0), int(p.get("GroupId") or 0)) for p in (grant_ch.get("PictorialbookInfo") or [])}
    co_pic = {(int(p.get("Id") or 0), int(p.get("GroupId") or 0)) for p in (grant_co.get("PictorialbookInfo") or [])}

    simulate_relogin()
    _, pb1 = call("PictorialBookInfo", key, {"Seq": 4, "Id": 0})
    _, acr = call("AllCharRefresh", key, {"Seq": 5})
    char_gids1 = {int(x.get("GroupId") or 0) for x in (pb1.get("PictorialbookInfo") or []) if int(x.get("Id") or 0) == 1}
    buffs = acr.get("BuffStatInfo") or []
    check(
        err_mo == 0 and (1, 6) in ch_pic and any(t == 7 and gid > 0 for t, gid in co_pic)
        and 6 in char_gids1 and 12 not in char_gids1
        and len(buffs) > 0 and all(float(b.get("StatValue") or 0) > 0 for b in buffs),
        f"邮件领奖即时点亮莎赫拉查德(6)且重登保留、席比雅(12)未误亮、珍藏集增益非零(buffs={len(buffs)})",
    )

    # 2. 角色升级与升星 (CharGrowth 单步 + 一键多段满星满级 + 金币双端扣减)
    print("\n[2] CharGrowth 史莱姆升级 / 单步升星 / 一键满星满级")
    schera = next(c for c in roster_repo.list_chars(aid) if int(c.get("Id") or 0) == 30)
    sch_inven = int(schera["InvenIndex"])
    with UnitOfWork(aid):
        economy_dom.grant_rewards(aid, [
            {"Type": 4, "Id": 0, "Count": 500000},
            {"Type": 8, "Id": 9, "Count": 1000},
            {"Type": 8, "Id": 11, "Count": 5},
            {"Type": 8, "Id": 12, "Count": 5},
            {"Type": 8, "Id": 13, "Count": 5},
            {"Type": 8, "Id": 14, "Count": 5},
            {"Type": 8, "Id": 15, "Count": 5},
            {"Type": 8, "Id": 3, "Count": 20},
            {"Type": 8, "Id": 113, "Count": 200},
            {"Type": 8, "Id": 1, "Count": 50},
            {"Type": 8, "Id": 2, "Count": 50},
            {"Type": 8, "Id": 10, "Count": 500},
            {"Type": 12, "Id": 0, "Count": 2000},
        ], source="growth_seed")

    gold_start = int(account_repo.get_profile(aid)["gold"])
    # 2a) 喂 2 个红史莱姆到 1★ 满级 Lv.20
    e_lv, r_lv = call("CharGrowth", key, {
        "Seq": 10, "InvenIndex": sch_inven, "ItemInfo": [{"Type": 8, "Id": 9, "Count": 2}],
    })
    ch_lv = r_lv.get("CharInfo") or {}
    # 2b) 单步升星 30(Lv.20) -> 31(Lv.20)（精确对应实机 seq1432 请求体）
    e_up1, r_up1 = call("CharGrowth", key, {
        "Seq": 11, "InvenIndex": sch_inven,
        "ItemInfo": [{"Type": 8, "Id": 11, "Count": 1}, {"Type": 4, "Id": 0, "Count": 1000}],
    })
    ch_up1 = r_up1.get("CharInfo") or {}
    gold_mid = int(account_repo.get_profile(aid)["gold"])
    item_gold_mid = economy_repo.item_count(aid, 4, 0)
    # 2c) 一键跨星拉满 31(Lv.20) -> 34(Lv.100)（consumes 2★/3★/4★ crystals + slimes + 9000 gold）
    e_max, r_max = call("CharGrowth", key, {
        "Seq": 12, "InvenIndex": sch_inven,
        "ItemInfo": [
            {"Type": 8, "Id": 9, "Count": 752},
            {"Type": 4, "Id": 0, "Count": 9000},
            {"Type": 8, "Id": 12, "Count": 2},
            {"Type": 8, "Id": 13, "Count": 3},
            {"Type": 8, "Id": 14, "Count": 4},
        ],
    })
    ch_max = r_max.get("CharInfo") or {}
    gold_end = int(account_repo.get_profile(aid)["gold"])
    item_gold_end = economy_repo.item_count(aid, 4, 0)
    simulate_relogin()
    _, ci_relog = call("CharInfo", key, {"Seq": 13})
    sch_relog = next((c for c in (ci_relog.get("CharInfo") or []) if int(c.get("InvenIndex") or 0) == sch_inven), {})
    check(
        e_lv == 0 and int(ch_lv.get("Id") or 0) == 30 and int(ch_lv.get("Level") or 0) == 20
        and e_up1 == 0 and int(ch_up1.get("Id") or 0) == 31 and int(ch_up1.get("Level") or 0) == 20
        and gold_mid == gold_start - 1000 and item_gold_mid == gold_mid
        and e_max == 0 and int(ch_max.get("Id") or 0) == 34 and int(ch_max.get("Level") or 0) == 100
        and gold_end == gold_mid - 9000 and item_gold_end == gold_end
        and int(sch_relog.get("Id") or 0) == 34 and int(sch_relog.get("Level") or 0) == 100,
        f"CharGrowth 升级(20)->单步升星(31)->一键满星满级(34 Lv.100)与金币扣减重登持久保留",
    )

    # 3. 觉醒与刻印
    print("\n[3] 觉醒 (CharAwakeActive) 与刻印强化 (CharImprintLevelUp)")
    e_aw, _ = call("CharAwakeActive", key, {"Seq": 20, "CharInvenIndex": sch_inven, "ItemInfo": [{"Type": 4, "Id": 0, "Count": 5000}]})
    e_im, _ = call("CharImprintLevelUp", key, {
        "Seq": 21, "CharInvenIndex": sch_inven,
        "LevelUpInfo": [{"Slot": 1, "TargetLevel": 3}, {"Slot": 2, "TargetLevel": 5}],
        "ItemInfo": [{"Type": 4, "Id": 0, "Count": 2000}],
    })
    simulate_relogin()
    _, cawi = call("CharAwakeInfo", key, {"Seq": 22})
    aw_sch = next((x for x in (cawi.get("CharAwakeInfo") or []) if int(x.get("UniqueCharId") or 0) == 3), {})
    check(
        e_aw == 0 and e_im == 0 and aw_sch.get("IsAwake") is True
        and int(aw_sch.get("ImprintSlot1Level") or 0) == 3
        and int(aw_sch.get("ImprintSlot2Level") or 0) == 5,
        f"觉醒与三槽位刻印升级重登保留: {aw_sch}",
    )

    # 4. 服装万能强化 (+0 -> +1)、普通强化、潜能解放与绑定/锁定
    print("\n[4] 服装万能强化(+0->+1) / 强化 / 潜能解放 / 潜能连接 / 技能锁定")
    sch_cos = next(c for c in roster_repo.list_costumes(aid) if int(c.get("Id") or 0) == 306)
    cos_inven = int(sch_cos["InvenIndex"])
    e_aru, _ = call("CostumeAllRounderUpgrade", key, {
        "Seq": 30, "CostumeInvenIndex": cos_inven, "ProductGroupId": 1, "ProductId": 1,
        "UseItemInfo": [{"Type": 4, "Id": 0, "Count": 500}],
    })
    lv_after_aru = int((roster_repo.get_costume(aid, cos_inven) or {}).get("Level") or 0)
    e_cup, _ = call("CostumeUpgrade", key, {"Seq": 31, "InvenIndex": cos_inven, "ItemInfo": []})
    e_cna, _ = call("CostumeNodeActivation", key, {
        "Seq": 32, "CharInvenIndex": sch_inven, "CostumeInvenIndex": cos_inven,
        "Id": [1, 2], "ItemInfo": [{"Type": 4, "Id": 0, "Count": 4000}],
    })
    e_cpc, cpc = call("CostumePotentialConnect", key, {
        "Seq": 33, "CostumePotentialConnectInfo": [{"InvenIndex": sch_inven, "CostumeId": 306}],
    })
    e_cpl, cpl = call("CostumeSkillPotentialLock", key, {
        "Seq": 34, "CostumeInvenIndex": cos_inven, "Id": 2, "IsLock": 1,
    })
    simulate_relogin()
    _, coi = call("CostumeInfo", key, {"Seq": 35})
    cos_relog = next((c for c in (coi.get("CostumeInfo") or []) if int(c.get("InvenIndex") or 0) == cos_inven), {})
    check(
        e_aru == 0 and lv_after_aru == 1
        and e_cup == 0 and int(cos_relog.get("Level") or 0) == 2
        and e_cna == 0 and 1 in (cos_relog.get("PotentialId") or []) and 2 in (cos_relog.get("PotentialId") or [])
        and e_cpc == 0 and e_cpl == 0 and 2 in (cos_relog.get("PotentialLockId") or []),
        f"万能强化(+0->{lv_after_aru}), CostumeUpgrade(->2), 潜能解放/绑定/锁定重登保留",
    )

    # 5. 天赋技能升级
    print("\n[5] 天赋技能升级 (TalentSkillUpgrade)")
    tbook0 = economy_repo.item_count(aid, 8, 3)
    e_tsu, _ = call("TalentSkillUpgrade", key, {
        "Seq": 40, "InvenIndex": sch_inven,
        "ItemInfo": [{"Type": 8, "Id": 3, "Count": 1}, {"Type": 4, "Id": 0, "Count": 1000}],
    })
    tbook1 = economy_repo.item_count(aid, 8, 3)
    simulate_relogin()
    sch_relog2 = roster_repo.get_char(aid, sch_inven) or {}
    check(
        e_tsu == 0 and int(sch_relog2.get("TalentLevel") or 0) == 2 and tbook1 == tbook0 - 1,
        f"天赋升级 1->2 且准确扣减天赋书 ({tbook0}->{tbook1})",
    )

    # 6. 装备打造/同部位互斥穿戴/连续强化到+9/精炼/洗炼/分解
    print("\n[6] 装备同部位互斥穿戴 / +9 强化解锁副词条 / 精炼 / 洗炼 / 分解")
    slot_type_1_ids = [
        int(r["Id"]) for r in economy_dom.gamedata._ensure_tables()  # fallback below
    ] if False else []
    # 从 EquipmentTable 找 2 个同为 SlotType=1(武器) 的装备发放并校验自动顶替卸下
    with open(os.path.join(gamedata.COMMON_TABLE_DIR, "EquipmentTable.jsonl"), encoding="utf-8") as ef:
        eq_rows = [json.loads(line) for line in ef if line.strip()]
    wp_ids = [int(r["Id"]) for r in eq_rows if int(r.get("SlotType") or 0) == 1][:2]
    assert len(wp_ids) == 2, f"Need 2 SlotType=1 equips, got {wp_ids}"
    with UnitOfWork(aid):
        b_eq = economy_dom.grant_rewards(aid, [
            {"Type": 10, "Id": wp_ids[0], "Count": 1},
            {"Type": 10, "Id": wp_ids[1], "Count": 1},
        ], source="eq_growth_test")
    eq1 = (b_eq.get("EquipInfo") or [])[0]
    eq2 = (b_eq.get("EquipInfo") or [])[1]
    eq1_inv, eq2_inv = int(eq1["InvenIndex"]), int(eq2["InvenIndex"])
    check(int((eq1.get("PictorialbookInfo") or {}).get("Id") or 0) == 3,
          f"发放装备即时附带 PictorialbookInfo: {eq1.get('PictorialbookInfo')}")

    e_u1, _ = call("EquipUse", key, {"Seq": 50, "EquipIndex": eq1_inv, "CharIndex": sch_inven})
    e_u2, _ = call("EquipUse", key, {"Seq": 51, "EquipIndex": eq2_inv, "CharIndex": sch_inven})
    eq1_after = economy_repo.get_equip(aid, eq1_inv) or {}
    eq2_after = economy_repo.get_equip(aid, eq2_inv) or {}
    check(
        e_u1 == 0 and e_u2 == 0
        and int(eq1_after.get("UseChar") or 0) == 0
        and int(eq2_after.get("UseChar") or 0) == sch_inven,
        f"同部位装备穿戴自动卸下旧装备 (eq1.UseChar={eq1_after.get('UseChar')}, eq2.UseChar={eq2_after.get('UseChar')})",
    )

    e_seq, r_seq = call("EquipSequenceUpgrade", key, {
        "Seq": 52, "InvenIndex": eq2_inv, "UpgradeCount": 30, "UpgradeTargetLevel": 9,
    })
    e_smt, r_smt = call("EquipSmelting", key, {"Seq": 53, "InvenIndex": eq2_inv})
    e_rr, r_rr = call("EquipOptionReRoll", key, {
        "Seq": 54, "EquipInvenIndex": eq2_inv, "MainOptLock": [True], "SubOptLock": [False, False, False],
    })
    e_rrc, r_rrc = call("EquipOptionReRollConfirm", key, {"Seq": 55, "EquipInvenIndex": eq2_inv, "IsConfirm": True})
    e_unwear, _ = call("EquipClear", key, {"Seq": 56, "EquipIndex": eq2_inv, "CharIndex": sch_inven})
    dust0 = economy_repo.item_count(aid, 8, 10)
    e_brk, _ = call("EquipBreak", key, {"Seq": 57, "InvenIndex": [eq2_inv]})
    dust1 = economy_repo.item_count(aid, 8, 10)
    eq2_base = (r_seq.get("EquipInfo") or {}).get("BaseInfo") or {}
    check(
        e_seq == 0 and int(eq2_base.get("Level") or 0) == 9 and len(eq2_base.get("SubOption") or []) >= 1
        and e_smt == 0 and len(r_smt.get("ResultGrade") or []) == 3
        and e_rr == 0 and e_rrc == 0 and e_unwear == 0
        and e_brk == 0 and economy_repo.get_equip(aid, eq2_inv) is None and dust1 > dust0,
        f"装备连续强化(+9, SubOpt={len(eq2_base.get('SubOption') or [])}), 精炼({r_smt.get('ResultGrade')}), 洗炼确认, 卸下并分解返尘({dust0}->{dust1})全通过",
    )
finally:
    store.reset_thread_conn()
    shutil.rmtree(TMP_DIR, ignore_errors=True)

if fails:
    print(f"\nFAIL: {len(fails)} 项失败: {fails}")
    sys.exit(1)
print("\nPASS: 整套养成系统全链路隔离验证全部通过")
