# -*- coding: utf-8 -*-
"""Debug 控制台（单机用途）：直接改服务端状态，给角色/道具/货币/解锁。

设计要点
--------
* 跑在**同一个进程**里（`app.py` 启动时拉一个线程），所以改的是服务器内存里的
  `state.player`，立刻对后续请求生效；不需要重启服务端。
* 写完 `player.save()` 落盘，重启服务端也不丢。
* 客户端有缓存：改完**重启客户端**才能看到（单机够用）。

地址：http://127.0.0.1:8899/admin
"""
from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from config import config
from protocol import now_ms
from state.player import player

HERE = os.path.dirname(os.path.abspath(__file__))
CHAR_TABLE = r"D:\BD2SelfHost\analysis\export\common\CharTable.jsonl"
CHAR_NAMES = os.path.join(os.path.expanduser("~"), "AppData", "LocalLow", "Gamfs",
                          "BrownDust II", "bd2_offline", "char_names.tsv")

_chars_cache = None
_names_cache = None


# ------------------------------------------------------------------ 数据源
def _names() -> dict[int, str]:
    """charId -> 名字（来自 char_names.tsv）。"""
    global _names_cache
    if _names_cache is not None:
        return _names_cache
    out: dict[int, str] = {}
    try:
        with open(CHAR_NAMES, encoding="utf-8") as f:
            for line in f:
                parts = line.rstrip("\n").split("\t")
                if len(parts) >= 2 and parts[0].isdigit():
                    out.setdefault(int(parts[0]), parts[1])
    except Exception:
        pass
    _names_cache = out
    return out


def _char_table() -> list[dict]:
    """基础形态角色表（每个 UniqueCharId 取第一个 Id）。"""
    global _chars_cache
    if _chars_cache is not None:
        return _chars_cache
    rows, seen = [], set()
    try:
        with open(CHAR_TABLE, encoding="utf-8") as f:
            for line in f:
                d = json.loads(line)
                uid = d.get("UniqueCharId")
                if uid in seen:
                    continue
                seen.add(uid)
                rows.append({"Id": d.get("Id"), "UniqueCharId": uid,
                             "DefaultCostumeId": d.get("DefaultCostumeId"),
                             "Name": _names().get(d.get("Id"), str(d.get("Id")))})
    except Exception as e:
        print(f"[admin] CharTable 读取失败: {e}")
    _chars_cache = sorted(rows, key=lambda r: r.get("Id") or 0)
    return _chars_cache


# ------------------------------------------------------------------ 状态操作
def _char_section() -> dict:
    sec = player.data["sections"].setdefault("CharInfo", {})
    sec.setdefault("CharInfo", [])
    return sec


def _costume_section() -> dict:
    sec = player.data["sections"].setdefault("CostumeInfo", {})
    sec.setdefault("CostumeInfo", [])
    return sec


def _item_section() -> dict:
    sec = player.data["sections"].setdefault("ItemInfo", {})
    sec.setdefault("ItemInfo", [])
    return sec


def grant_char(char_id: int, level: int = 100, costume_id: int | None = None) -> dict:
    chars = _char_section()["CharInfo"]
    exist = next((c for c in chars if c.get("Id") == char_id), None)
    if exist:
        exist["Level"] = max(int(exist.get("Level") or 1), level)
        if costume_id:
            exist["UseCostume"] = _ensure_costume(char_id, costume_id, exist["InvenIndex"])
        player.mark_dirty("CharInfo", "CostumeInfo")
        return {"ok": True, "existed": True, "InvenIndex": exist["InvenIndex"]}

    inven = player.next_inven_index()
    costume_inven = _ensure_costume(char_id, costume_id or char_id * 10 + 1, inven)
    chars.append({
        "InvenIndex": inven, "Id": char_id, "Hp": 1000, "Level": level,
        "UseCostume": costume_inven, "TalentLevel": 1, "SolidarityReward": 1,
        "ExpiryTime": 18446744073677151616,
        "ConnectPotentialCostume": char_id * 10 + 1,
    })
    player.mark_dirty("CharInfo", "CostumeInfo")
    return {"ok": True, "existed": False, "InvenIndex": inven}


def _ensure_costume(char_id: int, costume_id: int, char_inven: int) -> int:
    costumes = _costume_section()["CostumeInfo"]
    for c in costumes:
        if c.get("Id") == costume_id:
            return int(c.get("InvenIndex") or 0)
    inven = player.next_inven_index()
    costumes.append({"InvenIndex": inven, "Id": costume_id, "UseChar": char_inven,
                     "Level": 1, "TimeValue": now_ms()})
    return inven


def grant_item(item_id: int, count: int = 1, item_type: int = 1) -> dict:
    items = _item_section()["ItemInfo"]
    for it in items:
        if it.get("Id") == item_id and it.get("Type", item_type) == item_type:
            it["Count"] = int(it.get("Count") or 0) + count
            player.mark_dirty("ItemInfo")
            return {"ok": True, "existed": True, "Count": it["Count"]}
    inven = player.next_inven_index()
    items.append({"InvenIndex": inven, "Id": item_id, "Type": item_type, "Count": count})
    player.mark_dirty("ItemInfo")
    return {"ok": True, "existed": False, "InvenIndex": inven}


def set_currency(**kw) -> dict:
    mapping = {"gold": "Gold", "freeJewelry": "FreeJewelry", "jewelry": "Jewelry",
               "catalyst": "Catalyst", "mileage": "Mileage"}
    changed = {}
    for k, field in mapping.items():
        if k in kw and kw[k] is not None:
            player.user[field] = int(kw[k])
            changed[field] = int(kw[k])
    player.save()
    return {"ok": True, "changed": changed}


def set_level(level: int) -> dict:
    """注意：UserDBInfo 没有 `Level` 字段，等级由客户端按 Exp 查表算出。

    这里用 `Exp = level*1000` 近似（单机够用），同时把 LevelReward 对齐。
    """
    player.user["Exp"] = int(level) * 1000
    player.user["LevelReward"] = int(level)
    player.save()
    return {"ok": True, "level": int(level), "Exp": player.user["Exp"],
            "note": "UserDBInfo 无 Level 字段，按 Exp 近似"}


def unlock_all() -> dict:
    packs = player.data["sections"].setdefault("PackInfo", {}).setdefault("PackInfo", [])
    for p in packs:
        p["ClearQuestCount"] = 9999
    player.mark_dirty("PackInfo", "QuestMaxClearInfo")
    return {"ok": True, "packs": len(packs)}


def grant_all_chars(level: int = 100) -> dict:
    rows = _char_table()
    n = 0
    for r in rows:
        if r.get("Id"):
            grant_char(int(r["Id"]), level, r.get("DefaultCostumeId"))
            n += 1
    return {"ok": True, "granted": n}


def state_summary() -> dict:
    sec = player.data["sections"]
    return {
        "user": player.user,
        "counts": {
            "characters": len((sec.get("CharInfo") or {}).get("CharInfo") or []),
            "costumes": len((sec.get("CostumeInfo") or {}).get("CostumeInfo") or []),
            "items": len((sec.get("ItemInfo") or {}).get("ItemInfo") or []),
            "equips": len((sec.get("EquipInfo") or {}).get("EquipInfo") or []),
        },
        "dirty": player.data["meta"].get("dirty") or [],
        "state_file": player.path,
    }


# ------------------------------------------------------------------ HTTP
HTML = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<title>BD2 单机 Debug 控制台</title>
<style>
body{font-family:system-ui,Segoe UI,Microsoft YaHei;background:#14171c;color:#e6e6e6;margin:0;padding:24px}
h1{font-size:20px;margin:0 0 4px}h2{font-size:15px;margin:22px 0 8px;color:#9fd0ff}
.card{background:#1c2027;border:1px solid #2b3038;border-radius:10px;padding:14px;margin-bottom:14px}
input,button{background:#252a33;color:#e6e6e6;border:1px solid #3a414c;border-radius:6px;padding:6px 10px;font-size:13px}
button{cursor:pointer}button:hover{background:#2f3540}
.ok{color:#7ee787}.err{color:#ff7b72}.muted{color:#8b949e;font-size:12px}
#chars{max-height:280px;overflow:auto;margin-top:8px;font-size:13px;line-height:1.7}
.row{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
</style></head><body>
<h1>BD2 单机 Debug 控制台</h1>
<div class="muted">改完需要<b>重启客户端</b>才能看到（服务端状态已立刻生效）。</div>

<div class="card"><h2>状态</h2><div id="summary" class="muted">加载中…</div>
  <button id="reset-save" onclick="resetSave()">重置存档</button>
  <span id="reset-result" class="muted" role="status"></span>
</div>

<div class="card"><h2>角色</h2>
  <div class="row"><input id="q" placeholder="搜名字或 Id" oninput="renderChars()">
  <button onclick="post('/admin/grant_all_chars',{level:100})">全角色 100 级</button>
  <button onclick="post('/admin/unlock_all',{})">解锁全部卡带</button></div>
  <div id="chars"></div>
</div>

<div class="card"><h2>货币 / 等级</h2>
  <div class="row"><input id="gold" placeholder="金币" size="10"><button onclick="setCur('gold')">设置金币</button>
  <input id="freeJewelry" placeholder="免费钻" size="10"><button onclick="setCur('freeJewelry')">设置免费钻</button>
  <input id="level" placeholder="等级" size="6"><button onclick="setLevel()">设置等级</button></div>
</div>

<div class="card"><h2>道具</h2>
  <div class="row"><input id="itemId" placeholder="itemId" size="10"><input id="itemCount" placeholder="数量" size="8" value="999">
  <button onclick="grantItem()">添加道具</button></div>
</div>

<div class="card"><h2>原始状态</h2><button onclick="loadState()">导出 JSON</button>
  <pre id="raw" class="muted" style="max-height:240px;overflow:auto"></pre></div>

<script>
let CHARS=[];
async function jget(u){const r=await fetch(u);return await r.json()}
async function jpost(u,b){const r=await fetch(u,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b||{})});return await r.json()}
async function resetSave(){
 const button=document.getElementById('reset-save');
 const status=document.getElementById('reset-result');
 if(!confirm('请先关闭游戏。确认清除当前自建服存档并从头开始？'))return;
 button.disabled=true;
 status.textContent='正在重置…';
 try {
  const result=await jpost('/admin/reset_save',{confirm:true});
  if(!result.ok)throw new Error(result.error||'重置失败');
  status.textContent='新档已建立，可以启动游戏。';
  document.getElementById('raw').textContent='';
  await Promise.allSettled([refresh(),loadChars()]);
 } catch(error) {
  status.textContent=error.message;
 } finally {
  button.disabled=false;
 }
}
async function refresh(){const s=await jget('/admin/summary');
 document.getElementById('summary').textContent =
  `OwnerIndex=${s.user.OwnerIndex} 等级=${s.user.Level||'-'} 金币=${s.user.Gold} 免费钻=${s.user.FreeJewelry} | 角色 ${s.counts.characters} / 服装 ${s.counts.costumes} / 道具 ${s.counts.items} / 装备 ${s.counts.equips} | dirty: ${s.dirty.join(',')||'-'}`;}
async function loadChars(){CHARS=await jget('/admin/chars');renderChars()}
function renderChars(){const q=(document.getElementById('q').value||'').toLowerCase();
 const list=CHARS.filter(c=>!q||String(c.Id).includes(q)||(c.Name||'').toLowerCase().includes(q)).slice(0,300);
 document.getElementById('chars').innerHTML=list.map(c=>
  `<span class="row" style="display:inline-flex;margin:2px 8px 2px 0"><button onclick="grantChar(${c.Id})">+</button> ${c.Id} ${c.Name||''}</span>`).join('');}
async function grantChar(id){const r=await jpost('/admin/grant_char',{charId:id,level:100});alert(JSON.stringify(r));refresh()}
async function setCur(k){const v=document.getElementById(k).value;if(!v)return;await jpost('/admin/set_currency',{[k]:parseInt(v)});refresh()}
async function setLevel(){const v=document.getElementById('level').value;if(!v)return;await jpost('/admin/set_level',{level:parseInt(v)});refresh()}
async function grantItem(){const id=parseInt(document.getElementById('itemId').value),c=parseInt(document.getElementById('itemCount').value||'1');
 if(!id)return;const r=await jpost('/admin/grant_item',{itemId:id,count:c});alert(JSON.stringify(r));refresh()}
async function post(u,b){const r=await jpost(u,b);alert(JSON.stringify(r));refresh()}
async function loadState(){document.getElementById('raw').textContent=JSON.stringify(await jget('/admin/state'),null,1)}
refresh();loadChars();
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "BD2Admin/0.1"

    def log_message(self, fmt, *args):
        return

    def _send(self, body: bytes, ctype="application/json; charset=utf-8", status=200):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, status=200):
        self._send(json.dumps(obj, ensure_ascii=False).encode("utf-8"), status=status)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        try:
            return json.loads(self.rfile.read(n).decode("utf-8"))
        except Exception:
            return {}

    def do_GET(self):
        p = urlparse(self.path).path
        if p in ("/", "/admin", "/admin/"):
            return self._send(HTML.encode("utf-8"), "text/html; charset=utf-8")
        if p == "/admin/state":
            return self._json(player.data)
        if p == "/admin/summary":
            return self._json(state_summary())
        if p == "/admin/accounts":
            from store import repo
            return self._json({"current": repo.current_account_id(),
                               "accounts": repo.list_accounts()})
        if p == "/admin/chars":
            have = {c.get("Id") for c in _char_section()["CharInfo"]}
            rows = [dict(c, owned=c["Id"] in have) for c in _char_table()]
            return self._json(rows)
        return self._json({"error": "not found"}, 404)

    def do_POST(self):
        p = urlparse(self.path).path
        b = self._body()
        try:
            with player.lock:
                self._post(p, b)
        except Exception as e:
            return self._json({"ok": False, "error": str(e)}, 500)

    def _post(self, p, b):
        if p == "/admin/reset_save":
            return self._reset_save(b)
        if p == "/admin/grant_char":
            return self._json(grant_char(int(b.get("charId")), int(b.get("level", 100))))
        if p == "/admin/grant_item":
            return self._json(grant_item(int(b.get("itemId")), int(b.get("count", 1)),
                                         int(b.get("itemType", 1))))
        if p == "/admin/set_currency":
            return self._json(set_currency(**b))
        if p == "/admin/set_level":
            return self._json(set_level(int(b.get("level", 1))))
        if p == "/admin/switch_account":
            from store import repo
            owner = int(b.get("owner_index") or 0)
            acct = repo.get_account(owner)
            if acct is None:
                return self._json({"ok": False, "error": f"no account {owner}"}, 404)
            repo.set_current_account(int(acct["id"]))
            player.reload()
            player.seed()
            return self._json({"ok": True, "owner_index": owner, "account_id": acct["id"]})
        if p == "/admin/unlock_all":
            return self._json(unlock_all())
        if p == "/admin/grant_all_chars":
            return self._json(grant_all_chars(int(b.get("level", 100))))
        return self._json({"error": "not found"}, 404)

    def _reset_save(self, body):
        port = self.server.server_port
        hosts = {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"}
        host = self.headers.get("Host", "").lower()
        origin = self.headers.get("Origin")
        if (self.client_address[0] not in ("127.0.0.1", "::1") or host not in hosts
                or (origin is not None and origin != f"http://{host}")):
            return self._json({"ok": False, "error": "请从本机管理台发起重置。"}, 403)
        if (self.headers.get_content_type() != "application/json"
                or not isinstance(body, dict) or body.get("confirm") is not True):
            return self._json({"ok": False, "error": "需要确认重置。"}, 400)
        if os.name == "nt":
            tasks = subprocess.run(["tasklist.exe", "/FI", "IMAGENAME eq BrownDust II.exe", "/FO", "CSV", "/NH"],
                                   capture_output=True, check=True, timeout=5)
            if b'"browndust ii.exe"' in tasks.stdout.lower():
                return self._json({"ok": False, "error": "请关闭游戏后再重置。"}, 409)

        from tools.new_account import build_fresh_state, seed
        seed(build_fresh_state(), player)
        return self._json({"ok": True, "counts": state_summary()["counts"]})


def start_admin() -> ThreadingHTTPServer | None:
    if not config.get("admin.enabled", True):
        return None
    host = str(config.get("admin.host", "127.0.0.1"))
    port = int(config.get("admin.port", 8899))
    srv = ThreadingHTTPServer((host, port), Handler)
    srv.daemon_threads = True
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    print(f"  Debug 控制台: http://{host}:{port}/admin")
    return srv
