# -*- coding: utf-8 -*-
"""店长称号 / 昵称：MasterTitleInfo + MasterTitleInfoUpdate。

背景（为什么需要这个文件）
--------------------------
官方流程里，新手引导剧情播到一定程度会弹「店长昵称 + 生日」输入框
（客户端 MasterNamePopupUI，由时间轴 marker `ShowMasterNamePopupMarker` 触发）。
是否弹窗的判定在 TimelineVisualNovelManager.ShowMasterNamePopup()：

    if (已弹过 || 名字非空 || ...) return;      // 名字非空就跳过

名字来自服务端的 `MasterTitleInfoResponse.Name`。而官方模板
`data/templates/MasterTitleInfo.bin` 里预置了 Name="裂空座"、Month=1、Day=1
（官方包里的测试数据），于是：

    * 新号一登录，客户端就认为"名字已设过" -> 永远不弹命名框
    * 用户在别处改了名，服务端也没地方存 -> 下次登录又被"裂空座"覆盖

所以这里显式接管两个接口：
    MasterTitleInfo        -> 回**玩家自己**的名字；没设过就回空 Name（触发命名弹窗）
    MasterTitleInfoUpdate  -> 把 Name/Month/Day 存进玩家 section

数据落在 `section` 表的 `MasterTitleInfo` 分节（和其它存档一起进 SQLite、一起被备份）。
不把它塞进 player.SECTIONS，是为了避免按官方模板播种（那会又变成"裂空座"）。
"""
from __future__ import annotations

from protocol import parse_request
from routes import Request, Response, route
from state.player import player

from ._util import key_of, reply

EP = "MasterTitleInfo"

# 没设过名字时的默认值：Name 必须为空，客户端才会弹命名框
EMPTY = {"Name": "", "Month": 0, "Day": 0}


def _current() -> dict:
    obj = (player.data.get("sections") or {}).get(EP)
    if not isinstance(obj, dict):
        return dict(EMPTY)
    out = dict(EMPTY)
    out["Name"] = str(obj.get("Name") or "")
    out["Month"] = int(obj.get("Month") or 0)
    out["Day"] = int(obj.get("Day") or 0)
    return out


@route("MasterTitleInfo")
def master_title_info(req: Request) -> Response:
    """返回店长昵称/生日。新号返回空 Name，让客户端弹命名框。"""
    return reply(req, EP, _current())


@route("MasterTitleInfoUpdate")
def master_title_info_update(req: Request) -> Response:
    """保存客户端提交的昵称/生日。"""
    try:
        r = parse_request("MasterTitleInfoUpdate", req.body, key_of(req))
    except Exception:
        r = {}

    name = str(r.get("Name") or "").strip()
    month = int(r.get("Month") or 0)
    day = int(r.get("Day") or 0)

    if name:
        obj = {"Name": name, "Month": month, "Day": day}
        player.data.setdefault("sections", {})[EP] = obj
        # mark_dirty 会立即 save()，一次性写进 SQLite 并把该节标记为"已定制"
        player.mark_dirty(EP)

    # 响应体是空消息（MasterTitleInfoUpdate.bin 为 0 字节）
    return reply(req, "MasterTitleInfoUpdate", {})
