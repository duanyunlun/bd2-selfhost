import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const BASE_URL = "http://127.0.0.1:8899";
const EDGE_PATH = "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe";
const CDP_PORT = 19222;
const SHOT_DIR = "D:\\BD2SelfHost\\reports\\full-e2e-verify-20261208\\screenshots";
const AUDIT_OUT = "D:\\BD2SelfHost\\reports\\full-e2e-verify-20261208\\admin_browser_audit.txt";
const MATRIX_OUT = "D:\\BD2SelfHost\\reports\\full-e2e-verify-20261208\\admin_controls_matrix.json";

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

class CDPClient {
  constructor(wsUrl) {
    this.wsUrl = wsUrl;
    this.ws = null;
    this.nextId = 1;
    this.pending = new Map();
    this.handlers = new Map();
  }

  async connect() {
    this.ws = new WebSocket(this.wsUrl);
    await new Promise((resolve, reject) => {
      this.ws.addEventListener("open", resolve, { once: true });
      this.ws.addEventListener("error", reject, { once: true });
    });
    this.ws.addEventListener("message", (ev) => {
      const msg = JSON.parse(String(ev.data));
      if (msg.id) {
        const p = this.pending.get(msg.id);
        if (p) {
          this.pending.delete(msg.id);
          if (msg.error) p.reject(new Error(JSON.stringify(msg.error)));
          else p.resolve(msg.result);
        }
      } else if (msg.method) {
        const list = this.handlers.get(msg.method) || [];
        for (const fn of list) {
          try {
            fn(msg.params || {});
          } catch {}
        }
      }
    });
  }

  on(method, fn) {
    if (!this.handlers.has(method)) this.handlers.set(method, []);
    this.handlers.get(method).push(fn);
  }

  send(method, params = {}) {
    const id = this.nextId++;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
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
      throw new Error(
        `Eval exception: ${JSON.stringify(res.exceptionDetails.exception || res.exceptionDetails)}`
      );
    }
    return res.result ? res.result.value : undefined;
  }

  async close() {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.close();
    }
  }
}

async function waitForCdpReady(port, timeoutMs = 15000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    try {
      const r = await fetch(`http://127.0.0.1:${port}/json/list`);
      if (r.ok) {
        const list = await r.json();
        const page = list.find((t) => t.type === "page");
        if (page && page.webSocketDebuggerUrl) return page;
      }
    } catch {}
    await sleep(250);
  }
  throw new Error("Timed out waiting for Edge CDP target");
}

async function run() {
  fs.mkdirSync(SHOT_DIR, { recursive: true });
  const userDataDir = fs.mkdtempSync(path.join(os.tmpdir(), "bd2-edge-cdp-"));
  const edge = spawn(
    EDGE_PATH,
    [
      "--headless=new",
      `--remote-debugging-port=${CDP_PORT}`,
      "--window-size=1440,920",
      "--no-first-run",
      "--no-default-browser-check",
      `--user-data-dir=${userDataDir}`,
      "about:blank",
    ],
    { stdio: "ignore" }
  );

  const logs = [];
  const controlsTested = [];
  const log = (line) => {
    const s = `[${new Date().toISOString()}] ${line}`;
    console.log(s);
    logs.push(s);
  };
  const recordControl = (tab, control, detail = "") => {
    controlsTested.push({ tab, control, detail, ok: true });
  };

  let cdp;
  const jsErrors = [];
  const consoleErrors = [];
  const httpFailures = [];
  const httpRequests = [];
  const dialogsSeen = [];
  const dialogQueue = [];
  const reqIdMap = new Map();

  const pushDialogResponse = (accept, promptText = undefined) => {
    dialogQueue.push({ accept, promptText });
  };

  try {
    const target = await waitForCdpReady(CDP_PORT);
    cdp = new CDPClient(target.webSocketDebuggerUrl);
    await cdp.connect();

    await cdp.send("Page.enable");
    await cdp.send("Runtime.enable");
    await cdp.send("Network.enable");

    await cdp.send("Page.addScriptToEvaluateOnNewDocument", {
      source: `
        Object.defineProperty(navigator, 'clipboard', {
          value: {
            writeText: async (txt) => { window.__copiedClipboardLen = (txt || '').length; return Promise.resolve(); },
            readText: async () => ''
          },
          configurable: true
        });
      `,
    });

    cdp.on("Runtime.exceptionThrown", (p) => {
      const desc =
        p.exceptionDetails?.exception?.description ||
        p.exceptionDetails?.text ||
        JSON.stringify(p);
      jsErrors.push(desc);
      log(`[JS EXCEPTION] ${desc}`);
    });

    cdp.on("Runtime.consoleAPICalled", (p) => {
      if (p.type === "error") {
        const text = (p.args || []).map((a) => a.value ?? a.description ?? "").join(" ");
        consoleErrors.push(text);
        log(`[CONSOLE ERROR] ${text}`);
      }
    });

    cdp.on("Network.requestWillBeSent", (p) => {
      reqIdMap.set(p.requestId, { url: p.request.url, method: p.request.method });
    });

    cdp.on("Network.responseReceived", (p) => {
      const url = p.response.url || "";
      const status = p.response.status;
      const reqInfo = reqIdMap.get(p.requestId) || { method: "?" };
      if (url.startsWith(BASE_URL)) {
        httpRequests.push({ method: reqInfo.method, url, status });
        if (status >= 400 && !url.endsWith("/favicon.ico")) {
          httpFailures.push({ method: reqInfo.method, url, status });
          log(`[HTTP FAIL] ${reqInfo.method} ${url} -> ${status}`);
        }
      }
    });

    cdp.on("Page.javascriptDialogOpening", async (p) => {
      const next = dialogQueue.shift() || { accept: true, promptText: undefined };
      dialogsSeen.push({ type: p.type, message: p.message, response: next });
      log(`[DIALOG ${p.type}] "${p.message}" -> accept=${next.accept} text=${next.promptText ?? ""}`);
      await cdp.send("Page.handleJavaScriptDialog", {
        accept: next.accept,
        promptText: next.promptText,
      });
    });

    const waitUntil = async (fnExpr, label, timeoutMs = 15000) => {
      const start = Date.now();
      while (Date.now() - start < timeoutMs) {
        const ok = await cdp.eval(`Boolean(${fnExpr})`);
        if (ok) return;
        await sleep(120);
      }
      throw new Error(`waitUntil timeout: ${label}`);
    };

    const waitIdle = async (ms = 350) => sleep(ms);

    const clickEl = async (selector, label) => {
      const ok = await cdp.eval(`(() => {
        const el = document.querySelector(${JSON.stringify(selector)});
        if (!el) return { found: false };
        if (el.disabled) return { found: true, disabled: true };
        el.scrollIntoView({ block: 'center', inline: 'center' });
        el.click();
        return { found: true, disabled: false, text: (el.innerText || el.value || '').trim() };
      })()`);
      if (!ok.found) throw new Error(`Element not found for click [${label}]: ${selector}`);
      if (ok.disabled) throw new Error(`Element disabled for click [${label}]: ${selector}`);
      await waitIdle(300);
      return ok;
    };

    const setInput = async (selector, value, waitMs = 150) => {
      const ok = await cdp.eval(`(() => {
        const el = document.querySelector(${JSON.stringify(selector)});
        if (!el) return false;
        el.value = ${JSON.stringify(String(value))};
        el.dispatchEvent(new Event('input', { bubbles: true }));
        el.dispatchEvent(new Event('change', { bubbles: true }));
        return true;
      })()`);
      if (!ok) throw new Error(`Input not found: ${selector}`);
      await waitIdle(waitMs);
    };

    const setChecked = async (selector, checked, waitMs = 200) => {
      const ok = await cdp.eval(`(() => {
        const el = document.querySelector(${JSON.stringify(selector)});
        if (!el) return false;
        if (Boolean(el.checked) !== ${Boolean(checked)}) {
          el.checked = ${Boolean(checked)};
          el.dispatchEvent(new Event('change', { bubbles: true }));
        }
        return true;
      })()`);
      if (!ok) throw new Error(`Checkbox not found: ${selector}`);
      await waitIdle(waitMs);
    };

    const getLastToast = async () =>
      cdp.eval(`(() => {
        const wrap = document.getElementById('toast-wrap');
        if (!wrap || !wrap.lastElementChild) return null;
        return {
          text: wrap.lastElementChild.textContent.trim(),
          isErr: wrap.lastElementChild.classList.contains('err')
        };
      })()`);

    const assertToastOk = async (actionLabel) => {
      await waitIdle(380);
      const t = await getLastToast();
      log(`[TOAST ${actionLabel}] ${JSON.stringify(t)}`);
      if (t && t.isErr) {
        throw new Error(`Error toast on ${actionLabel}: ${t.text}`);
      }
      return t;
    };

    const shot = async (filename) => {
      const res = await cdp.send("Page.captureScreenshot", { format: "png" });
      const out = path.join(SHOT_DIR, filename);
      fs.writeFileSync(out, Buffer.from(res.data, "base64"));
      log(`[SHOT] ${out}`);
    };

    const clickTab = async (tabName) => {
      await clickEl(`.nav-item[data-tab="${tabName}"]`, `tab:${tabName}`);
      await waitUntil(
        `document.getElementById('view-${tabName}')?.classList.contains('active')`,
        `view-${tabName} active`
      );
      await waitIdle(300);
    };

    // 0. Navigate & wait initial hydration
    log(`Navigating to ${BASE_URL}/`);
    await cdp.send("Page.navigate", { url: `${BASE_URL}/` });
    await waitUntil(
      `(document.getElementById('ovOwner')?.textContent || '').trim() !== '-' && (SLOTS && SLOTS.length >= 2) && ((OPS_CFG.gacha||{}).schedules||[]).length > 0`,
      "initial admin load"
    );
    const activeSlotId = await cdp.eval(`(SLOTS.find(s => s.is_active) || {}).id`);
    log(`Initial admin load OK (activeSlotId=${activeSlotId})`);

    // =========================================================================
    // HEADER + NAV + JUMP BUTTONS
    // =========================================================================
    log("=== 1. HEADER & NAV & JUMP BUTTONS ===");
    await clickEl(`button[onclick="refreshAll()"]`, "refreshAll");
    await assertToastOk("refreshAll");
    recordControl("header", "refreshAll");

    for (const tab of ["overview", "saves", "mail", "gacha", "events", "ops_misc", "unlocks", "export"]) {
      await clickTab(tab);
      recordControl("sidebar", `nav-${tab}`);
    }
    await clickTab("overview");

    // All 6 Overview jump buttons
    for (const [sel, expectedTab] of [
      [`#view-overview button[onclick="switchTab('saves')"]`, "saves"],
      [`#view-overview .bento .card:first-child button[onclick="switchTab('saves')"]:last-child`, "saves"],
      [`#view-overview button[onclick="switchTab('gacha')"]`, "gacha"],
      [`#view-overview button[onclick="switchTab('mail')"]`, "mail"],
      [`#view-overview button[onclick="switchTab('events')"]`, "events"],
      [`#view-overview button[onclick="switchTab('ops_misc')"]`, "ops_misc"],
    ]) {
      await clickTab("overview");
      await clickEl(sel, `jump:${expectedTab}`);
      await waitUntil(`document.getElementById('view-${expectedTab}')?.classList.contains('active')`, `jump->${expectedTab}`);
      recordControl("overview", `jump-${expectedTab}`, sel);
    }

    // =========================================================================
    // TAB 1: OVERVIEW
    // =========================================================================
    log("=== 2. TAB: overview (every quick control & row action) ===");
    await clickTab("overview");

    await clickEl(`#view-overview button[onclick*="postAction('/admin/unlock_all'"]`, "ov unlock_all");
    await assertToastOk("ov unlock_all");
    recordControl("overview", "btn-unlock_all");

    // Quick mail 4x inputs + buttons
    for (const [inp, val, btnSel, lbl] of [
      ["#ovDia", "3333", `button[onclick="sendQuickMail(3,0,'ovDia','免费钻')"]`, "ovDia"],
      ["#ovGold", "44444", `button[onclick="sendQuickMail(4,0,'ovGold','金币')"]`, "ovGold"],
      ["#ovCat", "55", `button[onclick="sendQuickMail(12,0,'ovCat','天赋特效药')"]`, "ovCat"],
      ["#ovTicket", "25", `button[onclick="sendQuickMail(8,1000,'ovTicket','抽卡券')"]`, "ovTicket"],
    ]) {
      await setInput(inp, val);
      await clickEl(btnSel, lbl);
      await assertToastOk(lbl);
      recordControl("overview", `input-${inp}`);
      recordControl("overview", `btn-${lbl}`);
    }

    // Overview gacha quick toggles & select & chips & dynamic row actions
    await setChecked("#ovGachaEn", false, 350);
    await setChecked("#ovGachaEn", true, 350);
    recordControl("overview", "#ovGachaEn");

    await setInput("#ovGachaMode", "fixed", 350);
    await setInput("#ovGachaMode", "table", 350);
    recordControl("overview", "#ovGachaMode");

    await setChecked("#ovGachaFree", false, 350);
    await setChecked("#ovGachaFree", true, 350);
    recordControl("overview", "#ovGachaFree");

    for (let i = 1; i <= 3; i++) {
      await clickEl(`#ovGachaCatChips .chip:nth-child(${i})`, `ovGachaChip-${i}`);
      recordControl("overview", `ovGachaCatChip-${i}`);
    }
    await clickEl(`#ovGachaCatChips .chip:nth-child(1)`, "ovGachaChip-1 reset");

    // Dynamic #ovGachaRows toggleBanner & extendBanner
    const ovGid = await cdp.eval(`((OPS_CFG.gacha||{}).schedules||[]).find(b=>b.IsActive)?.GroupId || 0`);
    if (!ovGid) throw new Error("No active banner in ovGachaRows");
    await clickEl(`#ovGachaRows button[onclick="toggleBanner(${ovGid},false)"]`, "ov toggleBanner off");
    await assertToastOk("ov toggleBanner off");
    await clickEl(`#ovGachaRows button[onclick="toggleBanner(${ovGid},true)"]`, "ov toggleBanner on");
    await assertToastOk("ov toggleBanner on");
    await clickEl(`#ovGachaRows button[onclick="extendBanner(${ovGid},30)"]`, "ov extendBanner");
    await assertToastOk("ov extendBanner");
    recordControl("overview", "ovGachaRows-toggleBanner");
    recordControl("overview", "ovGachaRows-extendBanner");

    // Dynamic #ovEventRows toggleEvent
    const ovEv = await cdp.eval(`((OPS_CFG.events||{}).schedules||[])[0]`);
    if (ovEv) {
      await clickEl(`#ovEventRows button[onclick="toggleEvent(${ovEv.Id},${!ovEv.IsActive})"]`, "ov toggleEvent 1");
      await assertToastOk("ov toggleEvent 1");
      await clickEl(`#ovEventRows button[onclick="toggleEvent(${ovEv.Id},${Boolean(ovEv.IsActive)})"]`, "ov toggleEvent restore");
      await assertToastOk("ov toggleEvent restore");
      recordControl("overview", "ovEventRows-toggleEvent");
    }

    // Overview overrides
    await setInput("#ovUnlockAll", "false", 350);
    await setInput("#ovUnlockAll", "default", 350);
    await setInput("#ovUnlockAll", "true", 350);
    recordControl("overview", "#ovUnlockAll");

    await setChecked("#ovShopFree", false, 350);
    await setChecked("#ovShopFree", true, 350);
    recordControl("overview", "#ovShopFree");

    await shot("admin_01_overview.png");

    // =========================================================================
    // TAB 2: SAVES
    // =========================================================================
    log("=== 3. TAB: saves ===");
    await clickTab("saves");
    await clickEl(`#view-saves button[onclick="loadSlots()"]`, "saves loadSlots");
    recordControl("saves", "btn-loadSlots");

    await clickEl(`#view-saves button[onclick*="postAction('/admin/unlock_all'"]`, "saves unlock_all");
    await assertToastOk("saves unlock_all");
    recordControl("saves", "btn-unlock_all");

    // Test createSlot(true) ("新建并切换") -> resetSave -> switch back -> delete
    await setInput("#newSlotName", "e2e-create-switch-temp");
    recordControl("saves", "#newSlotName");
    await clickEl(`#view-saves button[onclick="createSlot(true)"]`, "createSlot(true)");
    await assertToastOk("createSlot(true)");
    recordControl("saves", "btn-createSlot(true)");
    const csId = await cdp.eval(`(SLOTS.find(s=>s.slot_name==='e2e-create-switch-temp')||{}).id`);
    if (!csId) throw new Error("createSlot(true) slot missing");

    // Test resetSave on e2e-create-switch-temp
    pushDialogResponse(true);
    await clickEl("#reset-save", "resetSave");
    await waitUntil(`(document.getElementById('reset-result')?.textContent||'').includes('新档已重置')`, "resetSave status");
    recordControl("saves", "#reset-save");

    // Switch back to original active test slot
    await clickEl(`#slotsBody button[onclick="switchSlot(${activeSlotId})"]`, "switchSlot back");
    await assertToastOk("switchSlot back");
    recordControl("saves", "row-switchSlot");

    // Delete e2e-create-switch-temp
    pushDialogResponse(true);
    await clickEl(`#slotsBody button[onclick^="deleteSlot(${csId},"]`, "delete csId");
    await assertToastOk("delete csId");

    // Test createSlot(false) -> rename -> protect (verify delete disabled) -> unlock -> clone -> delete both
    await setInput("#newSlotName", "e2e-browser-temp");
    await clickEl(`#view-saves button[onclick="createSlot(false)"]`, "createSlot(false)");
    await assertToastOk("createSlot(false)");
    recordControl("saves", "btn-createSlot(false)");
    const tmpId = await cdp.eval(`(SLOTS.find(s=>s.slot_name==='e2e-browser-temp')||{}).id`);

    pushDialogResponse(true, "e2e-browser-renamed");
    await clickEl(`#slotsBody button[onclick^="renameSlot(${tmpId},"]`, "renameSlot");
    await assertToastOk("renameSlot");
    recordControl("saves", "row-renameSlot");

    await clickEl(`#slotsBody button[onclick^="protectSlot(${tmpId},"]`, "protectSlot lock");
    await assertToastOk("protectSlot lock");
    const lockedDisabled = await cdp.eval(`document.querySelector('#slotsBody button[onclick^="deleteSlot(${tmpId},"]')?.disabled`);
    if (!lockedDisabled) throw new Error("Protected slot delete button not disabled");
    await clickEl(`#slotsBody button[onclick^="protectSlot(${tmpId},"]`, "protectSlot unlock");
    await assertToastOk("protectSlot unlock");
    recordControl("saves", "row-protectSlot");

    pushDialogResponse(true, "e2e-browser-clone");
    await clickEl(`#slotsBody button[onclick^="cloneSlot(${tmpId},"]`, "cloneSlot");
    await assertToastOk("cloneSlot");
    recordControl("saves", "row-cloneSlot");
    const cloneId = await cdp.eval(`(SLOTS.find(s=>s.slot_name==='e2e-browser-clone')||{}).id`);

    pushDialogResponse(true);
    await clickEl(`#slotsBody button[onclick^="deleteSlot(${cloneId},"]`, "delete cloneId");
    await assertToastOk("delete cloneId");
    pushDialogResponse(true);
    await clickEl(`#slotsBody button[onclick^="deleteSlot(${tmpId},"]`, "delete tmpId");
    await assertToastOk("delete tmpId");
    recordControl("saves", "row-deleteSlot");

    // Create dedicated slot for Phase 2I live Unity switch+reset check
    await setInput("#newSlotName", "e2e-slot-switch-check");
    await clickEl(`#view-saves button[onclick="createSlot(false)"]`, "create e2e-slot-switch-check");
    await assertToastOk("create e2e-slot-switch-check");
    const switchCheckSlotId = await cdp.eval(`(SLOTS.find(s=>s.slot_name==='e2e-slot-switch-check')||{}).id`);
    await shot("admin_02_saves.png");

    // =========================================================================
    // TAB 3: MAIL (all 8 cats, filters, cart edit/remove/clear, maxbreak, presets, custom)
    // =========================================================================
    log("=== 4. TAB: mail ===");
    await clickTab("mail");
    await waitUntil(`MAIL_META.length === 8`, "8 mail categories loaded");

    // All 8 category chips
    for (const catKey of ["costume", "equip", "currency", "material", "food", "box", "cosmetic", "other"]) {
      await clickEl(`#mailCatTabs .chip[onclick*="selectMailCat('${catKey}')"]`, `mail cat ${catKey}`);
      await waitUntil(`ACTIVE_MAIL_CAT === '${catKey}' && Array.isArray(MAIL_CAT_CACHE['${catKey}'])`, `mail cache ${catKey}`);
      recordControl("mail", `cat-chip-${catKey}`);
    }

    await clickEl(`#view-mail button[onclick="reloadMailCategory()"]`, "reloadMailCategory");
    await waitIdle(400);
    recordControl("mail", "btn-reloadMailCategory");

    // Switch to costume category & test subFilter, gradeFilter, onlyUnowned, search #mailQ
    await clickEl(`#mailCatTabs .chip[onclick*="selectMailCat('costume')"]`, "mail cat costume");
    const firstSubOpt = await cdp.eval(`Array.from(document.getElementById('mailSubFilter').options).find(o=>o.value!=='all')?.value || 'all'`);
    await setInput("#mailSubFilter", firstSubOpt);
    await setInput("#mailSubFilter", "all");
    recordControl("mail", "#mailSubFilter");

    for (const g of ["5", "4", "3", "2", "1", "0"]) {
      await setInput("#mailGradeFilter", g, 60);
    }
    recordControl("mail", "#mailGradeFilter");

    await setChecked("#mailOnlyUnowned", true, 120);
    await setChecked("#mailOnlyUnowned", false, 120);
    recordControl("mail", "#mailOnlyUnowned");

    await setInput("#mailQ", "1", 120);
    await setInput("#mailQ", "", 120);
    recordControl("mail", "#mailQ");

    // Filter unowned 5* costume -> record ID/Name -> test 满破(maxNeed)
    await setChecked("#mailOnlyUnowned", true, 120);
    await setInput("#mailGradeFilter", "5", 120);
    const maxBreakCostume = await cdp.eval(`(() => {
      const btn = document.querySelector('#mailCatalogBody tr:first-child button[onclick^="sendItemMail("]');
      if (!btn) return null;
      const m = btn.getAttribute('onclick').match(/^sendItemMail\\((\\d+),(\\d+),(\\d+),/);
      const name = document.querySelector('#mailCatalogBody tr:first-child b')?.textContent || '';
      return m ? { type: Number(m[1]), id: Number(m[2]), maxNeed: Number(m[3]), name } : null;
    })()`);
    if (!maxBreakCostume) throw new Error("No unowned 5* costume found for max-break test");
    await clickEl(`#mailCatalogBody tr:first-child button[onclick^="sendItemMail("]`, "costume max-break");
    await assertToastOk("costume max-break");
    recordControl("mail", "row-btn-maxBreak", JSON.stringify(maxBreakCostume));

    // Edit row qty input & click 直发 on equip, then reset filters
    await setChecked("#mailOnlyUnowned", false, 80);
    await setInput("#mailGradeFilter", "0", 80);
    await clickEl(`#mailCatTabs .chip[onclick*="selectMailCat('equip')"]`, "mail cat equip");
    await waitUntil(`document.querySelectorAll('#mailCatalogBody tr input[type="number"]').length >= 1`, "equip row qty");
    const firstEquipInfo = await cdp.eval(`(() => {
      const inp = document.querySelector('#mailCatalogBody tr:first-child input[type="number"]');
      const name = document.querySelector('#mailCatalogBody tr:first-child b')?.textContent || '';
      return inp ? { qid: inp.id, name } : null;
    })()`);
    await setInput(`#${firstEquipInfo.qid}`, "2", 80);
    recordControl("mail", "row-qty-input");
    await clickEl(`#mailCatalogBody tr:first-child button[onclick^="sendItemDirect("]`, "row sendItemDirect");
    await assertToastOk("row sendItemDirect");
    recordControl("mail", "row-btn-sendItemDirect");

    // Cart flow: add item -> clearMailCart -> add 2 items -> edit cart qty -> remove 1 -> add back -> sendCartMail
    await clickEl(`#mailCatalogBody tr:first-child button[onclick^="addToCart("]`, "addToCart 1");
    await clickEl(`#view-mail button[onclick="clearMailCart()"]`, "clearMailCart");
    recordControl("mail", "btn-clearMailCart");

    await clickEl(`#mailCatalogBody tr:first-child button[onclick^="addToCart("]`, "addToCart equip");
    await clickEl(`#mailCatalogBody tr:nth-child(2) button[onclick^="addToCart("]`, "addToCart equip2");
    await waitUntil(`document.querySelectorAll('#mailCartBody tr').length === 2`, "2 cart items");
    // Edit cart qty input
    await cdp.eval(`(() => {
      const inp = document.querySelector('#mailCartBody tr:first-child input[type="number"]');
      inp.value = '3';
      inp.dispatchEvent(new Event('change', { bubbles: true }));
    })()`);
    recordControl("mail", "cart-qty-input");
    // Remove row 2 via × button
    await clickEl(`#mailCartBody tr:nth-child(2) button[onclick^="removeCartItem("]`, "removeCartItem");
    recordControl("mail", "cart-btn-remove");
    // Add a costume to cart as well so cart mail carries equip + costume
    await clickEl(`#mailCatTabs .chip[onclick*="selectMailCat('costume')"]`, "mail cat costume for cart");
    await clickEl(`#mailCatalogBody tr:first-child button[onclick^="addToCart("]`, "addToCart costume");
    recordControl("mail", "row-btn-addToCart");

    await setInput("#cartTitle", "ADMIN-E2E-CART-MAIL");
    await setInput("#cartMsg", "Admin cart delivery verify");
    recordControl("mail", "#cartTitle");
    recordControl("mail", "#cartMsg");
    const cartSnapshot = await cdp.eval(`MAIL_CART.map(x => ({Type: x.Type, Id: x.Id, Count: x.Count, Name: x.Name}))`);
    await clickEl("#btnSendCart", "sendCartMail");
    await assertToastOk("sendCartMail");
    recordControl("mail", "#btnSendCart", JSON.stringify(cartSnapshot));

    // All 6 preset mail buttons
    for (const [snippet, lbl] of [
      ["免费钻石 x3000", "preset-dia"],
      ["金币 x50000", "preset-gold"],
      ["天赋神药 x500", "preset-cat"],
      ["抽抽乐券 x50", "preset-ticket"],
      ["希望粉末 x200", "preset-powder"],
      ["米饭 x100", "preset-rice"],
    ]) {
      await clickEl(`#view-mail button[onclick*="${snippet}"]`, lbl);
      await assertToastOk(lbl);
      recordControl("mail", `btn-${lbl}`);
    }

    // Custom mail form
    await cdp.eval(`document.querySelector('#view-mail details.fold').open = true`);
    await setInput("#mTitle", "ADMIN-E2E-CUSTOM-MAIL");
    await setInput("#mType", "3");
    await setInput("#mId", "0");
    await setInput("#mCount", "7777");
    recordControl("mail", "#mTitle");
    recordControl("mail", "#mType");
    recordControl("mail", "#mId");
    recordControl("mail", "#mCount");
    await clickEl(`#view-mail button[onclick="sendCustomMail()"]`, "sendCustomMail");
    await assertToastOk("sendCustomMail");
    recordControl("mail", "btn-sendCustomMail");
    await shot("admin_03_mail.png");

    // =========================================================================
    // TAB 4: GACHA
    // =========================================================================
    log("=== 5. TAB: gacha ===");
    await clickTab("gacha");

    await setChecked("#opGachaEn", false, 80);
    await setChecked("#opGachaEn", true, 80);
    recordControl("gacha", "#opGachaEn");

    await setInput("#opGachaMode", "fixed", 80);
    await setInput("#opGachaMode", "table", 80);
    recordControl("gacha", "#opGachaMode");

    await setChecked("#opGachaFree", false, 80);
    await setChecked("#opGachaFree", true, 80);
    recordControl("gacha", "#opGachaFree");

    await setInput("#opGachaMult", "2.0", 80);
    recordControl("gacha", "#opGachaMult");

    await setInput("#opGachaFixedCid", "6090", 80);
    recordControl("gacha", "#opGachaFixedCid");

    await clickEl(`#view-gacha button[onclick="saveGachaConfig()"]`, "saveGachaConfig");
    await assertToastOk("saveGachaConfig");
    recordControl("gacha", "btn-saveGachaConfig");

    // Active banner filters (#gbCatChips, #gbFilter, #gbQ)
    for (let i = 1; i <= 3; i++) {
      await clickEl(`#gbCatChips .chip:nth-child(${i})`, `gbChip-${i}`);
      recordControl("gacha", `gbCatChip-${i}`);
    }
    await clickEl(`#gbCatChips .chip:nth-child(1)`, "gbChip-1");
    for (const f of ["active", "off", "all"]) {
      await setInput("#gbFilter", f, 80);
    }
    recordControl("gacha", "#gbFilter");
    await setInput("#gbQ", "9", 80);
    await setInput("#gbQ", "", 80);
    recordControl("gacha", "#gbQ");

    // Catalog filters (#gcCatChips, #gDays, #gFreeBonus, #gq) + upsert -> extend -> toggle -> deleteBanner (on newly added banner not originally active, or re-add cleanly)
    for (let i = 1; i <= 3; i++) {
      await clickEl(`#gcCatChips .chip:nth-child(${i})`, `gcChip-${i}`);
      recordControl("gacha", `gcCatChip-${i}`);
    }
    await clickEl(`#gcCatChips .chip:nth-child(1)`, "gcChip-1");

    const testNewGid = await cdp.eval(`(() => {
      const cur = new Set(((OPS_CFG.gacha||{}).schedules||[]).map(x=>Number(x.GroupId)));
      const item = (GACHA_CAT||[]).find(c => !cur.has(Number(c.GroupId)));
      return item ? Number(item.GroupId) : 0;
    })()`);
    if (!testNewGid) throw new Error("No unused GroupId in GACHA_CAT to test upsert+deleteBanner");

    await setInput("#gDays", "90", 80);
    recordControl("gacha", "#gDays");
    await setChecked("#gFreeBonus", true, 80);
    await setChecked("#gFreeBonus", false, 80);
    recordControl("gacha", "#gFreeBonus");

    await setInput("#gq", String(testNewGid), 100);
    recordControl("gacha", "#gq");
    await clickEl(`#gachaCatalogBody button[onclick="upsertBanner(${testNewGid})"]`, `upsertBanner(${testNewGid})`);
    await assertToastOk("upsertBanner");
    recordControl("gacha", "row-upsertBanner");
    await setInput("#gq", "", 80);

    await clickEl(`#gachaBannersBody button[onclick="toggleBanner(${testNewGid},false)"]`, "gb toggleBanner off");
    await assertToastOk("gb toggleBanner off");
    await clickEl(`#gachaBannersBody button[onclick="toggleBanner(${testNewGid},true)"]`, "gb toggleBanner on");
    await assertToastOk("gb toggleBanner on");
    recordControl("gacha", "row-toggleBanner");

    await clickEl(`#gachaBannersBody button[onclick="extendBanner(${testNewGid},30)"]`, "gb extendBanner");
    await assertToastOk("gb extendBanner");
    recordControl("gacha", "row-extendBanner");

    await clickEl(`#gachaBannersBody button[onclick="deleteBanner(${testNewGid})"]`, "gb deleteBanner");
    await assertToastOk("gb deleteBanner");
    recordControl("gacha", "row-deleteBanner");

    // Gacha state fold: reset_pity, clear_all, setGachaPoints -> leave Point=88 on activeBannerGid
    const activeBannerGid = await cdp.eval(`((OPS_CFG.gacha||{}).schedules||[]).find(b=>b.IsActive)?.GroupId || 9`);
    await cdp.eval(`document.querySelector('#view-gacha details.fold').open = true`);
    await setInput("#setPtGid", String(activeBannerGid), 80);
    await setInput("#setPtVal", "88", 80);
    recordControl("gacha", "#setPtGid");
    recordControl("gacha", "#setPtVal");
    await clickEl(`#view-gacha button[onclick="setGachaPoints()"]`, "setGachaPoints");
    await assertToastOk("setGachaPoints");
    recordControl("gacha", "btn-setGachaPoints");

    await clickEl(`#view-gacha button[onclick="resetGachaState('reset_pity')"]`, "reset_pity");
    await assertToastOk("reset_pity");
    recordControl("gacha", "btn-reset_pity");

    await clickEl(`#view-gacha button[onclick="resetGachaState('clear_all')"]`, "clear_all");
    await assertToastOk("clear_all");
    recordControl("gacha", "btn-clear_all");

    // Restore Point=88 for live Unity verification
    await setInput("#setPtGid", String(activeBannerGid), 80);
    await setInput("#setPtVal", "88", 80);
    await clickEl(`#view-gacha button[onclick="setGachaPoints()"]`, "restore Point=88");
    await assertToastOk("restore Point=88");
    await shot("admin_04_gacha.png");

    // =========================================================================
    // TAB 5: EVENTS (schedule + hub)
    // =========================================================================
    log("=== 6. TAB: events ===");
    await clickTab("events");

    // Subtab switchers
    await clickEl(`#evSubTabs .chip[onclick*="switchEventSub('hub'"]`, "subtab hub");
    await waitUntil(`document.getElementById('evSub-hub')?.classList.contains('active')`, "evSub-hub");
    await clickEl(`#evSubTabs .chip[onclick*="switchEventSub('schedule'"]`, "subtab schedule");
    await waitUntil(`document.getElementById('evSub-schedule')?.classList.contains('active')`, "evSub-schedule");
    recordControl("events", "subtab-schedule");
    recordControl("events", "subtab-hub");

    // Schedule filters
    const firstEvTypeOpt = await cdp.eval(`Array.from(document.getElementById('evTypeFilter').options).find(o=>o.value!=='all')?.value || 'all'`);
    await setInput("#evTypeFilter", firstEvTypeOpt, 80);
    await setInput("#evTypeFilter", "all", 80);
    recordControl("events", "#evTypeFilter");

    for (const f of ["active", "off", "all"]) {
      await setInput("#evFilter", f, 80);
    }
    recordControl("events", "#evFilter");
    await setInput("#evListQ", "1", 80);
    await setInput("#evListQ", "", 80);
    recordControl("events", "#evListQ");

    await setInput("#evDefTypeFilter", firstEvTypeOpt, 80);
    await setInput("#evDefTypeFilter", "all", 80);
    recordControl("events", "#evDefTypeFilter");
    await setInput("#eq", "1", 80);
    await setInput("#eq", "", 80);
    recordControl("events", "#eq");

    // Test fillEventFromDef + reset form + presetEvRange (7, 30, 3650) + quickAddDefEvent
    const firstDef = await cdp.eval(`EVENT_DEFS[0] ? {et: Number(EVENT_DEFS[0].EventType), eid: Number(EVENT_DEFS[0].EventId)} : null`);
    if (firstDef) {
      await clickEl(`#eventDefsBody button[onclick="fillEventFromDef(${firstDef.et},${firstDef.eid})"]`, "fillEventFromDef");
      recordControl("events", "row-fillEventFromDef");
    }
    await clickEl(`#evSub-schedule button[onclick="openNewEventForm()"]`, "openNewEventForm");
    recordControl("events", "btn-openNewEventForm");

    for (const d of [7, 30, 3650]) {
      await clickEl(`#foldEvForm button[onclick="presetEvRange(${d})"]`, `presetEvRange(${d})`);
      recordControl("events", `btn-presetEvRange-${d}`);
    }
    await clickEl(`#foldEvForm button[onclick="openNewEventForm()"]`, "reset ev form");
    recordControl("events", "btn-resetEvForm");

    await setInput("#evId", "99001", 60);
    await setInput("#evType", "4", 60);
    await setInput("#evEventId", "99001", 60);
    await setInput("#evSubId", "0", 60);
    await setChecked("#evActive", true, 60);
    await clickEl(`#foldEvForm button[onclick="saveEventForm()"]`, "saveEventForm");
    await assertToastOk("saveEventForm");
    recordControl("events", "evForm-inputs+saveEventForm");

    await clickEl(`#eventListBody button[onclick="editEvent(99001)"]`, "editEvent");
    recordControl("events", "row-editEvent");
    await setInput("#evSubId", "2", 60);
    await clickEl(`#foldEvForm button[onclick="saveEventForm()"]`, "saveEventForm edit");
    await assertToastOk("saveEventForm edit");

    await clickEl(`#eventListBody button[onclick="toggleEvent(99001,false)"]`, "toggleEvent off");
    await assertToastOk("toggleEvent off");
    recordControl("events", "row-toggleEvent");
    await clickEl(`#eventListBody button[onclick="extendEvent(99001,30)"]`, "extendEvent");
    await assertToastOk("extendEvent");
    recordControl("events", "row-extendEvent");
    await clickEl(`#eventListBody button[onclick="deleteEvent(99001)"]`, "deleteEvent");
    await assertToastOk("deleteEvent");
    recordControl("events", "row-deleteEvent");

    // Also test quickAddDefEvent and delete the created schedule immediately
    if (firstDef) {
      await clickEl(`#eventDefsBody button[onclick="quickAddDefEvent(${firstDef.et},${firstDef.eid})"]`, "quickAddDefEvent");
      await assertToastOk("quickAddDefEvent");
      recordControl("events", "row-quickAddDefEvent");
      const lastAddedId = await cdp.eval(`((OPS_CFG.events||{}).schedules||[]).slice(-1)[0]?.Id || 0`);
      if (lastAddedId && lastAddedId > 50) {
        await clickEl(`#eventListBody button[onclick="deleteEvent(${lastAddedId})"]`, "cleanup quickAddDefEvent");
        await assertToastOk("cleanup quickAddDefEvent");
      }
    }
    await shot("admin_05_events_schedule.png");

    // Hub sub-tab
    await clickEl(`#evSubTabs .chip[onclick*="switchEventSub('hub'"]`, "switchEventSub hub");
    await waitUntil(`document.getElementById('evSub-hub')?.classList.contains('active')`, "evSub-hub");

    await setInput("#hubListQ", "1", 80);
    await setInput("#hubListQ", "", 80);
    recordControl("events", "#hubListQ");
    await setInput("#hq", "1", 80);
    await setInput("#hq", "", 80);
    recordControl("events", "#hq");

    const sampleHubId = await cdp.eval(`(HUB_CAT||[])[0]?.HubId || 1`);
    await clickEl(`#hubCatalogBody button[onclick="fillHubFromCat(${sampleHubId})"]`, "fillHubFromCat");
    recordControl("events", "row-fillHubFromCat");

    await clickEl(`#evSub-hub button[onclick="openNewHubForm()"]`, "openNewHubForm");
    recordControl("events", "btn-openNewHubForm");
    await clickEl(`#foldHubForm button[onclick="presetHubRange(30)"]`, "presetHubRange(30)");
    recordControl("events", "btn-presetHubRange-30");
    await clickEl(`#foldHubForm button[onclick="openNewHubForm()"]`, "reset hub form");
    recordControl("events", "btn-resetHubForm");

    await setInput("#hubUid", "99002", 60);
    await setInput("#hubId", String(sampleHubId), 60);
    await setChecked("#hubActive", true, 60);
    await setInput("#hubSettings", "[]", 60);
    await clickEl(`#foldHubForm button[onclick="saveHubForm()"]`, "saveHubForm");
    await assertToastOk("saveHubForm");
    recordControl("events", "hubForm-inputs+saveHubForm");

    await clickEl(`#hubListBody button[onclick="editHub(99002)"]`, "editHub");
    recordControl("events", "row-editHub");
    await clickEl(`#foldHubForm button[onclick="saveHubForm()"]`, "saveHubForm edit");
    await assertToastOk("saveHubForm edit");

    await clickEl(`#hubListBody button[onclick="toggleHub(99002,false)"]`, "toggleHub off");
    await assertToastOk("toggleHub off");
    recordControl("events", "row-toggleHub");
    await clickEl(`#hubListBody button[onclick="extendHub(99002,30)"]`, "extendHub");
    await assertToastOk("extendHub");
    recordControl("events", "row-extendHub");
    await clickEl(`#hubListBody button[onclick="deleteHub(99002)"]`, "deleteHub");
    await assertToastOk("deleteHub");
    recordControl("events", "row-deleteHub");

    // quickAddHub + cleanup
    await clickEl(`#hubCatalogBody button[onclick="quickAddHub(${sampleHubId})"]`, "quickAddHub");
    await assertToastOk("quickAddHub");
    recordControl("events", "row-quickAddHub");
    const lastHubUid = await cdp.eval(`((OPS_CFG.events||{}).hubs||[]).slice(-1)[0]?.Uid || 0`);
    if (lastHubUid) {
      await clickEl(`#hubListBody button[onclick="deleteHub(${lastHubUid})"]`, "cleanup quickAddHub");
      await assertToastOk("cleanup quickAddHub");
    }
    await shot("admin_05_events_hub.png");

    // =========================================================================
    // TAB 6: OPS_MISC
    // =========================================================================
    log("=== 7. TAB: ops_misc ===");
    await clickTab("ops_misc");

    await setInput("#opUnlockAll", "false", 60);
    await setInput("#opUnlockAll", "true", 60);
    recordControl("ops_misc", "#opUnlockAll");
    await setChecked("#opShopFree", false, 60);
    await setChecked("#opShopFree", true, 60);
    recordControl("ops_misc", "#opShopFree");
    await clickEl(`#view-ops_misc button[onclick="saveOverrides()"]`, "saveOverrides");
    await assertToastOk("saveOverrides");
    recordControl("ops_misc", "btn-saveOverrides");

    // Passes: toggle checkbox, passOnlyActive, pq, free_premium, savePassConfig
    await setChecked("#passOnlyActive", true, 80);
    await setChecked("#passOnlyActive", false, 80);
    recordControl("ops_misc", "#passOnlyActive");
    await setInput("#pq", "48", 80);
    await setInput("#pq", "", 80);
    recordControl("ops_misc", "#pq");
    await setChecked("#opPassFree", false, 60);
    await setChecked("#opPassFree", true, 60);
    recordControl("ops_misc", "#opPassFree");
    await cdp.eval(`(() => {
      const cbs = document.querySelectorAll('#passCatalogBody input.pass-chk');
      for (let i = 0; i < Math.min(2, cbs.length); i++) cbs[i].checked = true;
    })()`);
    recordControl("ops_misc", "pass-chk-checkboxes");
    await clickEl(`#view-ops_misc button[onclick="savePassConfig()"]`, "savePassConfig");
    await assertToastOk("savePassConfig");
    recordControl("ops_misc", "btn-savePassConfig");

    // Notices: add temp & delete it, add pinned real test notice, test all 3 modes (empty, template, custom)
    await setInput("#nTitle", "ADMIN-TEMP-NOTICE-DELETE");
    await setInput("#nBody", "Temporary notice to test delete button");
    await setChecked("#nPin", false);
    await clickEl(`#view-ops_misc button[onclick="addNotice()"]`, "add temp notice");
    await assertToastOk("add temp notice");

    const delNoticeId = await cdp.eval(`((OPS_CFG.notices||{}).items||[]).find(n=>n.Title==='ADMIN-TEMP-NOTICE-DELETE')?.Id || 0`);
    if (!delNoticeId) throw new Error("Temp notice missing");
    await clickEl(`#noticeListBody button[onclick="deleteNotice(${delNoticeId})"]`, "deleteNotice");
    await assertToastOk("deleteNotice");
    recordControl("ops_misc", "row-deleteNotice");

    await setInput("#nTitle", "ADMIN-LIVE-NOTICE-E2E");
    await setInput("#nBody", "Verified via BD2 Admin Console and Unity Client");
    await setChecked("#nPin", true);
    recordControl("ops_misc", "#nTitle");
    recordControl("ops_misc", "#nBody");
    recordControl("ops_misc", "#nPin");
    await clickEl(`#view-ops_misc button[onclick="addNotice()"]`, "add real notice");
    await assertToastOk("add real notice");
    recordControl("ops_misc", "btn-addNotice");

    for (const nm of ["empty", "template", "custom"]) {
      await setInput("#opNoticeMode", nm, 60);
      await clickEl(`#view-ops_misc button[onclick="saveNoticeMode()"]`, `saveNoticeMode ${nm}`);
      await assertToastOk(`saveNoticeMode ${nm}`);
    }
    recordControl("ops_misc", "#opNoticeMode+btn-saveNoticeMode");
    await shot("admin_06_ops_misc.png");

    // =========================================================================
    // TAB 7: UNLOCKS
    // =========================================================================
    log("=== 8. TAB: unlocks ===");
    await clickTab("unlocks");
    await clickEl(`#view-unlocks button[onclick="loadUnlocks()"]`, "loadUnlocks");
    await waitUntil(`document.querySelectorAll('#unlocksBody tr').length >= 10`, "unlocks loaded");
    recordControl("unlocks", "btn-loadUnlocks");

    await setInput("#unlockDays", "365", 60);
    recordControl("unlocks", "#unlockDays");

    // Test unlockStateFilter + uq + all 5 chips
    for (const sf of ["open", "locked", "override", "all"]) {
      await setInput("#unlockStateFilter", sf, 60);
    }
    recordControl("unlocks", "#unlockStateFilter");
    await setInput("#uq", "抽卡", 80);
    await setInput("#uq", "", 80);
    recordControl("unlocks", "#uq");
    for (let i = 1; i <= 5; i++) {
      await clickEl(`#unlockCatChips .chip:nth-child(${i})`, `unlockChip-${i}`);
      recordControl("unlocks", `unlockChip-${i}`);
    }
    await clickEl(`#unlockCatChips .chip:nth-child(1)`, "unlockChip-1");

    // Test all 3 unlockPresetMode + 4 preset buttons (finish with account core_ui + all_packs + all_monthly)
    await setInput("#unlockPresetMode", "mail", 60);
    await clickEl(`#view-unlocks button[onclick="applyUnlockPreset('core_ui')"]`, "preset mail core_ui");
    await assertToastOk("preset mail core_ui");

    await setInput("#unlockPresetMode", "global", 60);
    await clickEl(`#view-unlocks button[onclick="applyUnlockPreset('core_ui')"]`, "preset global core_ui");
    await assertToastOk("preset global core_ui");
    pushDialogResponse(true);
    await clickEl(`#view-unlocks button[onclick="applyUnlockPreset('reset_story')"]`, "preset global reset_story");
    await assertToastOk("preset global reset_story");

    await setInput("#unlockPresetMode", "account", 60);
    pushDialogResponse(true);
    await clickEl(`#view-unlocks button[onclick="applyUnlockPreset('reset_story')"]`, "preset account reset_story");
    await assertToastOk("preset account reset_story");
    recordControl("unlocks", "#unlockPresetMode-all-3");
    recordControl("unlocks", "btn-preset-reset_story");

    for (const p of ["core_ui", "all_packs", "all_monthly"]) {
      await clickEl(`#view-unlocks button[onclick="applyUnlockPreset('${p}')"]`, `preset account ${p}`);
      await assertToastOk(`preset account ${p}`);
      recordControl("unlocks", `btn-preset-${p}`);
    }

    // Dynamic row actions on first row ticket
    const firstTid = await cdp.eval(`(UNLOCKS_DATA.catalog||[])[0]?.TicketId || 0`);
    if (!firstTid) throw new Error("No TicketId in UNLOCKS_DATA");

    // 1) 直写 (if owned, remove first then直写)
    const rowBtns = await cdp.eval(`(() => Array.from(document.querySelectorAll('#unlocksBody tr:first-child button')).map(b=>b.getAttribute('onclick')))()`);
    if (rowBtns.some((s) => s.includes(`unlockAccount(${firstTid},false,false`))) {
      await clickEl(`#unlocksBody tr:first-child button[onclick^="unlockAccount(${firstTid},false,false"]`, "row remove ticket");
      await assertToastOk("row remove ticket");
      recordControl("unlocks", "row-btn-removeTicket");
      await clickEl(`#unlocksBody tr:first-child button[onclick^="unlockAccount(${firstTid},true,false"]`, "row direct write");
      await assertToastOk("row direct write");
      recordControl("unlocks", "row-btn-directWrite");
    } else {
      await clickEl(`#unlocksBody tr:first-child button[onclick^="unlockAccount(${firstTid},true,false"]`, "row direct write");
      await assertToastOk("row direct write");
      recordControl("unlocks", "row-btn-directWrite");
      await clickEl(`#unlocksBody tr:first-child button[onclick^="unlockAccount(${firstTid},false,false"]`, "row remove ticket");
      await assertToastOk("row remove ticket");
      recordControl("unlocks", "row-btn-removeTicket");
      await clickEl(`#unlocksBody tr:first-child button[onclick^="unlockAccount(${firstTid},true,false"]`, "row restore direct");
      await assertToastOk("row restore direct");
    }

    // 2) 发邮解锁
    await clickEl(`#unlocksBody tr:first-child button[onclick^="unlockAccount(${firstTid},true,true"]`, "row unlock via mail");
    await assertToastOk("row unlock via mail");
    recordControl("unlocks", "row-btn-unlockViaMail");

    // 3) 强开 / 撤强开 & 强锁 / 撤强锁
    await clickEl(`#unlocksBody tr:first-child button[onclick="toggleGlobalUnlock('open',${firstTid})"]`, "row toggle open on");
    await assertToastOk("row toggle open on");
    await clickEl(`#unlocksBody tr:first-child button[onclick="toggleGlobalUnlock('open',${firstTid})"]`, "row toggle open off");
    await assertToastOk("row toggle open off");
    recordControl("unlocks", "row-btn-toggleOpen");

    await clickEl(`#unlocksBody tr:first-child button[onclick="toggleGlobalUnlock('lock',${firstTid})"]`, "row toggle lock on");
    await assertToastOk("row toggle lock on");
    await clickEl(`#unlocksBody tr:first-child button[onclick="toggleGlobalUnlock('lock',${firstTid})"]`, "row toggle lock off");
    await assertToastOk("row toggle lock off");
    recordControl("unlocks", "row-btn-toggleLock");

    // Global unlock_all_features checkbox on -> leave true
    await setChecked("#opUnlockAllFeatures", false, 300);
    await setChecked("#opUnlockAllFeatures", true, 300);
    recordControl("unlocks", "#opUnlockAllFeatures");
    await shot("admin_07_unlocks.png");

    // =========================================================================
    // TAB 8: EXPORT
    // =========================================================================
    log("=== 9. TAB: export ===");
    await clickTab("export");
    await clickEl(`#view-export button[onclick="loadState()"]`, "loadState");
    await waitUntil(`Boolean(STATE_SNAPSHOT) && (document.getElementById('raw')?.textContent||'').length > 100`, "state loaded");
    recordControl("export", "btn-loadState");

    for (const key of ["slot", "profile", "characters", "costumes", "items", "equips", "packs", "gacha", "all"]) {
      await clickEl(`#exportChips .chip[onclick*="setExportKey('${key}'"]`, `exportChip ${key}`);
      const len = await cdp.eval(`(document.getElementById('raw')?.textContent||'').length`);
      if (len < 2) throw new Error(`Export empty for ${key}`);
      recordControl("export", `chip-${key}`);
    }
    await clickEl(`#view-export button[onclick="copyStateJson()"]`, "copyStateJson");
    await assertToastOk("copyStateJson");
    recordControl("export", "btn-copyStateJson");
    await shot("admin_08_export.png");

    const unreadMails = await cdp.eval(`(SUMMARY.counts||{}).mails || 0`);
    const summary = {
      ok: jsErrors.length === 0 && consoleErrors.length === 0 && httpFailures.length === 0,
      controlsCount: controlsTested.length,
      httpRequestsCount: httpRequests.length,
      httpFailures,
      jsErrors,
      consoleErrors,
      dialogsHandled: dialogsSeen.length,
      activeSlotId: await cdp.eval(`(SLOTS.find(s => s.is_active) || {}).id`),
      switchCheckSlotId,
      activeBannerGid,
      maxBreakCostume,
      cartSnapshot,
      firstEquipInfo,
      unreadMails,
      screenshots: fs.readdirSync(SHOT_DIR).filter((f) => f.startsWith("admin_")).sort(),
      controlsTested,
    };

    fs.writeFileSync(MATRIX_OUT, JSON.stringify(summary, null, 2), "utf-8");
    fs.writeFileSync(AUDIT_OUT, logs.join("\n") + "\n\nSUMMARY:\n" + JSON.stringify(summary, null, 2), "utf-8");
    log(`ALL CONTROLS AUDIT DONE: controls=${summary.controlsCount}, http=${summary.httpRequestsCount}, failures=${httpFailures.length}, jsErr=${jsErrors.length}`);
    if (!summary.ok) process.exitCode = 1;
  } finally {
    if (cdp) await cdp.close();
    edge.kill("SIGKILL");
    try {
      fs.rmSync(userDataDir, { recursive: true, force: true });
    } catch {}
  }
}

run().catch((err) => {
  console.error("FATAL:", err);
  try {
    fs.mkdirSync(path.dirname(AUDIT_OUT), { recursive: true });
    fs.appendFileSync(AUDIT_OUT, `\nFATAL: ${err.stack || err}\n`, "utf-8");
  } catch {}
  process.exit(1);
});
