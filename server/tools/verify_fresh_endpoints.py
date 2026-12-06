# -*- coding: utf-8 -*-
"""校验：新号下所有"回退模板"的接口不能再吐官方账号的进度。"""
import base64
import json
import sys

sys.path.insert(0, r"D:\BD2SelfHost\server")
import protocol  # noqa
from routes import Request, ROUTES, load_routes  # noqa
import dispatch  # noqa

load_routes()
KEY = protocol.FIXED_KEY
UKEY = "0123456789abcdef0123456789abcdef"

# 这些端点没有专门路由 -> 走 _raw_response 的模板回退
TARGETS = ["AllCharRefresh", "EventMissionInfo", "EventRewardHistory", "FishingItemInfo",
           "HuntDispatchInfo", "MonsterHuntDeckInfo", "PackEventBattleInfo",
           "PackEventStoryInfo", "PictorialBookInfo", "TodayQuestInfo"]

# 官方账号指纹：出现任何一个就说明旧内容漏进来了
FINGERPRINTS = ["32010837", "断云轮", "Guest_32010837"]


def call(endpoint):
    req = Request(method="PUT", path="/" + endpoint, endpoint=endpoint,
                  headers={}, body=b"", user={"UserKey": UKEY})
    body = dispatch.envelope(endpoint, req)
    env = json.loads(body.decode())
    data = env.get("data") or ""
    if not data:
        return {}
    inner = protocol.aes.decrypt(data, UKEY)
    raw = base64.b64decode(inner.strip())
    return protocol.decode(endpoint + "Response", raw)


bad = []
print(f"  {'端点':24} {'列表字段（应全空）'}")
for ep in TARGETS:
    try:
        obj = call(ep)
    except Exception as e:
        print(f"  {ep:24} 解码失败: {type(e).__name__}: {e}")
        bad.append(f"{ep} 解码失败")
        continue
    lists = {k: len(v) for k, v in obj.items() if isinstance(v, list)}
    nonempty = {k: n for k, n in lists.items() if n}
    flag = "OK " if not nonempty else "!! "
    if nonempty:
        bad.append(f"{ep} 仍有非空列表 {nonempty}")
    print(f"  {flag}{ep:24} {lists if lists else '(无列表字段)'}")

    text = json.dumps(obj, ensure_ascii=False)
    for fp in FINGERPRINTS:
        if fp in text:
            bad.append(f"{ep} 含官方指纹 {fp}")

print()
if bad:
    print("发现问题:")
    for b in bad:
        print("  -", b)
    sys.exit(1)
print("模板回退接口校验通过：没有官方账号残留。")
