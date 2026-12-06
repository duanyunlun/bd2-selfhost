# -*- coding: utf-8 -*-
"""smoke_check：验证"简化/伪造"接口的返回**结构合法、客户端不会崩**。

与 golden_test 的分工：
  * golden_test  = 与官服字节/结构保真的回归基线（162 项，不许掉）
  * smoke_check  = 新增的简化接口（战斗三件套等）与首屏 58 项批量，只验"能解析、errorType=0"

用法：python tools/smoke_check.py [--url http://127.0.0.1:8443]
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "tools"))

import protocol  # noqa: E402
from golden_test import Client, decode_envelope  # noqa: E402

BATTLE = ["BattleEnter", "BattleStart", "BattleEnd", "BattleExit", "BattleGiveUp",
          "BattleRetry", "BattleResume", "BattlePhaseChange", "BattleVerifyState"]

BATCH_PATHS = """EventHubInfo MiniEventHubInfo TotalWarRewardState DispatchInfo QuestMaxClearInfo
CharPartnerInfo CommunityRewardInfo EquipPresetInfo MyRoomItemInfo EvilCastleTowerInfo
PrestigeSkinInfo RecipeInfo PersonalInfo RootSortIdInfo TutorialInfo LifeUserInfo
MonsterHuntScheduleInfo MyLikeInfo CashBonusInfo DailyStoryInfo CashMailInfo FireWorksInfo
SquareRewardInfo SpineInteractionAchievementInfo MasterTitleInfo FriendshipSpecialEpisodeInfo
ColosseumUserInfo EvilCastleDailyRewardState MiniGameDefenseInfo GuildInitInfo
DeckCostumeSettingInfo CafeteriaInfo AvatarShopWishListInfo IdCardPresetInfo MiniGameHubInfo
PackInfo MailInfo FishingTrapInfo FriendshipInfo EventExchangeInfo CharAwakeInfo PresetInfo
RoomChatReportAndBlockInfo CostumeInfo ItemInfo GuildRaidSeasonReward FishingCollectionInfo
CharInfo PassInfo SeasonRewardInfo AvatarInfo CashShopInfo DatingInfo FriendInfoList
CharScoutInfo FishingInfo MonsterHuntUserInfo PvpBattleUserInfo""".split()


def default_req(endpoint: str) -> bytes:
    obj = protocol.fill_defaults(protocol.request_name(endpoint))
    obj["Seq"] = 1
    raw = protocol.encode(protocol.request_name(endpoint), obj)
    return base64.b64encode(raw)


def check_one(client: Client, endpoint: str) -> tuple[bool, str]:
    body = protocol.aes.encrypt(default_req(endpoint).decode(), client.user_key).encode()
    status, _, env = client.put(endpoint, body)
    if status != 200 or not isinstance(env, dict):
        return False, f"HTTP {status}"
    if env.get("errorType") != 0:
        return False, f"errorType={env.get('errorType')}"
    try:
        inner, raw = decode_envelope(endpoint, env, client)
    except Exception as e:
        return False, f"解密失败: {e}"
    if env.get("length") != len(inner):
        return False, f"length {env.get('length')} != {len(inner)}"
    try:
        protocol.decode(endpoint + "Response", raw)
    except Exception as e:
        return False, f"protobuf 解析失败: {e}"
    return True, f"{len(raw)}B"


def check_batch(client: Client) -> tuple[bool, str]:
    items = []
    for ep in BATCH_PATHS:
        try:
            items.append({"path": "/" + ep,
                          "requestData": default_req(ep).decode()})
        except Exception:
            items.append({"path": "/" + ep, "requestData": ""})
    body = protocol.aes.encrypt(json.dumps(items, ensure_ascii=False),
                                client.user_key).encode()
    status, _, arr = client.put("BatchRequest", body)
    if status != 200 or not isinstance(arr, list):
        return False, f"HTTP {status}"
    bad = []
    for it in arr:
        rd = it.get("responseData") or {}
        ep = str(it.get("path", "")).strip("/")
        if rd.get("errorType") != 0:
            bad.append(f"{ep}(err={rd.get('errorType')})")
            continue
        try:
            inner, raw = decode_envelope(ep, rd, client)
            if rd.get("length") != len(inner):
                bad.append(f"{ep}(length)")
            protocol.decode(ep + "Response", raw)
        except Exception as e:
            bad.append(f"{ep}({e})")
    if len(arr) != len(items):
        bad.append(f"回包 {len(arr)} != 请求 {len(items)}")
    return (not bad), (f"{len(arr)}/{len(items)} 项" if not bad else ", ".join(bad[:5]))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8443")
    args = ap.parse_args()

    client = Client(args.url)
    ok, msg = client.login()
    print(f"[login] {msg}")
    if not ok:
        sys.exit(2)

    rows = []
    for ep in BATTLE:
        good, note = check_one(client, ep)
        rows.append((ep, good, note))
    good, note = check_batch(client)
    rows.append(("BatchRequest(58项)", good, note))

    print()
    for ep, good, note in rows:
        print(f"  {'PASS' if good else 'FAIL'} {ep:22s} {note}")
    n = sum(1 for _, g, _ in rows if g)
    print(f"\nsmoke: {n}/{len(rows)}")
    sys.exit(0 if n == len(rows) else 1)


if __name__ == "__main__":
    main()
