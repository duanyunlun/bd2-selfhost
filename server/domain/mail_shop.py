# -*- coding: utf-8 -*-
"""邮件与商店领域服务。"""
from __future__ import annotations

import time

import gamedata
from store.repos import account_repo, mail_mission_repo
from store.uow import UnitOfWork

from . import economy

MAIL_EXPIRE_MS = 30 * 86400 * 1000


def _now_ms() -> int:
    return int(time.time() * 1000)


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

    mail = enqueue_mail(
        account_id,
        items,
        title=title or "自建服补给",
        message=message or "请在邮箱中领取附件（领取后无需重启游戏即时生效）。",
        sender=sender or "自建服管理台",
    )
    unread = len(mail_mission_repo.list_active_mails(account_id, _now_ms()))
    return {"ok": True, "InvenIndex": mail["InvenIndex"], "title": mail["TitleText"], "unread": unread}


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
