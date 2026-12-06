# -*- coding: utf-8 -*-
"""生成 `docs/DYNAMIC_COVERAGE.md`：动态生成覆盖率 + 缺口清单。

数据来源
--------
* 代码：`routes` 里注册的 handler（= 动态生成）、`data/templates/*.bin`（= 官方模板）
* 运行期：`state/coverage.json`（服务端每次响应记录实际用了哪种来源）
* 必做清单：`tools/gen_coldstart.py` 的冷启动顺序（25 步 + 58 个批量项）

用法：python tools/report_coverage.py
"""
from __future__ import annotations

import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "tools"))

PROGRESS = os.path.join(HERE, "docs", "DYNAMIC_COVERAGE.md")

# 每个端点的"缺口说明"（人工维护，没有就写通用提示）
GAP_HINTS = {
    "PackInfo": "需要按进度生成章节列表（当前 handler 已是动态，缺 quest 级解锁逻辑）",
    "ContentOpen": "需要实现 ContentOpen 的开放条件",
    "QuestMaxClearInfo": "由 PackInfo 投影，随 PackInfo 一起补",
    "CharInfo": "动态已实现（state/player.py）",
    "CostumeInfo": "动态已实现",
    "ItemInfo": "动态已实现",
    "EquipInfo": "动态已实现",
    "DeckInfo": "动态已实现（含槽位校验）",
    "FieldDeckInfo": "动态已实现（引用真实角色）",
    "LoginUser": "动态已实现（固定本地账号）",
    "TutorialInfo": "需要按 progress.tutorial_clear 生成",
    "Attendance": "需要按签到进度生成",
    "MissionInfo": "需要按任务进度生成",
}


# 真机验证发现的问题（人工登记，写进报告末尾）
REAL_DEVICE_FINDINGS = [
    ("ActiveMap",
     "真机验证发现：ActiveMap 被当成只读回空，客户端格子激活上报被丢弃 → 卡加载幕布",
     "ActiveMap 是写接口；已改为按 MapId upsert 进 PackInGameInfo.MapActiveInfo，并在 PackInGameInfo 返回真实状态。"),
    ("HuntingGroundInfo",
     "真机验证发现：单数 HuntingGroundInfo 无路由 → 模板回 pack1 怪物 201~205 → DataNotFoundException",
     "已按当前包生成（pack21 无狩猎场 → 空怪 + PackId=21），并在模板兜底加 packdata.sanitize 全局过滤。"),
    ("MonsterInfo",
     "真机验证发现：pack21 里出现别包的 FieldMonster id → DataNotFoundException → 崩溃",
     "模板 MonsterInfo 来自别的包；已改为按当前包 FieldMonsterTable 生成，并加了跨包 id 过滤。"),
    ("DeckInfo",
     "新号队伍被补齐成 5 人（应只有拉德尔 1 人）",
     "_rebuild 曾按 SLOTS=5 补满；已改为跟随状态槽位数，状态为空也只给 1 个。"),
    ("QuestUpdate",
     "真机验证发现：移动触发任务上报后 RefreshQuestCondition NRE（PackManager.cs:1628-1682）",
     "根因：PackInGameInfo.QuestInfo 只回了官方样本里 1 条任务，客户端 GetCurrentPackQuest 查不到 → null。"
     "已从客户端 QuestTable1 生成 99 条任务写进种子，QuestUpdate 改为动态更新 Value/ObjectId。"),
]


def load_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default if default is not None else {}


def main() -> None:
    from gen_coldstart import ORDER, BATCH_PATHS
    from routes import load_routes

    routes = set(load_routes())
    tpl = {os.path.splitext(x)[0] for x in os.listdir(os.path.join(HERE, "data", "templates"))
           if x.endswith(".bin")}
    cov = (load_json(os.path.join(HERE, "state", "coverage.json"), {}) or {}).get("endpoints", {})

    cold = []
    for method, ep, _note in ORDER:
        if method == "BATCH":
            cold.extend(BATCH_PATHS)
        else:
            cold.append(ep)
    cold_set = set(cold)
    # 保持冷启动顺序，再接上其余已注册 handler
    ordered = list(dict.fromkeys(cold + sorted(routes)))

    def impl(ep):
        if ep in routes:
            return "动态"
        if ep in tpl:
            return "模板"
        return "空结构"

    def runtime(ep):
        rec = cov.get(ep) or {}
        if not rec:
            return "-"
        counts = {k: int(rec.get(k, 0)) for k in ("dynamic", "template", "empty", "error")}
        if not any(counts.values()):
            return "-"
        best = max(counts, key=counts.get)
        return f"{best}×{counts[best]}"

    rows = []
    n_dyn = n_tpl = n_empty = 0
    gaps = []
    for ep in ordered:
        kind = impl(ep)
        if kind == "动态":
            n_dyn += 1
        elif kind == "模板":
            n_tpl += 1
        else:
            n_empty += 1
        required = "是" if ep in cold_set else "-"
        gap = ""
        if required == "是" and kind != "动态":
            gap = GAP_HINTS.get(ep, "需要用状态生成（当前回官方模板/空结构）")
            gaps.append((ep, kind, gap))
        rows.append((ep, kind, required, runtime(ep), gap))

    lines = []
    lines.append("# 动态生成覆盖率")
    lines.append("")
    lines.append("> 由 `tools/report_coverage.py` 生成；`运行期来源` 取自 `state/coverage.json`，")
    lines.append("> 只有真机/接口真实调用过的端点才有这一列。")
    lines.append("")
    lines.append(f"- 端点总数（冷启动 83 + 已注册 handler）：**{len(rows)}**")
    lines.append(f"- 动态生成：**{n_dyn}** / 官方模板：**{n_tpl}** / 空结构：**{n_empty}**")
    lines.append(f"- 冷启动必需但仍是模板/空结构：**{len(gaps)}**")
    lines.append("")
    lines.append("| 端点 | 实现 | 冷启动必需 | 运行期来源 | 缺口 |")
    lines.append("|---|---|---|---|---|")
    for ep, kind, req, rt, gap in rows:
        mark = "✅" if kind == "动态" else ("⚠️" if kind == "模板" else "❌")
        lines.append(f"| `{ep}` | {mark} {kind} | {req} | {rt} | {gap} |")

    lines.append("")
    lines.append("## 缺口清单（冷启动必需、但还没动态生成）")
    lines.append("")
    if gaps:
        for ep, kind, gap in gaps:
            lines.append(f"- **`{ep}`**（{kind}）：{gap}")
    else:
        lines.append("- 无")
    lines.append("")
    lines.append("## 真机验证发现（缺口来源）")
    lines.append("")
    for ep, what, detail in REAL_DEVICE_FINDINGS:
        lines.append(f"- **{ep}**：{what}")
        lines.append(f"  - {detail}")
    lines.append("")
    lines.append("## 怎么更新")
    lines.append("")
    lines.append("1. 实现/修改某个端点的 handler（`routes/*.py` 注册到 `ROUTES`）；")
    lines.append("2. 跑一次真机或 `fresh_boot_check.py` 让 `coverage.json` 记录实际来源；")
    lines.append("3. `python tools/report_coverage.py` 重新生成本文件。")

    os.makedirs(os.path.dirname(PROGRESS), exist_ok=True)
    with open(PROGRESS, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"已生成 {PROGRESS}: {len(rows)} 个端点，动态 {n_dyn} / 模板 {n_tpl} / 空 {n_empty}，缺口 {len(gaps)}")


if __name__ == "__main__":
    main()
