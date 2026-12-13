# -*- coding: utf-8 -*-
"""L0-L5 协议与真实业务完成度客观审计工具（基于 AST + 注册表 + 模板 + TCP 网关实查）。"""
from __future__ import annotations

import ast
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER_DIR = os.path.dirname(HERE)
if SERVER_DIR not in sys.path:
    sys.path.insert(0, SERVER_DIR)

INTENTIONALLY_UNIMPLEMENTED = {
    "CashBonusInfo",
    "CashBonusReward",
    "CashShopPurchaseCountInfo",
    "ClearPackageReward",
    "CustomPackageSelectionInfo",
    "CustomPackageSelectionSave",
    "CancelLeaveUser",
    "LeaveUser",
    "LoginEvent",
    "PlatformLogin",
    "SelectPlatformOtherData",
}

SINGLEPLAYER_CONVENIENCE_ENDPOINTS = {
    "GachaBuy", "GachaMultiBuy", "CashShopBuy", "PassBuy", "PvpBattleEnd",
    "GuildRaidPresetUse", "GuildInitInfo", "SupporterBorrow",
}


def _collect_route_handlers() -> dict[str, dict]:
    routes_dir = os.path.join(SERVER_DIR, "routes")
    handlers: dict[str, dict] = {}
    for fn in sorted(os.listdir(routes_dir)):
        if not fn.endswith(".py") or fn.startswith("_"):
            continue
        fp = os.path.join(routes_dir, fn)
        src = open(fp, encoding="utf-8").read()
        tree = ast.parse(src, filename=fp)
        for node in tree.body:
            if not isinstance(node, ast.FunctionDef):
                continue
            eps: list[str] = []
            for dec in node.decorator_list:
                if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Name) and dec.func.id == "route":
                    if dec.args and isinstance(dec.args[0], ast.Constant) and isinstance(dec.args[0].value, str):
                        eps.append(dec.args[0].value)
            if not eps:
                continue
            seg = ast.get_source_segment(src, node) or ""
            uses_strict = "parse_req_strict" in seg
            uses_domain = ("_dom." in seg) or ("domain." in seg) or ("pass_service" in seg)
            uses_proj = "projectors." in seg or "project_" in seg
            uses_repo = "_repo." in seg or "repo." in seg
            uses_templates = "templates." in seg
            uses_gamedata = "gamedata." in seg
            uses_uow = "UnitOfWork" in seg
            writes_hint = any(
                k in seg for k in (
                    ".upsert_", ".save_", ".set_", ".delete_", ".add_", ".remove_",
                    ".grant_", ".consume_", ".buy", ".sell", ".claim", ".clear",
                    ".create_", ".update_", ".mark_", ".reset_", ".equip_", ".cook",
                    ".alchemy", ".reroll", ".break", ".open", "UnitOfWork",
                )
            )
            for ep in eps:
                handlers[ep] = {
                    "file": fn,
                    "func": node.name,
                    "uses_strict": uses_strict,
                    "uses_domain": uses_domain,
                    "uses_proj": uses_proj,
                    "uses_repo": uses_repo,
                    "uses_templates": uses_templates,
                    "uses_gamedata": uses_gamedata,
                    "uses_uow": uses_uow,
                    "writes_hint": writes_hint,
                }
    return handlers


def compute_report() -> dict:
    import protocol
    from routes import ROUTES, is_readonly_endpoint, load_routes

    load_routes()

    schema = protocol.schema()
    # HTTP 协议端点名集合（去掉 Request/Response 后缀，取成对或请求端点）
    http_eps = sorted({
        k[:-7] for k in schema if k.endswith("Request") and (k[:-7] + "Response") in schema
    })
    tpl_dir = os.path.join(SERVER_DIR, "data", "templates")
    tpl_bins = {
        fn[:-4] for fn in os.listdir(tpl_dir) if fn.endswith(".bin")
    } if os.path.isdir(tpl_dir) else set()

    ast_info = _collect_route_handlers()

    levels: dict[str, list[str]] = {
        "L0": [],
        "L0_TEMPLATE": [],
        "L1": [],
        "L2": [],
        "L3": [],
        "L4": [],
        "L5": [],
    }

    all_tracked = sorted(set(http_eps) | set(ROUTES.keys()))
    for ep in all_tracked:
        if ep not in ROUTES:
            if ep in tpl_bins:
                levels["L0_TEMPLATE"].append(ep)
            else:
                levels["L0"].append(ep)
            continue

        info = ast_info.get(ep)
        if info is None:
            # 动态注册或 _req 辅助绑定：读取路线源码按是否只读判断
            if is_readonly_endpoint(ep):
                levels["L3"].append(ep)
            else:
                levels["L4"].append(ep)
            continue

        is_ro = is_readonly_endpoint(ep)
        if not (info["uses_domain"] or info["uses_proj"] or info["uses_repo"] or info["uses_templates"] or info["uses_gamedata"]):
            levels["L1"].append(ep)
        elif info["uses_templates"] and not (info["uses_domain"] or info["uses_proj"] or info["uses_repo"]):
            levels["L2"].append(ep)
        elif info["uses_gamedata"] and not (info["uses_domain"] or info["uses_proj"] or info["uses_repo"]):
            levels["L2"].append(ep)
        elif is_ro and not info["writes_hint"]:
            levels["L3"].append(ep)
        elif info["uses_strict"] and (info["uses_domain"] or info["uses_uow"]):
            levels["L5"].append(ep)
        else:
            levels["L4"].append(ep)

    # TCP 统计
    tcp_schema_path = os.path.join(SERVER_DIR, "data", "tcp_schema.json")
    tcp_total_cs = 0
    tcp_impl = 0
    if os.path.isfile(tcp_schema_path):
        ts = json.load(open(tcp_schema_path, encoding="utf-8"))
        msgs = ts.get("messages") or ts
        cs_names = [m for m in msgs if str(m).startswith("CS") and str(m).endswith("Request")]
        tcp_total_cs = len(cs_names)
        tg_src = open(os.path.join(SERVER_DIR, "tcp_gateway.py"), encoding="utf-8").read()
        tcp_impl = sum(1 for m in cs_names if m in tg_src)

    counts = {k: len(v) for k, v in levels.items()}
    return {
        "http_schema_pairs": len(http_eps),
        "routes_registered": len(ROUTES),
        "all_tracked": len(all_tracked),
        "counts": counts,
        "tcp_cs_total": tcp_total_cs,
        "tcp_cs_handled": tcp_impl,
        "intentionally_unimplemented": sorted(INTENTIONALLY_UNIMPLEMENTED),
        "singleplayer_convenience": sorted(SINGLEPLAYER_CONVENIENCE_ENDPOINTS),
        "samples": {k: v[:10] for k, v in levels.items()},
    }


if __name__ == "__main__":
    rep = compute_report()
    print(json.dumps(rep, ensure_ascii=False, indent=2))
