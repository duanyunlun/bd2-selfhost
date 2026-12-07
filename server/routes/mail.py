# -*- coding: utf-8 -*-
"""邮件系统：MailInfo / CashMailInfo / MailHistoryInfo / MailOpen 与投递入口。

真机与反编译实证（MailUI.cs / ὠὨὤὥὯὬὡὢὦὡὩ.cs）：
1. MailDBInfo.Type=2 时客户端直接展示 SenderText / TitleText / MessageText，不查 MailInfoTable；
2. RewardExpireTime 必须大于当前服务器毫秒时间戳，否则 MailUI 打开即判定过期删除；
3. MailOpenResponse.RewardInfoBundle 走客户端通用奖励入队入口（CharInfo + CostumeInfo +
   ItemAutoUpgradeInfo + ItemInfo），打开邮箱领取后**无需重启游戏**即可在角色列表生效。
"""
from __future__ import annotations

from protocol import now_ms, parse_request
import rewards
from routes import Request, Response, route
from state.player import player

from ._util import key_of, reply

MAIL_EXPIRE_MS = 30 * 86400 * 1000
HISTORY_LIMIT = 200


def _mail_list() -> list[dict]:
    sec = player.data["sections"].setdefault("MailInfo", {})
    mails = sec.setdefault("MailInfo", [])
    return mails


def _history_list() -> list[dict]:
    sec = player.data["sections"].setdefault("MailHistoryInfo", {})
    hist = sec.setdefault("MailInfo", [])
    return hist


def _active_mails(now: int) -> list[dict]:
    mails = _mail_list()
    kept = [
        m for m in mails
        if not m.get("IsOpen")
        and (int(m.get("RewardExpireTime") or 0) == 0 or int(m.get("RewardExpireTime") or 0) > now)
    ]
    if len(kept) != len(mails):
        player.data["sections"].setdefault("MailInfo", {})["MailInfo"] = kept
        player.mark_dirty("MailInfo")
    kept.sort(key=lambda m: int(m.get("InvenIndex") or 0), reverse=True)
    return kept


def enqueue_mail(
    items: list[dict],
    *,
    title: str = "自建服补给",
    message: str = "请在邮箱中领取附件（领取后无需重启游戏即时生效）。",
    sender: str = "自建服管理台",
) -> dict:
    """投递一封带附件的邮件并立即落库。"""
    types: list[int] = []
    ids: list[int] = []
    counts: list[int] = []
    for it in items:
        rtype = int(it.get("Type") if "Type" in it else (it.get("type") or 0))
        rid = int(it.get("Id") if "Id" in it else (it.get("id") or 0))
        cnt = int(it.get("Count") if "Count" in it else (it.get("count") or 0))
        if rtype in (rewards.REWARD_TYPE_CHAR, rewards.REWARD_TYPE_COSTUME) and cnt <= 0:
            cnt = 1
        if rtype <= 0 or cnt <= 0:
            continue
        types.append(rtype)
        ids.append(rid)
        counts.append(cnt)

    if not types:
        raise ValueError("邮件附件不能为空")

    now = now_ms()
    inven = player.next_inven_index()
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
    mails = _mail_list()
    mails.insert(0, mail)
    player.mark_dirty("MailInfo")
    print(f"[Mail] 投递邮件 InvenIndex={inven} title={mail['TitleText']} "
          f"items={list(zip(types, ids, counts))}")
    return mail


@route("MailInfo")
def mail_info(req: Request) -> Response:
    try:
        r = parse_request("MailInfo", req.body, key_of(req))
    except Exception:
        r = {}
    select_count = int(r.get("SelectCount") if "SelectCount" in r else 100)
    mails = _active_mails(now_ms())
    page = [] if select_count == 0 else mails[:max(select_count, 100)]
    max_idx = max([int(m.get("InvenIndex") or 0) for m in mails] or [0])
    return reply(req, "MailInfo", {
        "MailInfo": page,
        "TotalCount": len(mails),
        "MaxInvenIndex": max_idx,
    })


@route("CashMailInfo")
def cash_mail_info(req: Request) -> Response:
    return reply(req, "CashMailInfo", {
        "MailInfo": [],
        "TotalCount": 0,
        "MaxInvenIndex": 0,
    })


@route("MailHistoryInfo")
def mail_history_info(req: Request) -> Response:
    try:
        r = parse_request("MailHistoryInfo", req.body, key_of(req))
    except Exception:
        r = {}
    start = int(r.get("StartInvenIndex") or 0)
    count = int(r.get("SelectCount") or 20)
    hist = sorted(_history_list(), key=lambda m: int(m.get("InvenIndex") or 0), reverse=True)
    if start > 0:
        filtered = [m for m in hist if int(m.get("InvenIndex") or 0) < start]
    else:
        filtered = hist
    return reply(req, "MailHistoryInfo", {
        "MailInfo": filtered[:count],
        "TotalCount": len(hist),
    })


@route("MailOpen")
def mail_open(req: Request) -> Response:
    """领取邮件附件：从邮箱移入历史，并通过 rewards.grant 在同一事务内发放并落库。"""
    try:
        r = parse_request("MailOpen", req.body, key_of(req))
    except Exception:
        r = {}
    req_ids = [int(x) for x in (r.get("InvenIndex") or [])]
    if not req_ids:
        return reply(req, "MailOpen", {"RewardInfoBundle": rewards.empty_bundle()})

    now = now_ms()
    mails = _active_mails(now)
    by_idx = {int(m.get("InvenIndex") or 0): m for m in mails}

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
        return reply(req, "MailOpen", {"RewardInfoBundle": rewards.empty_bundle()})

    entries: list[dict] = []
    hist = _history_list()
    for m in claimed:
        types = m.get("ItemType") or []
        ids = m.get("ItemId") or []
        counts = m.get("ItemCount") or []
        for t, i, c in zip(types, ids, counts):
            entries.append({"Type": int(t), "Id": int(i), "Count": int(c)})
        h = dict(m)
        h["IsOpen"] = True
        h["OpenTime"] = now
        h["HistoryDeleteTime"] = now + MAIL_EXPIRE_MS
        hist.insert(0, h)

    if len(hist) > HISTORY_LIMIT:
        del hist[HISTORY_LIMIT:]

    remaining = [m for m in mails if int(m.get("InvenIndex") or 0) not in seen]
    player.data["sections"].setdefault("MailInfo", {})["MailInfo"] = remaining

    bundle = rewards.grant(entries, source=f"mail open {sorted(seen)}", save=False)
    player.mark_dirty("MailInfo", "MailHistoryInfo", "ItemInfo", "CharInfo", "CostumeInfo", save=False)
    player.save_atomic()

    if not bundle:
        bundle = rewards.empty_bundle()
    summary = {k: len(v) for k, v in bundle.items() if k != "ViewItemInfo"}
    print(f"[MailOpen] 领取 {len(claimed)} 封邮件 ids={sorted(seen)} -> {summary}")
    return reply(req, "MailOpen", {"RewardInfoBundle": bundle})
