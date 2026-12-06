# -*- coding: utf-8 -*-
"""抽卡：单机模式下由服务端直接决定出谁（不走概率表）。

为什么这么做
------------
客户端的抽卡界面不依赖服务端下发卡池——`GachaInfo` 返回空也会用本地
GachaGroupTable 自动补齐所有常驻卡池（客户端源码 1097-1107 行）。所以只要
`GachaBuy` 能回一个合法的 `RewardInfoBundle`，客户端就会走**它自己的**抽卡流程：
演出 → 结果弹窗 → `list.AddRange(RewardInfoBundle.CharInfo)` 并入角色列表。
整个过程是运行时的，不需要重启游戏。

配置（config/server.json）：
    "gacha": {
      "enabled": true,
      "mode": "fixed",        # fixed = 每次固定出 fixed_char_id
      "fixed_char_id": 6090,  # 决定出谁
      "free": true            # true = 不扣费（测试用）
    }

安全约束：赠送的角色必须"真实可获得"，且不与主线剧情冲突。可用
`python tools/safe_chars.py` 生成候选名单（该脚本会排除主线关联角色）。
"""
from __future__ import annotations

from config import config
from protocol import build_envelope, parse_request
from routes import Request, Response, route
from state.player import player

from ._util import JSON_HDR, key_of, reply
import rewards

# 这两只在抽卡掉落表里直接出现，且不在主线关联名单里（见 tools/safe_chars.py）
DEFAULT_CHAR = 6090


@route("GachaInfo")
def gacha_info(req: Request) -> Response:
    """卡池列表。留空即可——客户端会用本地表补齐常驻池。

    注意不能只返回空 message：proto3 下客户端对某些 repeated 字段做 null 检查，
    用 section 里的结构（含空列表）更稳。
    """
    if not config.get("gacha.enabled", False):
        return reply(req, "GachaInfo", {"ScheduleInfo": [], "GachaUserInfo": []})
    sec = dict(player.section("GachaInfo") or {})
    sec.setdefault("ScheduleInfo", [])
    sec.setdefault("GachaUserInfo", [])
    return reply(req, "GachaInfo", sec)


@route("GachaBuy")
def gacha_buy(req: Request) -> Response:
    try:
        r = parse_request("GachaBuy", req.body, key_of(req))
    except Exception:
        r = {}

    group_id = int(r.get("Id") or 0)
    buy_type = int(r.get("BuyType") or 1)

    if not config.get("gacha.enabled", False):
        # 未启用：静默失败（不弹错误框）
        return Response(build_envelope("GachaBuy", obj={}, key=key_of(req), error_type=9999),
                        dict(JSON_HDR))

    char_id = int(config.get("gacha.fixed_char_id", DEFAULT_CHAR) or DEFAULT_CHAR)

    # 通过统一发放入口写状态（先落库再回包，重启也不会丢）
    bundle = rewards.grant([{"Type": 6, "Id": char_id}], source=f"gacha group={group_id}")

    body = {
        "RewardInfoBundle": bundle,
        "GetPoint": 1,
    }
    print(f"[GachaBuy] group={group_id} buyType={buy_type} -> 角色 {char_id} 已发放并落库")
    return reply(req, "GachaBuy", body)
