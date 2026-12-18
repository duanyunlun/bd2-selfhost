# -*- coding: utf-8 -*-
"""邮件与商店领域服务。"""
from __future__ import annotations

import time

import gamedata
from store.repos import account_repo, economy_repo, mail_mission_repo
from store.uow import UnitOfWork

from . import economy

MAIL_EXPIRE_MS = 30 * 86400 * 1000
UNSAFE_MAIL_ICON_TYPES = frozenset({economy.REWARD_TYPE_LOBBY_DECO})


def _now_ms() -> int:
    return int(time.time() * 1000)


def _grant_direct_lobby_items(account_id: int, entries: list[dict]) -> int:
    """将不能在邮箱 UI 预览的 Type=25 装扮直接发放至账号背包，返回新增数量。"""
    seen: set[int] = set()
    added = 0
    for it in entries:
        rtype = int(it.get("Type") if "Type" in it else (it.get("type") or 0))
        rid = int(it.get("Id") if "Id" in it else (it.get("id") or 0))
        if rtype not in UNSAFE_MAIL_ICON_TYPES or rid <= 0 or rid in seen:
            continue
        seen.add(rid)
        if economy_repo.item_count(account_id, rtype, rid) > 0:
            continue
        economy_repo.add_item(
            account_id, rtype, rid, 1,
            next_inven_fn=lambda: account_repo.next_inven_index(account_id),
        )
        added += 1
    return added


def sanitize_unsafe_mail_items(account_id: int) -> dict:
    """自动清理并直发邮箱中会导致客户端 MailUI 崩溃的 Type=25 附件（涵盖未读与历史记录）。"""
    repaired = 0
    deleted = 0
    granted = 0
    to_delete: list[int] = []
    with UnitOfWork(account_id):
        for m in mail_mission_repo.list_all_mails(account_id):
            ts = m.get("ItemType") or []
            ids = m.get("ItemId") or []
            cnts = m.get("ItemCount") or []
            if not any(int(t) in UNSAFE_MAIL_ICON_TYPES for t in ts):
                continue
            unsafe_entries: list[dict] = []
            safe_t: list[int] = []
            safe_i: list[int] = []
            safe_c: list[int] = []
            for t, i, c in zip(ts, ids, cnts):
                ti, ii, ci = int(t), int(i), int(c)
                if ti in UNSAFE_MAIL_ICON_TYPES:
                    unsafe_entries.append({"Type": ti, "Id": ii, "Count": ci})
                else:
                    safe_t.append(ti)
                    safe_i.append(ii)
                    safe_c.append(ci)
            if not m.get("IsOpen"):
                granted += _grant_direct_lobby_items(account_id, unsafe_entries)
            idx = int(m["InvenIndex"])
            if safe_t:
                mail_mission_repo.update_mail_items(account_id, idx, safe_t, safe_i, safe_c)
                repaired += 1
            else:
                to_delete.append(idx)
                deleted += 1
        if to_delete:
            mail_mission_repo.delete_mails(account_id, to_delete)
    if repaired or deleted:
        print(f"[Mail] account={account_id} 自动迁移邮箱 Type=25 附件: 修复={repaired}, 清理={deleted}, 补发={granted}")
    return {"repaired_mails": repaired, "deleted_mails": deleted, "granted_items": granted}


def enqueue_mail(
    account_id: int,
    items: list[dict],
    *,
    title: str = "自建服补给",
    message: str = "请在邮箱中领取附件（领取后无需重启游戏即时生效）。",
    sender: str = "自建服管理台",
) -> dict:
    types: list[int] = []
    ids: list[int] = []
    counts: list[int] = []
    for it in items:
        rtype = int(it.get("Type") if "Type" in it else (it.get("type") or 0))
        rid = int(it.get("Id") if "Id" in it else (it.get("id") or 0))
        cnt = int(it.get("Count") if "Count" in it else (it.get("count") or 0))
        if rtype in UNSAFE_MAIL_ICON_TYPES:
            raise ValueError("客户端邮箱不支持预览大厅背景/特别视频(Type=25)附件，请直接发放至账号")
        if rtype in (economy.REWARD_TYPE_CHAR, economy.REWARD_TYPE_COSTUME, economy.REWARD_TYPE_EQUIP) and cnt <= 0:
            cnt = 1
        if rtype <= 0 or cnt <= 0:
            continue
        types.append(rtype)
        ids.append(rid)
        counts.append(cnt)

    if not types:
        raise ValueError("邮件附件不能为空")

    now = _now_ms()
    with UnitOfWork(account_id):
        inven = account_repo.next_inven_index(account_id)
        mail = {
            "InvenIndex": inven,
            "Type": 2,
            "MailId": 0,
            "SenderText": str(sender or "自建服管理台"),
            "TitleText": str(title or "自建服补给"),
            "MessageText": str(message or ""),
            "RewardExpireTime": now + MAIL_EXPIRE_MS,
            "ItemType": types,
            "ItemId": ids,
            "ItemCount": counts,
            "IsOpen": False,
            "OpenTime": 0,
            "CreateTime": now,
            "HistoryDeleteTime": 0,
            "IsCash": False,
        }
        mail_mission_repo.insert_mail(account_id, mail)
    print(f"[Mail] account={account_id} InvenIndex={inven} title={mail['TitleText']} items={list(zip(types, ids, counts))}")
    return mail


def send_admin_mail(account_id: int, body: dict) -> dict:
    items = body.get("items")
    title = str(body.get("title") or "").strip()
    message = str(body.get("message") or "").strip()
    sender = str(body.get("sender") or "自建服管理台").strip()

    if not items and body.get("costumeId"):
        coid = int(body["costumeId"])
        cnt = max(int(body.get("count") or 1), 1)
        items = [{"Type": economy.REWARD_TYPE_COSTUME, "Id": coid, "Count": cnt}]
        if not title:
            meta = next((c for c in gamedata.playable_costumes() if c["CostumeId"] == coid), None)
            if meta:
                suffix = f" x{cnt}" if cnt > 1 else ""
                title = f"补给：{meta['CharName']} · {meta['CostumeName']}{suffix}"
            else:
                title = f"补给：服装 {coid}" + (f" x{cnt}" if cnt > 1 else "")
        if not message:
            message = "通过本地管理台投递，领取后无需重启游戏即可进入角色列表。"

    if not items:
        return {"ok": False, "error": "缺少邮件附件（items 或 costumeId）"}

    if not title:
        if len(items) == 1:
            it0 = items[0]
            rt = int(it0.get("Type") or 0)
            ri = int(it0.get("Id") or 0)
            rc = int(it0.get("Count") or 1)
            title = f"补给：Type={rt} Id={ri} x{rc}"
        else:
            title = f"自建服补给（共 {len(items)} 项）"

    direct_items: list[dict] = []
    mail_items: list[dict] = []
    for it in items:
        rtype = int(it.get("Type") if "Type" in it else (it.get("type") or 0))
        rid = int(it.get("Id") if "Id" in it else (it.get("id") or 0))
        cnt = int(it.get("Count") if "Count" in it else (it.get("count") or 0))
        if rtype in UNSAFE_MAIL_ICON_TYPES:
            if rid > 0 and cnt > 0:
                direct_items.append({"Type": rtype, "Id": rid, "Count": cnt})
            continue
        if rtype in (economy.REWARD_TYPE_CHAR, economy.REWARD_TYPE_COSTUME, economy.REWARD_TYPE_EQUIP) and cnt <= 0:
            cnt = 1
        if rtype > 0 and cnt > 0:
            mail_items.append({"Type": rtype, "Id": rid, "Count": cnt})

    if not direct_items and not mail_items:
        return {"ok": False, "error": "缺少有效邮件附件"}

    if direct_items:
        with UnitOfWork(account_id):
            _grant_direct_lobby_items(account_id, direct_items)

    mail = None
    if mail_items:
        mail = enqueue_mail(
            account_id,
            mail_items,
            title=title or "自建服补给",
            message=message or "请在邮箱中领取附件（领取后无需重启游戏即时生效）。",
            sender=sender or "自建服管理台",
        )
    unread = len(mail_mission_repo.list_active_mails(account_id, _now_ms()))
    if mail is None:
        return {
            "ok": True,
            "direct_only": True,
            "direct_granted": len(direct_items),
            "title": title,
            "unread": unread,
            "notice": (
                f"已直接发放至账号大厅装扮库（共 {len(direct_items)} 项），"
                "重登游戏即可在大厅设置中使用（客户端邮箱不支持预览大厅背景附件，已自动改为直发）"
            ),
        }
    res = {"ok": True, "InvenIndex": mail["InvenIndex"], "title": mail["TitleText"], "unread": unread}
    if direct_items:
        res["direct_granted"] = len(direct_items)
        res["notice"] = (
            f"已投递「{mail['TitleText']}」（未领邮件 {unread} 封）；"
            f"其中 {len(direct_items)} 项大厅背景/视频已自动直发至账号，重登游戏即可使用"
        )
    return res


def open_mails(account_id: int, mail_ids: list[int]) -> dict:
    req_ids = [int(x) for x in (mail_ids or []) if int(x)]
    if not req_ids:
        return economy.empty_bundle()
    now = _now_ms()
    with UnitOfWork(account_id):
        active = mail_mission_repo.list_active_mails(account_id, now)
        by_idx = {int(m["InvenIndex"]): m for m in active}
        claimed: list[dict] = []
        seen: set[int] = set()
        for mid in req_ids:
            if mid in seen:
                continue
            m = by_idx.get(mid)
            if m is not None:
                seen.add(mid)
                claimed.append(m)
        if not claimed:
            return economy.empty_bundle()

        entries: list[dict] = []
        for m in claimed:
            for t, i, c in zip(m.get("ItemType") or [], m.get("ItemId") or [], m.get("ItemCount") or []):
                entries.append({"Type": int(t), "Id": int(i), "Count": int(c)})

        mail_mission_repo.mark_mails_opened(account_id, sorted(seen), now, now + MAIL_EXPIRE_MS)
        bundle = economy.grant_rewards(account_id, entries, source=f"mail open {sorted(seen)}")
    if not bundle:
        bundle = economy.empty_bundle()
    return bundle
