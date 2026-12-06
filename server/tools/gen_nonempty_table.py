# -*- coding: utf-8 -*-
"""生成"客户端假定列表非空"的核对表（写进 docs/PROGRESS.md）。

依据两层：
  1. 官方样本里该端点的顶层 repeated 字段元素数（data/templates/*.bin 解码）
  2. 客户端源码里的直接索引/硬编码要求（手工登记在 HARD_REQUIREMENTS）

用法：python tools/gen_nonempty_table.py
"""
from __future__ import annotations

import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATES = os.path.join(HERE, "data", "templates")
PROGRESS = os.path.join(HERE, "docs", "PROGRESS.md")
BEGIN = "<!-- BEGIN NONEMPTY -->"
END = "<!-- END NONEMPTY -->"

sys.path.insert(0, HERE)
import protocol  # noqa: E402

# 手工登记：从客户端源码确认过的硬要求
HARD_REQUIREMENTS = {
    "ServerInfo": ("InfoList", "≥1", "`InfoList.ToList()[0]` 直接取（ὩὣὦὮὡὬὦὮὦὭὢ.cs:5344）"),
    "PackInfo": ("PackInfo", "含 Id=1/21", "旧资料踩坑：缺 21 会崩 `PackDBInfo id:21`"),
    "PresetInfo": ("PresetInfo", "≥1", "按 `Count >` 保护（安全）；我们生成 5 条"),
    "GuildRaidPresetInfo": ("PresetInfo", "≥1", "按 `Count >` 保护（安全）；我们生成 5 条"),
    "CharInfo": ("CharInfo", "≥1", "角色列表为空则大厅无角色可上阵"),
    "Attendance": ("AttendanceAlwaysInfo", "≥1", "签到 UI 按列表渲染"),
}

# 只统计这些端点的顶层 repeated 字段（= 客户端会遍历的列表）
EXTRA = ["ServerInfo", "PresetInfo", "GuildRaidPresetInfo", "CharInfo", "CostumeInfo",
         "ItemInfo", "EquipInfo", "DeckInfo", "GachaInfo", "MailInfo", "MissionInfo",
         "Attendance", "AttendanceInfo", "PackInfo", "QuestMaxClearInfo", "PassInfo",
         "CashShopInfo", "TutorialInfo", "CharPartnerInfo", "EventScheduleInfo",
         "ScheduleInfo", "ChargeCostInfo", "AchievementInfo", "AchievementInfo"]


def main() -> None:
    rows = []
    for p in sorted(glob.glob(os.path.join(TEMPLATES, "*.bin"))):
        ep = os.path.splitext(os.path.basename(p))[0]
        with open(p, "rb") as f:
            raw = f.read()
        if not raw:
            continue
        msg = ep + "Response"
        try:
            obj = protocol.decode(msg, raw)
        except Exception:
            continue
        spec = protocol.schema().get(msg) or {}
        lists = []
        for num, f in (spec.get("fields") or {}).items():
            if f["type"].startswith("repeated:"):
                val = obj.get(f["name"]) or []
                if val:
                    lists.append((f["name"], len(val)))
        if not lists and ep not in EXTRA:
            continue
        rows.append((ep, lists))

    out = []
    out.append("| 端点 | 顶层列表字段（官方样本元素数） | 最小要求 | 依据 |")
    out.append("|---|---|---|---|")
    for ep, lists in rows:
        if ep in HARD_REQUIREMENTS:
            field, need, why = HARD_REQUIREMENTS[ep]
            shown = ", ".join(f"`{n}`×{c}" for n, c in lists) or "（官方样本为空）"
            out.append(f"| `{ep}` | {shown} | {need} | {why} |")
            continue
        shown = ", ".join(f"`{n}`×{c}" for n, c in lists)
        need = "≥1" if lists else "—"
        out.append(f"| `{ep}` | {shown} | {need} | 官方样本非空，客户端按列表渲染 |")

    # 补充：没有样本的端点（只有 schema）
    for ep, (field, need, why) in HARD_REQUIREMENTS.items():
        if any(r[0] == ep for r in rows):
            continue
        out.append(f"| `{ep}` | （无样本） | {need} | {why} |")

    block = BEGIN + "\n" + "\n".join(out) + "\n" + END

    with open(PROGRESS, encoding="utf-8") as f:
        doc = f.read()
    if BEGIN in doc and END in doc:
        doc = re.sub(re.escape(BEGIN) + r".*?" + re.escape(END), block, doc, flags=re.S)
    else:
        doc = doc + "\n\n" + block + "\n"
    with open(PROGRESS, "w", encoding="utf-8") as f:
        f.write(doc)
    print(f"已生成 {len(rows)} 行非空要求表 -> {PROGRESS}")


if __name__ == "__main__":
    main()
