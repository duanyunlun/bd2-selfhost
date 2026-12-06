# -*- coding: utf-8 -*-
"""golden_test：把 fixtures 里 169 个端点逐个回放到本机服务端，比对：

  1. 信封：errorType / packetCode / length（且 length 必须 == 内层 base64 长度）
  2. 结构：解码后的 protobuf 消息形状（字段集合 + 类型 + 数组长度），
     值不参与比较（serverNowTime、自增 id、随机奖励等易变字段天然被忽略）

期望值来源：`data/templates/<Endpoint>.bin`（由 build_templates.py 从官方密文恢复的
原始 protobuf 字节，构建时已按 length + base64 + schema 三重校验）。

用法：
    python tools/golden_test.py                       # 默认 http://127.0.0.1:8443
    python tools/golden_test.py --verbose --only CharInfo
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(HERE)
FIXTURES = os.path.join(ROOT, "fixtures")
TEMPLATES = os.path.join(HERE, "data", "templates")

sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "tools"))

import protocol  # noqa: E402
from build_templates import harvest_keys  # noqa: E402

PLAIN = {"MaintenanceInfo", "ServerInfo", "ServerNowTime", "NoticeInfo"}
FIXED = {"LoginUser", "JoinUser"}
STATIC = {"common-dbdata.bin", "common-dbdata.info",
          "news_thum_banner_90.png", "news_thum_banner_91.png",
          "news_thum_banner_93.png", "news_thum_banner_95.png"}
# 单机简化：这些端点故意不回官方内容（空商品/空卡池/全解锁），只校验字段类型
LENIENT_ENDPOINTS = {"CashShopInfo", "ChargeCostInfo", "GachaInfo", "GachaBuy",
                     "PackInfo", "QuestMaxClearInfo", "JoinUser",
                     # 按包生成的内容接口：模板来自别的包，允许条数与官方不同
                     "MonsterInfo", "ActiveMap", "WaypointInfo",
                     "HuntingGroundInfoList", "FieldObjectReward",
                     "FieldMonsterEvent", "PackPreviewInfo",
                     "DeckInfo", "FieldDeckInfo"}

# 故意置空的字段（离线服不联外网）：空串与官方非空串的差异属于预期，不算失败
ALLOWED_MISSING = {
    "ServerInfo": {
        "/InfoList[0]/LogServerInfo",     # 空 = 关闭 loki 日志上报
        "/InfoList[0]/CharServerInfo",    # 空 = 不连聊天 TCP
        "/InfoList[0]/CouponWebInfo",     # 空 = 优惠券页禁用
    },
    # 抽卡已按用户要求取消：回 errorType=9999 + 空 data，不再有奖励字段
    "GachaBuy": {
        "/RewardInfoBundle",
        "/FirstAutoReviveSetCharInvenIndex",
    },
    # JoinUser 改成"从 starter.py 现场生成新账号内容"，不再逐字节复刻官方响应
    # （单机下 LoginUser 恒成功，客户端根本不会调 JoinUser）
    "JoinUser": {
        "/RewardInfoBundle",
    },
}

# 响应体不是 protobuf 信封的接口
JSON_ENDPOINTS = {"StateCheckInfoJson"}


# ------------------------------------------------------------------ shape
def shape_of(v):
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, int):
        return "int"
    if isinstance(v, float):
        return "float"
    if isinstance(v, str):
        return "str"
    if isinstance(v, dict):
        return {k: shape_of(x) for k, x in v.items()}
    if isinstance(v, list):
        return [shape_of(x) for x in v]
    return type(v).__name__


def is_default_value(v) -> bool:
    """proto3 语义：默认值字段可以不出现在序列化结果里，解析后完全等价。"""
    return v is None or v == "" or v == 0 or v == 0.0 or v is False \
        or (isinstance(v, (dict, list)) and not v)


def shape_ok(expected, actual, path="", problems=None, lenient=False):
    """expected 的每个字段都必须在 actual 里，且类型/数组长度一致。

    lenient=True 时（单机简化接口）不强制数组长度相等，只比较前 min(len) 项的形状。
    """
    if problems is None:
        problems = []
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            problems.append(f"{path or '/'}: 期望对象，实际 {type(actual).__name__}")
            return problems
        for k, ev in expected.items():
            if k not in actual:
                if is_default_value(ev):
                    continue          # 空消息/默认值：不写出与写出等价
                if lenient and isinstance(ev, (list, dict)):
                    continue          # 单机简化：空列表/空对象等价于缺字段
                problems.append(f"{path}/{k}: 缺字段")
                continue
            shape_ok(ev, actual[k], f"{path}/{k}", problems, lenient)
        return problems
    if isinstance(expected, list):
        if not isinstance(actual, list):
            problems.append(f"{path}: 期望数组，实际 {type(actual).__name__}")
            return problems
        if not lenient and len(expected) != len(actual):
            problems.append(f"{path}: 数组长度 {len(actual)} != 期望 {len(expected)}")
            return problems
        for i, (e, a) in enumerate(zip(expected, actual)):
            shape_ok(e, a, f"{path}[{i}]", problems, lenient)
        return problems
    et, at = shape_of(expected), shape_of(actual)
    if et != at:
        problems.append(f"{path}: 类型 {at} != 期望 {et}")
    return problems


# ------------------------------------------------------------------ http
class Client:
    def __init__(self, base: str):
        self.base = base.rstrip("/") + "/"
        self.cookie = ""
        self.user_key = ""
        self.user = {}

    def put(self, endpoint: str, body: bytes) -> tuple[int, dict, object]:
        req = urllib.request.Request(self.base + endpoint, data=body, method="PUT")
        req.add_header("Content-type", "multipart/form-datas")
        req.add_header("b2_app_version", "2.40.16")
        req.add_header("market_type", "6")
        if self.cookie:
            req.add_header("cookie", self.cookie)
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                raw = r.read()
                headers = dict(r.headers)
        except urllib.error.HTTPError as e:
            return e.code, {}, {"error": e.read()[:200].decode("utf-8", "replace")}
        try:
            return 200, headers, json.loads(raw.decode("utf-8"))
        except Exception:
            return 200, headers, {"_raw": raw[:400].decode("utf-8", "replace")}

    def login(self) -> tuple[bool, str]:
        req = protocol.encode("LoginUserRequest", {
            "Seq": 1, "AccessToken": "LOCAL", "MarketType": 6, "Version": "2.40.16",
            "EnvInfo": {"IsLive": True, "UseSdk": True},
            "LanguageType": 5, "LanguageSoundType": 3, "BundleOptionType": 1,
            "CountryCode": "CN",
        })
        body = protocol.aes.encrypt(base64.b64encode(req).decode(), protocol.FIXED_KEY).encode()
        status, headers, env = self.put("LoginUser", body)
        if status != 200 or not isinstance(env, dict) or "data" not in env:
            return False, f"HTTP {status} / 响应异常: {str(env)[:140]}"
        try:
            inner = protocol.strip_pkcs7(protocol.aes.decrypt(env["data"], protocol.FIXED_KEY))
            obj = protocol.decode("LoginUserResponse", base64.b64decode(inner))
        except Exception as e:
            return False, f"LoginUser 解密失败: {e}"
        self.user = obj.get("UserInfo") or {}
        self.user_key = self.user.get("UserKey") or ""
        if len(self.user_key.encode()) != 32:
            return False, f"UserKey 不是 32 字节: {self.user_key!r}"
        for k, v in headers.items():
            if k.lower() == "set-cookie":
                self.cookie = v.split(";")[0].strip()
        if not self.cookie:
            return False, "响应头没有 Set-Cookie: s=..."
        return True, f"UserKey={self.user_key} cookie={self.cookie}"


# ------------------------------------------------------------------ 请求体
def _valid_proto(msg: str, raw: bytes) -> bool:
    try:
        protocol.decode(msg, raw)
        return True
    except Exception:
        return False


def build_request(name: str, fx: dict, keys: list[str], client: Client) -> tuple[bytes | None, str]:
    req = fx.get("request") or {}
    raw_b64 = req.get("raw_b64")
    if not raw_b64:
        return None, "无请求样本"
    if name in JSON_ENDPOINTS:
        return base64.b64decode(raw_b64), "原样JSON"
    if name in PLAIN or name in FIXED:
        return raw_b64.encode(), "原样"

    decoded = req.get("decoded")
    msg_req = protocol.request_name(name)
    if isinstance(decoded, dict) and decoded:
        try:
            raw = protocol.encode(msg_req, decoded)
            return protocol.aes.encrypt(base64.b64encode(raw).decode(),
                                        client.user_key).encode(), "decoded"
        except Exception:
            pass

    for k in keys:
        try:
            inner = protocol.strip_pkcs7(protocol.aes.decrypt(raw_b64, k))
            raw = base64.b64decode(inner, validate=True)
        except Exception:
            continue
        if _valid_proto(msg_req, raw):
            return protocol.aes.encrypt(inner.decode("ascii"), client.user_key).encode(), "key"

    # 兜底：schema 默认请求（Seq=1）
    try:
        obj = protocol.fill_defaults(msg_req)
        obj["Seq"] = 1
        raw = protocol.encode(msg_req, obj)
        return protocol.aes.encrypt(base64.b64encode(raw).decode(),
                                    client.user_key).encode(), "default"
    except Exception:
        return None, "无可用请求"


def decode_envelope(name: str, env: dict, client: Client):
    data = env.get("data")
    if not isinstance(data, str):
        raise ValueError("data 不是字符串")
    if name in PLAIN:
        inner = data
    else:
        key = protocol.FIXED_KEY if name in FIXED else client.user_key
        inner = protocol.strip_pkcs7(protocol.aes.decrypt(data, key)).decode("utf-8", "replace")
        inner = inner.rstrip("\x00")
    return inner, base64.b64decode(inner)


# ------------------------------------------------------------------ 期望值
def load_expected() -> tuple[dict, dict]:
    bins, meta = {}, {}
    idx_path = os.path.join(TEMPLATES, "index.json")
    if os.path.exists(idx_path):
        with open(idx_path, encoding="utf-8") as f:
            meta = json.load(f)
    if os.path.isdir(TEMPLATES):
        for fn in os.listdir(TEMPLATES):
            if fn.endswith(".bin"):
                with open(os.path.join(TEMPLATES, fn), "rb") as f:
                    bins[fn[:-4]] = f.read()
    return bins, meta


def dynamic_endpoints() -> set:
    """有专门 handler 的端点：长度允许因"省略默认值"而略不同于官方样本，
    但结构必须严格一致（shape_ok 仍然生效）。"""
    try:
        from routes import load_routes
        return set(load_routes())
    except Exception:
        return set()


# ------------------------------------------------------------------ 主流程
def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8443")
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--only", default="")
    args = ap.parse_args()

    dynamic = dynamic_endpoints()
    try:
        from config import config as _cfg
        state_mode = str(_cfg.get("state.mode", "template"))
    except Exception:
        state_mode = "template"
    strict = (state_mode == "template")
    print(f"[mode] state.mode={state_mode} "
          f"{'（严格：与官方字节/结构比对）' if strict else '（非 template：只校验信封与可解析性）'}")

    client = Client(args.url)
    ok, msg = client.login()
    print(f"[login] {msg}")
    if not ok:
        print("登录失败，服务端没起来？")
        sys.exit(2)

    keys = harvest_keys(False)
    bins, meta = load_expected()
    rows = []

    fixtures = []
    for fn in sorted(os.listdir(FIXTURES)):
        if fn.endswith(".json") and not fn.startswith("_"):
            with open(os.path.join(FIXTURES, fn), encoding="utf-8") as f:
                fixtures.append((fn[:-5], json.load(f)))

    for name, fx in fixtures:
        if args.only and args.only != name:
            continue
        if name in STATIC:
            rows.append((name, "SKIP", ["静态资源，非协议端点"]))
            continue
        if name in ("Batch", "BatchRequest"):
            continue                      # 由 run_batch 统一验证
        resp = fx.get("response")
        if not isinstance(resp, dict):
            rows.append((name, "SKIP", ["无单包响应（批量/上报类）"]))
            continue
        env_exp = resp.get("envelope") or {}

        body, how = build_request(name, fx, keys, client)
        if body is None:
            rows.append((name, "FAIL", [f"请求构造失败: {how}"]))
            continue

        status, headers, env = client.put(name, body)
        problems = []
        notes = []
        if status != 200 or not isinstance(env, dict):
            rows.append((name, "FAIL", [f"HTTP {status} / 响应异常 {str(env)[:80]}"]))
            continue

        # ---- 1) 信封
        exp_err = env_exp.get("errorType", 0)
        if exp_err is not None and exp_err >= 0 and name not in LENIENT_ENDPOINTS \
                and env.get("errorType") != exp_err:
            problems.append(f"errorType {env.get('errorType')} != {exp_err}")
        elif isinstance(exp_err, int) and exp_err < 0:
            notes.append(f"官方样本是错误响应 errorType={exp_err}（不比对该字段）")
        exp_pc = env_exp.get("packetCode")
        if isinstance(exp_pc, int) and env.get("packetCode") != exp_pc:
            problems.append(f"packetCode {env.get('packetCode')} != {exp_pc}")

        # ---- 2) 解密 + length
        if name in JSON_ENDPOINTS:
            exp_raw = base64.b64decode(resp["raw_b64"]).decode("utf-8")
            got = json.dumps(env, ensure_ascii=False, sort_keys=True)
            if json.loads(exp_raw).keys() != env.keys():
                problems.append("JSON 字段集不一致")
            rows.append((name, "FAIL" if problems else "PASS", problems or ["JSON 接口"]))
            continue

        try:
            inner, proto_bytes = decode_envelope(name, env, client)
        except Exception as e:
            rows.append((name, "FAIL", problems + [f"解密失败: {e}"]))
            continue
        if env.get("length") != len(inner):
            problems.append(f"length {env.get('length')} != 内层 base64 长度 {len(inner)}")
        if name not in PLAIN and name not in dynamic and name not in ("LoginUser", "JoinUser") \
                and isinstance(env_exp.get("length"), int) and env_exp["length"] != len(inner):
            problems.append(f"length {len(inner)} != 官方 {env_exp['length']}")

        # ---- 3) 结构
        expected_pb = bins.get(name)
        if expected_pb is None:
            # 没有模板就从官方密文现解（登录类等）
            for k in keys + [protocol.FIXED_KEY]:
                try:
                    inner_e = protocol.strip_pkcs7(protocol.aes.decrypt(
                        json.loads(base64.b64decode(resp["raw_b64"]).decode())["data"], k))
                    candidate = base64.b64decode(inner_e, validate=True)
                    if _valid_proto(name + "Response", candidate):
                        expected_pb = candidate
                        break
                except Exception:
                    continue
        bytes_equal = expected_pb is not None and expected_pb == proto_bytes
        act_obj = None
        try:
            act_obj = protocol.decode(name + "Response", proto_bytes)
        except Exception:
            pass
        if not strict:
            # 非 template 模式：状态是"全新账号"，与官方样本结构必然不同，只要求能解析
            pass
        elif expected_pb is not None and not bytes_equal:
            try:
                exp_obj = protocol.decode(name + "Response", expected_pb)
                problems += shape_ok(exp_obj, act_obj or {},
                                     lenient=(name in LENIENT_ENDPOINTS))
            except Exception as e:
                problems.append(f"结构解码失败: {e}")
        elif expected_pb is None:
            problems.append("无期望样本可比")

        # ---- 4) Seq 回显（只有 RecipeInfo / FieldObjectResearch 的 Response 带 Seq 字段）
        spec = protocol.schema().get(name + "Response") or {}
        has_seq = any(f.get("name") == "Seq" for f in (spec.get("fields") or {}).values())
        if has_seq:
            try:
                req_raw = protocol.decode_request(name, body, client.user_key)
                req_obj = protocol.decode(protocol.request_name(name), req_raw)
                want = req_obj.get("Seq")
                got = (act_obj or {}).get("Seq")
                if want is not None and got != want:
                    problems.append(f"Seq 未回显: 响应 {got} != 请求 {want}")
            except Exception as e:
                problems.append(f"Seq 校验失败: {e}")

        note = f"请求:{how}"
        if bytes_equal:
            note += " / 字节与官方一致"

        # 故意置空的字段：记为预期差异
        allow = ALLOWED_MISSING.get(name, set())
        if allow and problems:
            kept = []
            for p in problems:
                if any(str(p).startswith(a) for a in allow):
                    note += " / 预期差异(离线禁用)"
                else:
                    kept.append(p)
            problems = kept

        rows.append((name, "FAIL" if problems else "PASS", problems or [note]))

    # ------------------------------------------------------------ Batch
    if not args.only:
        rows.append(run_batch(client, keys, dict(fixtures)))

    # ------------------------------------------------------------ 汇总
    order = {"PASS": 0, "FAIL": 1, "SKIP": 2}
    rows.sort(key=lambda r: (order[r[1]], r[0]))
    n_pass = sum(1 for r in rows if r[1] == "PASS")
    n_fail = sum(1 for r in rows if r[1] == "FAIL")
    n_skip = sum(1 for r in rows if r[1] == "SKIP")
    n_bytes = sum(1 for r in rows if r[1] == "PASS" and any("字节与官方一致" in str(x) for x in r[2]))

    width = max((len(r[0]) for r in rows), default=10)
    print()
    for name, st, notes in rows:
        if st == "PASS" and not args.verbose:
            continue
        print(f"  {st:4s} {name:{width}s}  {'; '.join(str(x) for x in notes)[:170]}")
    total = n_pass + n_fail
    print()
    print(f"总端点 {len(rows)}：PASS {n_pass} / FAIL {n_fail} / SKIP {n_skip}")
    print(f"通过率（不含 SKIP）: {n_pass}/{total} = {100.0 * n_pass / max(total, 1):.1f}%")
    print(f"其中响应 protobuf 字节与官方完全一致: {n_bytes}")
    sys.exit(0 if n_fail == 0 else 1)


def run_batch(client: Client, keys: list[str], fixtures: dict):
    path = os.path.join(FIXTURES, "BatchRequest.json")
    if not os.path.exists(path):
        return ("BatchRequest", "SKIP", ["无样本"])
    with open(path, encoding="utf-8") as f:
        fx = json.load(f)
    raw = (fx.get("request") or {}).get("raw_b64")
    if not raw:
        return ("BatchRequest", "SKIP", ["无请求样本"])
    payload = None
    for k in keys:
        try:
            plain = protocol.strip_pkcs7(protocol.aes.decrypt(raw, k))
            candidate = json.loads(plain.decode("utf-8").rstrip("\x00"))
            if isinstance(candidate, list) and candidate and "path" in candidate[0]:
                payload = candidate
                break
        except Exception:
            continue

    exp = fx.get("response") or {}
    if isinstance(exp, dict) and exp.get("raw_b64"):
        try:
            exp_items = json.loads(base64.b64decode(exp["raw_b64"]).decode("utf-8"))
        except Exception:
            exp_items = []
    else:
        exp_items = exp if isinstance(exp, list) else []

    if payload is None:
        # 录制 key 不可用：按官方响应的 path 列表重建一个等价批量请求
        payload = []
        for it in exp_items:
            p = str(it.get("path") or "")
            name = p.strip("/")
            sub = fixtures.get(name) or {}
            dec = (sub.get("request") or {}).get("decoded")
            try:
                if isinstance(dec, dict) and dec:
                    req_raw = protocol.encode(protocol.request_name(name), dec)
                else:
                    obj = protocol.fill_defaults(protocol.request_name(name))
                    obj["Seq"] = 1
                    req_raw = protocol.encode(protocol.request_name(name), obj)
            except Exception:
                req_raw = b""
            payload.append({"path": p, "requestData":
                            base64.b64encode(req_raw).decode()})
        if not payload:
            return ("BatchRequest", "SKIP", ["无法构造批量请求"])

    body = protocol.aes.encrypt(json.dumps(payload, ensure_ascii=False),
                                client.user_key).encode()
    status, _, arr = client.put("BatchRequest", body)
    if status != 200 or not isinstance(arr, list):
        return ("BatchRequest", "FAIL", [f"HTTP {status}"])

    exp_paths = [it.get("path") for it in exp_items]
    got_paths = [it.get("path") for it in arr]
    problems = []
    missing = [p for p in exp_paths if p not in got_paths]
    if missing:
        problems.append(f"缺 path {missing[:5]}")
    for it in arr:
        rd = it.get("responseData") or {}
        n2 = str(it.get("path", "")).strip("/")
        if rd.get("errorType") != 0:
            problems.append(f"{n2} errorType={rd.get('errorType')}")
            continue
        try:
            inner, _ = decode_envelope(n2, rd, client)
            if rd.get("length") != len(inner):
                problems.append(f"{n2} length 不一致")
        except Exception as e:
            problems.append(f"{n2} 解密失败: {e}")
    return ("BatchRequest", "FAIL" if problems else "PASS",
            problems or [f"请求 {len(payload)} 项 / 回 {len(arr)} 项"])


if __name__ == "__main__":
    main()
