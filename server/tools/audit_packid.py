# -*- coding: utf-8 -*-
"""审计：哪些「请求带 PackId」的接口，路由里却用了全局 current_pack()。

这是本项目最容易反复出的一类 bug：客户端明确指定了卡带，服务端却按
"当前卡带"回数据，导致跨卡带时 id 对不上（典型表现：进卡带 NRE / 空列表）。
"""
from __future__ import annotations

import inspect
import re
import sys

sys.path.insert(0, r"D:\BD2SelfHost\server")
import protocol  # noqa
from routes import ROUTES, load_routes  # noqa

load_routes()

# 客户端会带 PackId 的请求
has_packid = []
for name, spec in protocol.schema().items():
    if not name.endswith("Request"):
        continue
    fields = spec.get("fields") or {}
    names = {f.get("name") for f in fields.values()}
    if "PackId" in names:
        has_packid.append(name[:-len("Request")])

print(f"  请求带 PackId 的接口: {len(has_packid)} 个\n")
print(f"  {'接口':26} {'有路由':6} {'正确用PackId':12} 结论")
bad = []

# 正确写法：pack = int(r.get("PackId") or 0) or packdata.current_pack()
GOOD_PATTERNS = (
    'int(r.get("PackId")',
    "int(r.get('PackId')",
)
for ep in sorted(has_packid):
    fn = ROUTES.get(ep)
    if fn is None:
        print(f"  {ep:26} {'无':6} {'-':12} 无路由(走模板)")
        continue
    try:
        src = inspect.getsource(fn)
    except Exception:
        src = ""
    uses_cur = "current_pack()" in src
    good = any(p in src for p in GOOD_PATTERNS)
    verdict = ""
    if uses_cur and not good:
        verdict = "!! 主用 current_pack，忽略请求 PackId"
        bad.append(ep)
    elif good:
        verdict = "按请求 PackId（current_pack 仅兜底）"
    print(f"  {ep:26} {'有':6} {'是' if good else '否':12} {verdict}")

print()
if bad:
    print("  需要修：")
    for ep in bad:
        print("   -", ep)
else:
    print("  全部正确使用请求里的 PackId")
