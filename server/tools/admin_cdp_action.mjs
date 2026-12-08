import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const BASE_URL = "http://127.0.0.1:8899";
const EDGE_PATH = "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe";
const CDP_PORT = 19223;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

class CDPClient {
  constructor(wsUrl) {
    this.ws = new WebSocket(wsUrl);
    this.nextId = 1;
    this.pending = new Map();
    this.handlers = new Map();
  }
  async connect() {
    await new Promise((res, rej) => {
      this.ws.addEventListener("open", res, { once: true });
      this.ws.addEventListener("error", rej, { once: true });
    });
    this.ws.addEventListener("message", (ev) => {
      const m = JSON.parse(String(ev.data));
      if (m.id && this.pending.has(m.id)) {
        const p = this.pending.get(m.id);
        this.pending.delete(m.id);
        m.error ? p.reject(new Error(JSON.stringify(m.error))) : p.resolve(m.result);
      } else if (m.method) {
        for (const fn of this.handlers.get(m.method) || []) fn(m.params || {});
      }
    });
  }
  on(method, fn) {
    if (!this.handlers.has(method)) this.handlers.set(method, []);
    this.handlers.get(method).push(fn);
  }
  send(method, params = {}) {
    const id = this.nextId++;
    return new Promise((res, rej) => {
      this.pending.set(id, { resolve: res, reject: rej });
      this.ws.send(JSON.stringify({ id, method, params }));
    });
  }
  async eval(expression) {
    const res = await this.send("Runtime.evaluate", {
      expression,
      awaitPromise: true,
      returnByValue: true,
    });
    if (res.exceptionDetails) {
      throw new Error(JSON.stringify(res.exceptionDetails.exception || res.exceptionDetails));
    }
    return res.result ? res.result.value : undefined;
  }
  async close() {
    if (this.ws.readyState === WebSocket.OPEN) this.ws.close();
  }
}

async function waitCdp(port) {
  for (let i = 0; i < 60; i++) {
    try {
      const r = await fetch(`http://127.0.0.1:${port}/json/list`);
      if (r.ok) {
        const t = (await r.json()).find((x) => x.type === "page");
        if (t?.webSocketDebuggerUrl) return t;
      }
    } catch {}
    await sleep(250);
  }
  throw new Error("CDP timeout");
}

async function main() {
  const action = process.argv[2];
  const arg = process.argv[3] || "";
  const arg2 = process.argv[4] || "";
  const userDataDir = fs.mkdtempSync(path.join(os.tmpdir(), "bd2-cdp-act-"));
  const edge = spawn(
    EDGE_PATH,
    [
      "--headless=new",
      `--remote-debugging-port=${CDP_PORT}`,
      "--window-size=1280,800",
      "--no-first-run",
      `--user-data-dir=${userDataDir}`,
      "about:blank",
    ],
    { stdio: "ignore" }
  );
  let cdp;
  try {
    const t = await waitCdp(CDP_PORT);
    cdp = new CDPClient(t.webSocketDebuggerUrl);
    await cdp.connect();
    await cdp.send("Page.enable");
    await cdp.send("Runtime.enable");
    cdp.on("Page.javascriptDialogOpening", async () => {
      await cdp.send("Page.handleJavaScriptDialog", { accept: true });
    });

    await cdp.send("Page.navigate", { url: `${BASE_URL}/` });
    for (let i = 0; i < 60; i++) {
      const ok = await cdp.eval(`typeof SLOTS !== 'undefined' && Array.isArray(SLOTS) && SLOTS.length > 0 && typeof OPS_CFG !== 'undefined' && Boolean(OPS_CFG && OPS_CFG.gacha)`);
      if (ok) break;
      await sleep(150);
    }

    const click = async (sel) => {
      const ok = await cdp.eval(`(() => {
        const el = document.querySelector(${JSON.stringify(sel)});
        if (!el) return false;
        el.click();
        return true;
      })()`);
      if (!ok) throw new Error(`Missing selector: ${sel}`);
      await sleep(450);
    };
    const setVal = async (sel, val) => {
      await cdp.eval(`(() => {
        const el = document.querySelector(${JSON.stringify(sel)});
        el.value = ${JSON.stringify(String(val))};
        el.dispatchEvent(new Event('input', { bubbles: true }));
        el.dispatchEvent(new Event('change', { bubbles: true }));
      })()`);
      await sleep(120);
    };
    const setChk = async (sel, chk) => {
      await cdp.eval(`(() => {
        const el = document.querySelector(${JSON.stringify(sel)});
        el.checked = ${Boolean(chk)};
        el.dispatchEvent(new Event('change', { bubbles: true }));
      })()`);
      await sleep(120);
    };

    if (action === "notice_mode") {
      await click(`.nav-item[data-tab="ops_misc"]`);
      await setVal("#opNoticeMode", arg);
      await click(`#view-ops_misc button[onclick="saveNoticeMode()"]`);
    } else if (action === "notice_add") {
      await click(`.nav-item[data-tab="ops_misc"]`);
      await setVal("#nTitle", arg);
      await setVal("#nBody", arg2 || "Hot notice body");
      await setChk("#nPin", true);
      await click(`#view-ops_misc button[onclick="addNotice()"]`);
    } else if (action === "notice_del_title") {
      await click(`.nav-item[data-tab="ops_misc"]`);
      const nid = await cdp.eval(`((OPS_CFG.notices||{}).items||[]).find(n=>n.Title===${JSON.stringify(arg)})?.Id||0`);
      if (!nid) throw new Error(`Notice not found: ${arg}`);
      await click(`#noticeListBody button[onclick="deleteNotice(${nid})"]`);
    } else if (action === "hot_mail") {
      await click(`.nav-item[data-tab="mail"]`);
      await cdp.eval(`document.querySelector('#view-mail details.fold').open = true`);
      await setVal("#mTitle", arg || "ADMIN-HOT-LIVE-MAIL");
      await setVal("#mType", "3");
      await setVal("#mId", "0");
      await setVal("#mCount", arg2 || "1111");
      await click(`#view-mail button[onclick="sendCustomMail()"]`);
    } else if (action === "gacha_mode") {
      await click(`.nav-item[data-tab="gacha"]`);
      await setVal("#opGachaMode", arg);
      if (arg2) await setVal("#opGachaFixedCid", arg2);
      await click(`#view-gacha button[onclick="saveGachaConfig()"]`);
    } else if (action === "gacha_free") {
      await click(`.nav-item[data-tab="gacha"]`);
      await setChk("#opGachaFree", arg === "true");
      await click(`#view-gacha button[onclick="saveGachaConfig()"]`);
    } else if (action === "gacha_clear") {
      await click(`.nav-item[data-tab="gacha"]`);
      await cdp.eval(`document.querySelector('#view-gacha details.fold').open = true`);
      await click(`#view-gacha button[onclick="resetGachaState('clear_all')"]`);
    } else if (action === "gacha_toggle_banner") {
      await click(`.nav-item[data-tab="gacha"]`);
      await click(`#gachaBannersBody button[onclick^="toggleBanner(${arg},"]`);
    } else if (action === "shop_free") {
      await click(`.nav-item[data-tab="ops_misc"]`);
      await setChk("#opShopFree", arg === "true");
      await click(`#view-ops_misc button[onclick="saveOverrides()"]`);
    } else if (action === "unlock_lock_ticket") {
      await click(`.nav-item[data-tab="unlocks"]`);
      await sleep(500);
      await click(`#unlocksBody button[onclick="toggleGlobalUnlock('lock',${arg})"]`);
    } else if (action === "switch_slot_name") {
      await click(`.nav-item[data-tab="saves"]`);
      const sid = await cdp.eval(`(SLOTS.find(s=>s.slot_name===${JSON.stringify(arg)})||{}).id||0`);
      if (!sid) throw new Error(`Slot not found: ${arg}`);
      await click(`#slotsBody button[onclick="switchSlot(${sid})"]`);
    } else if (action === "reset_active_save") {
      await click(`.nav-item[data-tab="saves"]`);
      await click("#reset-save");
      await sleep(800);
    } else {
      throw new Error(`Unknown action: ${action}`);
    }

    const toast = await cdp.eval(`document.getElementById('toast-wrap')?.lastElementChild?.textContent || ''`);
    console.log(JSON.stringify({ ok: true, action, arg, arg2, toast }));
  } finally {
    if (cdp) await cdp.close();
    edge.kill("SIGKILL");
    try { fs.rmSync(userDataDir, { recursive: true, force: true }); } catch {}
  }
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
