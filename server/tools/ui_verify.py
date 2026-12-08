# -*- coding: utf-8 -*-
"""BD2UiBridge 联调与逐模块验证 CLI。

通过 127.0.0.1:18923 与客户端内的 BepInEx 插件 BD2UiBridge 通信，
并自动关联服务端 requests-*.jsonl 路由日志、Unity /errors 以及 Player.log 异常。
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_URL = os.environ.get("BD2_UI_BRIDGE_URL", "http://127.0.0.1:18923")
SERVER_LOG_DIR = r"D:\BD2SelfHost\server\logs"
PLAYER_LOG_PATH = r"D:\BD2SelfHost\client\state\private\Player.log"


def _http_json(base_url: str, method: str, path: str, body: dict | None = None, timeout: float = 10.0) -> dict:
    url = base_url.rstrip("/") + path
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw)
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        try:
            obj = json.loads(raw)
            obj.setdefault("httpStatus", e.code)
            return obj
        except Exception:
            return {"ok": False, "httpStatus": e.code, "error": raw}


def _latest_req_log() -> str | None:
    files = glob.glob(os.path.join(SERVER_LOG_DIR, "requests-*.jsonl"))
    if not files:
        return None
    files.sort(key=lambda p: os.path.getmtime(p), reverse=True)
    return files[0]


def _file_size(path: str | None) -> int:
    if not path or not os.path.exists(path):
        return 0
    return os.path.getsize(path)


def _read_jsonl_since(path: str | None, offset: int) -> tuple[list[dict], int]:
    if not path or not os.path.exists(path):
        return [], 0
    size = os.path.getsize(path)
    if size < offset:
        offset = 0
    rows = []
    with open(path, "rb") as f:
        f.seek(offset)
        chunk = f.read()
        new_offset = f.tell()
    for line in chunk.decode("utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except Exception:
            pass
    return rows, new_offset


def _read_player_log_exceptions_since(path: str, offset: int) -> list[str]:
    if not os.path.exists(path):
        return []
    size = os.path.getsize(path)
    if size < offset:
        offset = 0
    with open(path, "rb") as f:
        f.seek(offset)
        text = f.read().decode("utf-8", errors="replace")
    hits = []
    keywords = ("Exception", "NullReferenceException", "MissingReferenceException", "[Error]", "Error:")
    for line in text.splitlines():
        if any(k in line for k in keywords):
            hits.append(line.strip())
    return hits


def _capture_baselines(base_url: str) -> dict:
    req_log = _latest_req_log()
    req_off = _file_size(req_log)
    plog_off = _file_size(PLAYER_LOG_PATH)
    err_seq = 0
    try:
        errs = _http_json(base_url, "GET", "/errors?since=999999999", timeout=3.0)
        err_seq = int(errs.get("latestSeq", 0))
    except Exception:
        pass
    return {
        "req_log": req_log,
        "req_off": req_off,
        "plog_off": plog_off,
        "err_seq": err_seq,
    }


def _report_delta(base_url: str, base: dict, wait_sec: float) -> None:
    if wait_sec > 0:
        time.sleep(wait_sec)

    cur_req_log = _latest_req_log()
    req_log = cur_req_log or base["req_log"]
    req_off = 0 if (cur_req_log and base["req_log"] and cur_req_log != base["req_log"]) else base["req_off"]

    rows, _ = _read_jsonl_since(req_log, req_off)
    responses = [r for r in rows if r.get("kind") == "response"]
    requests = [r for r in rows if r.get("kind") != "response" and "endpoint" in r]

    if responses or requests:
        print(f"[服务端路由] 请求={len(requests)} 响应={len(responses)} (日志={os.path.basename(req_log or '')})")
        for r in responses:
            ep = r.get("endpoint")
            et = r.get("error_type")
            ms = r.get("ms")
            bts = r.get("bytes")
            mark = "OK" if et == 0 else f"ERR({et})"
            print(f"  - {ep:<28} {mark:<10} {ms}ms  {bts}B")
        if not responses:
            for r in requests:
                print(f"  - (仅请求) {r.get('endpoint')} len={r.get('body_len')}")
    else:
        print("[服务端路由] 无新增请求")

    try:
        errs = _http_json(base_url, "GET", f"/errors?since={base['err_seq']}", timeout=4.0)
        new_errs = errs.get("errors") or []
        if new_errs:
            print(f"[Unity异常] 新增 {len(new_errs)} 条:")
            for e in new_errs[:10]:
                msg = (e.get("message") or "").splitlines()[0]
                print(f"  - #{e.get('seq')} [{e.get('type')}] {msg}")
        else:
            print("[Unity异常] 无新增")
    except Exception as ex:
        print(f"[Unity异常] 查询失败: {ex}")

    plog_hits = _read_player_log_exceptions_since(PLAYER_LOG_PATH, base["plog_off"])
    if plog_hits:
        print(f"[Player.log] 新增异常关键字 {len(plog_hits)} 行:")
        for line in plog_hits[:10]:
            print(f"  - {line[:200]}")


def cmd_health(args) -> int:
    h = _http_json(args.url, "GET", "/health", timeout=4.0)
    print(json.dumps(h, ensure_ascii=False, indent=2))
    req_log = _latest_req_log()
    if req_log:
        rows, _ = _read_jsonl_since(req_log, 0)
        resps = [r for r in rows if r.get("kind") == "response"]
        bad = [r for r in resps if r.get("error_type", 0) != 0]
        print(f"最新请求日志: {req_log} | 响应数={len(resps)} | error_type!=0 数量={len(bad)}")
    else:
        print("最新请求日志: (暂无)")
    return 0 if h.get("ok") else 1


def cmd_scenes(args) -> int:
    res = _http_json(args.url, "GET", "/scenes", timeout=5.0)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res.get("ok") else 1


def cmd_ui(args) -> int:
    qs = urllib.parse.urlencode({
        "query": args.query or "",
        "limit": args.limit,
        "all": 1 if args.all else 0,
    })
    res = _http_json(args.url, "GET", "/ui?" + qs, timeout=8.0)
    if not res.get("ok"):
        print(json.dumps(res, ensure_ascii=False))
        return 1
    print(f"屏幕: {res.get('screenWidth')}x{res.get('screenHeight')} | 总计={res.get('total')} 显示={res.get('count')}")
    for el in res.get("elements", []):
        inter = " " if el.get("interactable") else "X"
        txt = el.get("text") or ""
        if len(txt) > 36:
            txt = txt[:33] + "..."
        print(
            f"[{el['id']:>10}] {inter} ord={el['sortingOrder']:>4} {el['type']:<16} "
            f"({el['cx']:>6.1f},{el['cy']:>6.1f}) \"{txt}\" | {el['path']}"
        )
    return 0


def cmd_texts(args) -> int:
    res = _http_json(args.url, "GET", f"/texts?limit={args.limit}", timeout=8.0)
    if not res.get("ok"):
        print(json.dumps(res, ensure_ascii=False))
        return 1
    print(f"总文本={res.get('total')} 显示={res.get('count')}")
    for t in res.get("texts", []):
        txt = t.get("text") or ""
        print(f"ord={t['sortingOrder']:>4} ({t['x']:>6.1f},{t['y']:>6.1f}) \"{txt}\" | {t['path']}")
    return 0


def cmd_errors(args) -> int:
    res = _http_json(args.url, "GET", f"/errors?since={args.since}&clear={1 if args.clear else 0}", timeout=5.0)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res.get("ok") else 1


def cmd_click(args) -> int:
    body = {}
    if args.id is not None:
        body["id"] = args.id
    elif args.path:
        body["path"] = args.path
    elif args.text:
        body["text"] = args.text
        body["index"] = args.index
    elif args.xy:
        body["x"] = args.xy[0]
        body["y"] = args.xy[1]
    else:
        print("必须指定 --id / --path / --text / --xy 之一", file=sys.stderr)
        return 2

    base = _capture_baselines(args.url)
    res = _http_json(args.url, "POST", "/click", body=body, timeout=10.0)
    print("点击结果:", json.dumps(res, ensure_ascii=False))
    _report_delta(args.url, base, args.wait)
    return 0 if res.get("ok") else 1


def cmd_drag(args) -> int:
    body = {
        "fromX": args.x1,
        "fromY": args.y1,
        "toX": args.x2,
        "toY": args.y2,
        "steps": args.steps,
    }
    base = _capture_baselines(args.url)
    res = _http_json(args.url, "POST", "/drag", body=body, timeout=12.0)
    print("拖拽结果:", json.dumps(res, ensure_ascii=False))
    _report_delta(args.url, base, args.wait)
    return 0 if res.get("ok") else 1


def cmd_back(args) -> int:
    base = _capture_baselines(args.url)
    res = _http_json(args.url, "POST", "/back", body={}, timeout=10.0)
    print("返回结果:", json.dumps(res, ensure_ascii=False))
    _report_delta(args.url, base, args.wait)
    return 0 if res.get("ok") else 1


def cmd_input(args) -> int:
    body = {"value": args.value}
    if args.id is not None:
        body["id"] = args.id
    elif args.path:
        body["path"] = args.path
    elif args.text:
        body["text"] = args.text
    else:
        print("必须指定 --id / --path / --text 之一", file=sys.stderr)
        return 2

    base = _capture_baselines(args.url)
    res = _http_json(args.url, "POST", "/input", body=body, timeout=10.0)
    print("输入结果:", json.dumps(res, ensure_ascii=False))
    _report_delta(args.url, base, args.wait)
    return 0 if res.get("ok") else 1


def cmd_shot(args) -> int:
    out_abs = os.path.abspath(args.out)
    qs = urllib.parse.urlencode({"scale": args.scale, "out": out_abs})
    res = _http_json(args.url, "GET", "/screenshot?" + qs, timeout=12.0)
    print(json.dumps(res, ensure_ascii=False))
    return 0 if res.get("ok") else 1


def cmd_summary(args) -> int:
    req_log = _latest_req_log()
    if req_log:
        rows, _ = _read_jsonl_since(req_log, 0)
        resps = [r for r in rows if r.get("kind") == "response"]
        uniq = sorted({r.get("endpoint") for r in resps if r.get("endpoint")})
        bad = [r for r in resps if r.get("error_type", 0) != 0]
        print(f"=== 服务端请求日志: {req_log} ===")
        print(f"总响应: {len(resps)} | 独立端点: {len(uniq)} | 失败(error_type!=0): {len(bad)}")
        if uniq:
            print("命中端点:", ", ".join(uniq))
        for b in bad:
            print(f"  [FAIL] {b.get('endpoint')} error_type={b.get('error_type')} ts={b.get('ts')}")
    else:
        print("未找到 requests-*.jsonl")

    try:
        errs = _http_json(args.url, "GET", "/errors?since=0", timeout=4.0)
        elist = errs.get("errors") or []
        print(f"=== Unity /errors 累计: {len(elist)} 条 ===")
        for e in elist[:20]:
            msg = (e.get("message") or "").splitlines()[0]
            print(f"  - #{e.get('seq')} [{e.get('type')}] {msg}")
    except Exception as ex:
        print(f"Unity /errors 不可达: {ex}")

    plog_hits = _read_player_log_exceptions_since(PLAYER_LOG_PATH, 0)
    print(f"=== Player.log 异常关键字: {len(plog_hits)} 行 ===")
    for line in plog_hits[:20]:
        print(f"  - {line[:200]}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="BD2UiBridge 联调验证工具")
    ap.add_argument("--url", default=DEFAULT_URL, help="BD2UiBridge 地址")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("health")
    sub.add_parser("scenes")

    p_ui = sub.add_parser("ui")
    p_ui.add_argument("--query", default="")
    p_ui.add_argument("--limit", type=int, default=200)
    p_ui.add_argument("--all", action="store_true")

    p_txt = sub.add_parser("texts")
    p_txt.add_argument("--limit", type=int, default=250)

    p_err = sub.add_parser("errors")
    p_err.add_argument("--since", type=int, default=0)
    p_err.add_argument("--clear", action="store_true")

    p_clk = sub.add_parser("click")
    p_clk.add_argument("--id", type=int)
    p_clk.add_argument("--path")
    p_clk.add_argument("--text")
    p_clk.add_argument("--index", type=int, default=0)
    p_clk.add_argument("--xy", type=float, nargs=2, metavar=("X", "Y"))
    p_clk.add_argument("--wait", type=float, default=1.5)

    p_drg = sub.add_parser("drag")
    p_drg.add_argument("x1", type=float)
    p_drg.add_argument("y1", type=float)
    p_drg.add_argument("x2", type=float)
    p_drg.add_argument("y2", type=float)
    p_drg.add_argument("--steps", type=int, default=8)
    p_drg.add_argument("--wait", type=float, default=1.0)

    p_bck = sub.add_parser("back")
    p_bck.add_argument("--wait", type=float, default=1.0)

    p_inp = sub.add_parser("input")
    p_inp.add_argument("--id", type=int)
    p_inp.add_argument("--path")
    p_inp.add_argument("--text")
    p_inp.add_argument("--value", required=True)
    p_inp.add_argument("--wait", type=float, default=1.0)

    p_sht = sub.add_parser("shot")
    p_sht.add_argument("out")
    p_sht.add_argument("--scale", type=float, default=0.5)

    sub.add_parser("summary")

    args = ap.parse_args()
    handlers = {
        "health": cmd_health,
        "scenes": cmd_scenes,
        "ui": cmd_ui,
        "texts": cmd_texts,
        "errors": cmd_errors,
        "click": cmd_click,
        "drag": cmd_drag,
        "back": cmd_back,
        "input": cmd_input,
        "shot": cmd_shot,
        "summary": cmd_summary,
    }
    return handlers[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
