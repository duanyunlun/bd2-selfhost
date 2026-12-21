let MAIL_META=[], MAIL_CAT_CACHE={}, ACTIVE_MAIL_CAT='costume', MAIL_CART=[];
let UNLOCKS_DATA=null, UNLOCK_CAT_FILTER='all';
let PROG_STATUS=null;
let progEpoch=0, progRequest=0, progSaving=false, progLoading=false, progTarget='', progLastAccount=0;
let OPS_CFG={}, GACHA_CAT=[], EVENT_CAT=[], PASS_CAT=[], GACHA_STATE={}, SLOTS=[], SUMMARY={};
let EVENT_TYPES=[], EVENT_DEFS=[], HUB_CAT=[];
let EVENT_DEF_MAP=new Map(), EVENT_TYPE_MAP=new Map(), HUB_CAT_MAP=new Map(), GACHA_CAT_MAP=new Map();
let STATE_SNAPSHOT=null, EXPORT_KEY='all', CHEATS_STATE=null, CURRENT_USER=null, USERS_LIST=[], BASELINES=[];
let TARGET_USER_ID = sessionStorage.getItem('bd2_admin_target_uid') || '';
let GACHA_CAT_FILTER={ov:'all', gb:'all', gc:'all'};
let ACTIVE_TAB = localStorage.getItem('bd2_admin_tab') || 'overview';
let ACTIVE_EV_SUB = localStorage.getItem('bd2_admin_ev_sub') || 'schedule';

let BASELINE_DIR = '';
let LAST_UPDATE_INFO = null;
let EV_FORM_STATE = { kind: 'new', id: 0, text: '' };
let HUB_FORM_STATE = { kind: 'new', id: 0, text: '' };
let PROG_LAST_REPORT = null;
let PROG_LAST_RUN_LABELS = null;
let PROG_LAST_ERR = '';

function getCollator(){
  return new Intl.Collator(BD2_I18N.uiLocale(), { numeric: true, sensitivity: 'base' });
}
function trMailCat(label){ return BD2_I18N.trMailCatLabel(label); }
function trQual(label){ return BD2_I18N.trQualityLabel(label); }
function trEvType(label){ return BD2_I18N.trEventTypeLabel(label); }
function trUnlockGrp(label){ return BD2_I18N.trUnlockGroupLabel(label); }
function trInline(msg){ return BD2_I18N.trMsg(msg); }

function renderAuthChrome(){
  const isAdmin = !!(CURRENT_USER && CURRENT_USER.role === 'admin');
  const pill = document.getElementById('authUserPill');
  if(pill){
    if(CURRENT_USER){
      pill.textContent = `${CURRENT_USER.username} · ${isAdmin ? T('管理员','Admin') : T('普通玩家','Player')}`;
      if(!isAdmin){ pill.style.background='#1c2638'; pill.style.borderColor='#35537c'; pill.style.color='#9fd0ff'; }
    }else{
      pill.textContent = T('未登录','Signed out');
    }
  }
  const titleEl = document.querySelector('.brand h1');
  if(titleEl){
    titleEl.textContent = (CURRENT_USER && !isAdmin)
      ? T('BD2 玩家邮件自助台','BD2 Player Mail Portal')
      : T('BD2 单机运营控制台','BD2 Admin Console');
  }
  renderUpdateBadge();
}

function renderUpdateBadge(){
  const d = LAST_UPDATE_INFO;
  if(!d) return;
  const cur = d.current_version ? ('v' + d.current_version) : '';
  const vh = document.getElementById('sideVerHint');
  if(vh && cur){
    vh.textContent = d.has_update
      ? T(`当前版本：${cur}（最新 v${d.latest_version}）`,`Version: ${cur} (latest v${d.latest_version})`)
      : T(`当前版本：${cur}`,`Version: ${cur}`);
  }
  const badge = document.getElementById('updateBadge');
  if(badge && d.has_update && d.latest_version){
    badge.textContent = T(`发现新版本 v${d.latest_version} ↗`,`Update v${d.latest_version} ↗`);
    badge.href = d.release_url || 'https://github.com/duanyunlun/bd2-selfhost/releases';
    badge.title = (d.release_title ? `${d.release_title}\n` : '') + (d.summary || T('点击前往 GitHub Releases 下载更新','Open GitHub Releases to download'));
    badge.style.display = 'inline-flex';
  }
}

function toggleAdminLang(){
  BD2_I18N.toggleUiLang();
  BD2_I18N.applyAdminStaticI18n();
  renderAuthChrome();
  if(BASELINE_DIR){
    const hint = document.getElementById('baselineDirHint');
    if(hint) hint.textContent = T(`快照目录：${BASELINE_DIR}（还原/重置前自动留存备份）`,`Snapshot dir: ${BASELINE_DIR} (auto-backup before restore/reset)`);
  }
  if(CURRENT_USER && CURRENT_USER.role !== 'admin'){
    renderMailCategoryTabs();
    syncMailFilterOptions();
    renderMailCatalog();
    renderMailCart();
    renderHeaderAndOverview();
    return;
  }
  renderTargetUserSelector();
  populateEventTypeSelects();
  renderEventFormHeader();
  renderHubFormHeader();
  renderMailCategoryTabs();
  syncMailFilterOptions();
  renderMailCatalog();
  renderMailCart();
  updateGachaCatCounts();
  renderGachaBanners();
  renderGachaCatalog();
  renderGachaState();
  renderEvents();
  renderEventDefs();
  renderHubs();
  renderHubCatalog();
  renderPassCatalog();
  renderNotices();
  renderSlots();
  renderUsers();
  if(UNLOCKS_DATA) renderUnlocks();
  renderProgression();
  if(CHEATS_STATE) renderCheats();
  renderBaselines();
  renderHeaderAndOverview();
}

const TABLE_SORT = {
  ov_gacha:      { key: 'category', dir: 'asc' },
  ov_events:     { key: 'category', dir: 'asc' },
  slots:         { key: 'category', dir: 'asc' },
  users:         { key: 'category', dir: 'asc' },
  mail:          { key: 'category', dir: 'asc' },
  gacha_banners: { key: 'category', dir: 'asc' },
  gacha_catalog: { key: 'category', dir: 'asc' },
  events:        { key: 'category', dir: 'asc' },
  event_defs:    { key: 'category', dir: 'asc' },
  hubs:          { key: 'category', dir: 'asc' },
  hub_catalog:   { key: 'category', dir: 'asc' },
  passes:        { key: 'category', dir: 'asc' },
  notices:       { key: 'category', dir: 'asc' },
  unlocks:       { key: 'category', dir: 'asc' },
  cheats_log:    { key: 'category', dir: 'asc' },
  baselines:     { key: 'category', dir: 'asc' },
};
let MAIL_SEARCH_TIMER = null;
function scheduleMailRender(){
  clearTimeout(MAIL_SEARCH_TIMER);
  MAIL_SEARCH_TIMER = setTimeout(renderMailCatalog, 80);
}
function cmpText(a, b){
  return getCollator().compare(String(a ?? ''), String(b ?? ''));
}
function cmpNum(a, b){
  const na = Number(a || 0), nb = Number(b || 0);
  return na < nb ? -1 : (na > nb ? 1 : 0);
}
function cmpId(a, b){
  const sa = String(a ?? '').trim(), sb = String(b ?? '').trim();
  if(/^-?\d+(\.\d+)?$/.test(sa) && /^-?\d+(\.\d+)?$/.test(sb)){
    const na = Number(sa), nb = Number(sb);
    if(Number.isFinite(na) && Number.isFinite(nb)) return na < nb ? -1 : (na > nb ? 1 : 0);
  }
  return cmpText(sa, sb);
}
function sortTableRows(tableKey, list, acc){
  const st = TABLE_SORT[tableKey] || { key: 'category', dir: 'asc' };
  const mul = (st.dir === 'desc') ? -1 : 1;
  const rows = Array.isArray(list) ? list.slice() : [];
  rows.sort((a, b)=>{
    if(st.key === 'category'){
      const p = cmpText(acc.category(a), acc.category(b)) * mul;
      if(p) return p;
      const nm = cmpText(acc.name(a), acc.name(b));
      if(nm) return nm;
    }else if(st.key === 'name'){
      const p = cmpText(acc.name(a), acc.name(b)) * mul;
      if(p) return p;
      const cat = cmpText(acc.category(a), acc.category(b));
      if(cat) return cat;
    }else{
      const p = (acc.idCmp ? acc.idCmp(a, b) : cmpId(acc.id(a), acc.id(b))) * mul;
      if(p) return p;
      const cat = cmpText(acc.category(a), acc.category(b));
      if(cat) return cat;
      const nm = cmpText(acc.name(a), acc.name(b));
      if(nm) return nm;
    }
    if(acc.tie){
      const t = acc.tie(a, b);
      if(t) return t;
    }
    return acc.idCmp ? acc.idCmp(a, b) : cmpId(acc.id(a), acc.id(b));
  });
  return rows;
}
function updateSortHeaders(tableKey){
  const st = TABLE_SORT[tableKey] || { key: 'category', dir: 'asc' };
  document.querySelectorAll(`th[data-sort-table="${tableKey}"]`).forEach(th=>{
    const active = th.dataset.sortKey === st.key;
    th.classList.toggle('sort-active', active);
    const ind = th.querySelector('.sort-ind');
    if(ind) ind.textContent = active ? (st.dir === 'desc' ? '▼' : '▲') : '⇅';
  });
}
function toggleTableSort(tableKey, key){
  const cur = TABLE_SORT[tableKey] || { key: 'category', dir: 'asc' };
  if(cur.key === key) cur.dir = (cur.dir === 'asc') ? 'desc' : 'asc';
  else TABLE_SORT[tableKey] = { key, dir: 'asc' };
  const handlers = {
    ov_gacha: renderHeaderAndOverview,
    ov_events: renderHeaderAndOverview,
    slots: renderSlots,
    users: renderUsers,
    mail: renderMailCatalog,
    gacha_banners: renderGachaBanners,
    gacha_catalog: renderGachaCatalog,
    events: renderEvents,
    event_defs: renderEventDefs,
    hubs: renderHubs,
    hub_catalog: renderHubCatalog,
    passes: renderPassCatalog,
    notices: renderNotices,
    unlocks: renderUnlocks,
    cheats_log: renderCheats,
    baselines: renderBaselines,
  };
  if(handlers[tableKey]) handlers[tableKey]();
}

function targetHeaders(extra){
  const h=Object.assign({},extra||{});
  if(CURRENT_USER && CURRENT_USER.role==='admin' && TARGET_USER_ID){
    h['X-Target-User-Id']=String(TARGET_USER_ID);
  }
  return h;
}
async function _fetchJson(u, init, timeoutMs){
  const ms = Number(timeoutMs || 0);
  if(!ms || typeof AbortController === 'undefined'){
    const r = await fetch(u, init);
    return await r.json();
  }
  const ctrl = new AbortController();
  const timer = setTimeout(()=>ctrl.abort(), ms);
  try{
    const r = await fetch(u, Object.assign({}, init||{}, {signal: ctrl.signal}));
    return await r.json();
  }catch(e){
    if(e && e.name === 'AbortError'){
      throw new Error((init && init.method === 'POST')
        ? T('请求超时（服务端可能仍在处理），请稍后刷新进度核对','Request timed out (server may still be processing); refresh to check')
        : T('请求超时，请检查服务端状态后重试','Request timed out; check server status and retry'));
    }
    throw e;
  }finally{
    clearTimeout(timer);
  }
}
async function jget(u, timeoutMs){return await _fetchJson(u, {headers:targetHeaders()}, timeoutMs);}
async function jpost(u,b, timeoutMs){return await _fetchJson(u, {method:'POST',headers:targetHeaders({'Content-Type':'application/json'}),body:JSON.stringify(b||{})}, timeoutMs);}
function escJs(s){return JSON.stringify(String(s||'')).replace(/</g,'\\u003c').replace(/>/g,'\\u003e').replace(/&/g,'\\u0026').replace(/'/g,'\\u0027').replace(/"/g,'&quot;')}
function escHtml(s){return String(s||'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;')}
function fmtTime(ms){if(!ms||ms>9e13)return T('常驻/未限','Permanent');try{return new Date(Number(ms)).toLocaleString(BD2_I18N.uiLocale(),{hour12:false})}catch(e){return String(ms)}}

function toLocalInput(ms){
  const n=Number(ms||0);
  if(!n||n>9e13) return '';
  const d=new Date(n);
  const pad=v=>String(v).padStart(2,'0');
  return `${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
function fromLocalInput(val){
  if(!val) return 0;
  const t=Date.parse(val);
  return Number.isFinite(t)?t:0;
}

function toast(msg, isErr=false){
  const wrap=document.getElementById('toast-wrap');
  const el=document.createElement('div');
  el.className='toast '+(isErr?'err':'ok');
  el.textContent=msg;
  wrap.appendChild(el);
  setTimeout(()=>{el.style.opacity='0';el.style.transition='opacity .25s';setTimeout(()=>el.remove(),260);},3200);
}

function switchTab(tab, booting=false){
  if(tab==='progression' && CURRENT_USER?.role!=='admin') return;
  if(!document.getElementById('view-'+tab)) tab='overview';
  ACTIVE_TAB=tab;
  localStorage.setItem('bd2_admin_tab', tab);
  document.querySelectorAll('.nav-item').forEach(b=>b.classList.toggle('active', b.dataset.tab===tab));
  document.querySelectorAll('.view').forEach(v=>v.classList.toggle('active', v.id==='view-'+tab));
  if(tab==='progression' && !booting) loadProgression();
  if(tab==='cheats' && !CHEATS_STATE) loadCheats();
  if(tab==='export'){loadBaselines(); if(!STATE_SNAPSHOT) loadState();}
}

function switchEventSub(sub, el){
  if(sub!=='hub') sub='schedule';
  ACTIVE_EV_SUB=sub;
  localStorage.setItem('bd2_admin_ev_sub', sub);
  document.querySelectorAll('#evSubTabs .chip').forEach(c=>c.classList.remove('active'));
  if(el) el.classList.add('active');
  else {
    const idx = sub==='hub' ? 1 : 0;
    const ch = document.querySelectorAll('#evSubTabs .chip')[idx];
    if(ch) ch.classList.add('active');
  }
  document.querySelectorAll('.subview').forEach(v=>v.classList.toggle('active', v.id==='evSub-'+sub));
}

function gachaCategory(gid){
  const m=GACHA_CAT_MAP.get(Number(gid));
  if(!m) return 'special';
  return m.Category || (Number(m.GachaType)===2 ? 'equip' : (Number(m.GachaType)===1 ? 'costume' : 'special'));
}
function gachaCategoryLabel(cat){
  if(cat==='equip') return T('专武池','Weapon');
  if(cat==='costume') return T('服装池','Costume');
  return T('特殊','Special');
}
function gachaTitleText(gid){
  const m=GACHA_CAT_MAP.get(Number(gid));
  return m ? String(m.Title||T(`卡池 #${gid}`,`Banner #${gid}`)) : T(`卡池 #${gid}`,`Banner #${gid}`);
}
function gachaTitle(gid){
  const m=GACHA_CAT_MAP.get(Number(gid));
  const dummy=(m && m.HasBannerArt===false)?` <span class="badge warn" title="${escHtml(T('官服客户端已移除此旧池横幅图，游戏内会显示紫红占位图','Official client removed banner art; shows magenta placeholder in-game'))}">${escHtml(T('占位图','Placeholder'))}</span>`:'';
  return escHtml(gachaTitleText(gid))+dummy;
}
function gachaTypeBadge(cat){
  if(cat==='equip') return `<span class="badge warn">${escHtml(T('专武池','Weapon'))}</span>`;
  if(cat==='costume') return `<span class="badge">${escHtml(T('服装池','Costume'))}</span>`;
  return `<span class="badge">${escHtml(T('特殊','Special'))}</span>`;
}
function eventTypeLabel(et){
  const m=EVENT_TYPE_MAP.get(Number(et));
  return m ? trEvType(m.label) : `Type${et}`;
}
function eventTitleText(ev){
  const def=EVENT_DEF_MAP.get(`${Number(ev.EventType)}:${Number(ev.EventId)}`);
  if(def) return String(def.Title||'');
  const cat=EVENT_CAT.find(x=>Number(x.Id)===Number(ev.Id));
  if(cat) return String(cat.Title||'');
  return `${eventTypeLabel(ev.EventType)} #${ev.EventId}`;
}
function eventTitle(ev){
  return escHtml(eventTitleText(ev));
}
function hubTitleText(hid){
  const h=HUB_CAT_MAP.get(Number(hid));
  return h ? String(h.Title||`Hub #${hid}`) : `Hub #${hid}`;
}
function hubTitle(hid){
  return escHtml(hubTitleText(hid));
}

/* ------------------ 顶部 + 总览看板渲染 ------------------ */
function renderHeaderAndOverview(){
  const sl=SUMMARY.slot||{}, u=SUMMARY.user||{}, c=SUMMARY.counts||{};
  document.getElementById('topSlotPill').textContent=`#${sl.slot_no||sl.id||'-'} ${sl.slot_name||'-'} · Owner ${u.OwnerIndex||'-'}`;
  document.getElementById('kGold').textContent=u.Gold??'-';
  document.getElementById('kDia').textContent=u.FreeJewelry??'-';
  document.getElementById('kRoster').textContent=`${c.characters??0} / ${c.costumes??0}`;
  document.getElementById('kEquip').textContent=c.equips??0;
  document.getElementById('kMail').textContent=c.mails??0;

  const now=Date.now();
  const banners=(OPS_CFG.gacha||{}).schedules||[];
  const activeBanners=banners.filter(b=>b.IsActive && (!b.EndTime||Number(b.EndTime)>=now));
  const events=(OPS_CFG.events||{}).schedules||[];
  const activeEvents=events.filter(e=>e.IsActive && (!e.EndDate||Number(e.EndDate)>=now));
  const passIds=(OPS_CFG.passes||{}).active_ids||[];

  document.getElementById('kBanner').textContent=`${activeBanners.length}/${banners.length}`;
  document.getElementById('kEvent').textContent=`${activeEvents.length}/${events.length}`;
  document.getElementById('navCntSlots').textContent=SLOTS.length;
  document.getElementById('navCntMails').textContent=c.mails??0;
  document.getElementById('navCntGacha').textContent=activeBanners.length;
  document.getElementById('navCntEvents').textContent=activeEvents.length;
  document.getElementById('navCntPass').textContent=passIds.length;

  document.getElementById('ovOwner').textContent=`${u.OwnerIndex||'-'} / ${u.MasterTitle||T('未设置','Unset')}`;
  document.getElementById('ovPack').textContent=`Pack ${sl.last_play_pack||'-'} · ${T('操控','Control')}=${sl.field_char_control_deck_type??2}`;
  document.getElementById('ovCur').textContent=`${u.Gold??0} / ${u.FreeJewelry??0}`;
  document.getElementById('ovAssets').textContent=`${c.characters??0} · ${c.costumes??0} · ${c.items??0} · ${c.equips??0}`;

  const g=OPS_CFG.gacha||{};
  document.getElementById('ovGachaEn').checked=!!g.enabled;
  document.getElementById('ovGachaMode').value=g.mode||'table';
  document.getElementById('ovGachaFree').checked=!!g.free;
  const ovCos=banners.filter(b=>gachaCategory(b.GroupId)==='costume').length;
  const ovEq=banners.filter(b=>gachaCategory(b.GroupId)==='equip').length;
  document.getElementById('ovGachaMeta').textContent=T(`倍率 x${g.rate_multiplier??1} · 服装${ovCos} / 专武${ovEq}`,`Rate x${g.rate_multiplier??1} · Costume ${ovCos} / Weapon ${ovEq}`);

  const ovCat=GACHA_CAT_FILTER.ov||'all';
  const ovBanners=sortTableRows('ov_gacha', banners.filter(b=>ovCat==='all'||gachaCategory(b.GroupId)===ovCat), {
    category:b=>gachaCategoryLabel(gachaCategory(b.GroupId)),
    name:b=>gachaTitleText(b.GroupId),
    id:b=>Number(b.GroupId||0),
  });
  updateSortHeaders('ov_gacha');
  document.getElementById('ovGachaRows').innerHTML=ovBanners.map(b=>{
    const exp=b.EndTime&&Number(b.EndTime)<now;
    const st=!b.IsActive?`<span class="badge off">${escHtml(T('停用','Off'))}</span>`:(exp?`<span class="badge warn">${escHtml(T('过期','Expired'))}</span>`:`<span class="badge active">${escHtml(T('生效','Active'))}</span>`);
    return `<tr><td><b>${b.GroupId}</b></td><td>${gachaTitle(b.GroupId)}</td><td>${gachaTypeBadge(gachaCategory(b.GroupId))}</td><td class="muted">${fmtTime(b.EndTime)}</td><td>${st}</td>
      <td class="act"><button class="sm" onclick="toggleBanner(${b.GroupId},${!b.IsActive})">${b.IsActive?escHtml(T('停用','Disable')):escHtml(T('启用','Enable'))}</button> <button class="sm" onclick="extendBanner(${b.GroupId},30)">${escHtml(T('+30天','+30d'))}</button></td></tr>`;
  }).join('')||`<tr><td colspan="6" class="muted">${escHtml(T('暂无该类别卡池','No banners in this category'))}</td></tr>`;

  const ovEvents=sortTableRows('ov_events', events, {
    category:e=>eventTypeLabel(e.EventType),
    name:e=>eventTitleText(e),
    id:e=>Number(e.Id||0),
  });
  updateSortHeaders('ov_events');
  document.getElementById('ovEventRows').innerHTML=ovEvents.map(e=>{
    const exp=e.EndDate&&Number(e.EndDate)<now;
    const st=!e.IsActive?`<span class="badge off">${escHtml(T('停用','Off'))}</span>`:(exp?`<span class="badge warn">${escHtml(T('过期','Expired'))}</span>`:`<span class="badge active">${escHtml(T('启用','Active'))}</span>`);
    return `<tr><td><b>${e.Id}</b></td><td><span class="badge">${escHtml(eventTypeLabel(e.EventType))}</span></td><td>${eventTitle(e)}</td><td>${st}</td>
      <td class="act"><button class="sm" onclick="toggleEvent(${e.Id},${!e.IsActive})">${e.IsActive?escHtml(T('停用','Disable')):escHtml(T('启用','Enable'))}</button></td></tr>`;
  }).join('')||`<tr><td colspan="5" class="muted">${escHtml(T('暂无活动排期','No events scheduled'))}</td></tr>`;

  const p=OPS_CFG.passes||{}, n=OPS_CFG.notices||{}, ov=OPS_CFG.overrides||{};
  document.getElementById('ovPassStat').textContent=T(`${passIds.length} 个 · ${p.free_premium?'免扣费':'正常扣费'}`,`${passIds.length} active · ${p.free_premium?'Free':'Paid'}`);
  document.getElementById('ovNoticeStat').textContent=T(`${n.mode||'template'} · ${(n.items||[]).length} 条`,`${n.mode||'template'} · ${(n.items||[]).length} items`);
  document.getElementById('ovUnlockAll').value=(ov.unlock_all===null||ov.unlock_all===undefined)?'default':String(!!ov.unlock_all);
  document.getElementById('ovShopFree').checked=!!ov.shop_free;
  const firstNotice=(n.items||[])[0];
  document.getElementById('ovNoticePreview').textContent=firstNotice?T(`首条公告: #${firstNotice.Id} ${firstNotice.Title}`,`First notice: #${firstNotice.Id} ${firstNotice.Title}`):T('暂无自定义公告条目','No custom notices');
}

/* ------------------ 存档槽位与改档 ------------------ */
function renderSlots(){
  const sorted=sortTableRows('slots', SLOTS, {
    category:s=>String(s.slot_tag||''),
    name:s=>String(s.slot_name||''),
    id:s=>Number(s.slot_no||s.id||0),
  });
  updateSortHeaders('slots');
  document.getElementById('slotsBody').innerHTML=sorted.map((s,idx)=>{
    const no=s.slot_no||(idx+1);
    const c=s.counts||{};
    const bActive=s.is_active?`<span class="badge active">${escHtml(T('当前激活','Active'))}</span>`:'';
    const bLock=s.is_protected?`<span class="badge locked">${escHtml(T('保护锁','Locked'))}</span>`:'';
    const bTag=`<span class="badge">${escHtml(s.slot_tag)}</span>`;
    const qName=escJs(s.slot_name);
    return `<tr>
      <td><b>#${no}</b></td>
      <td>${bTag}</td>
      <td><b>${escHtml(s.slot_name)}</b> ${bActive} ${bLock}</td>
      <td class="muted">Owner=${s.owner_index} | Pack=${s.last_play_pack}</td>
      <td class="num">${c.characters||0} / ${c.costumes||0}</td>
      <td class="num">${c.items||0}</td>
      <td class="num">${c.gold||0} / ${c.free_jewelry||0}</td>
      <td class="act">
        <button class="sm primary" onclick="switchSlot(${s.id})" ${s.is_active?'disabled':''}>${escHtml(T('切换','Switch'))}</button>
        <button class="sm" onclick="cloneSlot(${s.id},${qName})">${escHtml(T('克隆','Clone'))}</button>
        <button class="sm" onclick="renameSlot(${s.id},${qName})">${escHtml(T('重命名','Rename'))}</button>
        <button class="sm" onclick="protectSlot(${s.id},${no},${!s.is_protected})">${s.is_protected?escHtml(T('解锁','Unlock')):escHtml(T('锁定','Lock'))}</button>
        <button class="sm danger" onclick="deleteSlot(${s.id},${no},${qName})" ${(s.is_protected||s.is_active)?'disabled':''}>${escHtml(T('删除','Delete'))}</button>
      </td>
    </tr>`;
  }).join('')||`<tr><td colspan="8" class="muted">${escHtml(T('暂无存档','No saves found'))}</td></tr>`;
}
async function loadSlots(){
  const r=await jget('/admin/slots');
  SLOTS=r.slots||[];
  renderSlots();
  renderHeaderAndOverview();
}

async function createSlot(activate){
  const name=(document.getElementById('newSlotName').value||'').trim()||T('空白新档','New Save');
  const r=await jpost('/admin/slots/create',{slot_name:name,activate});
  if(r.ok){
    document.getElementById('newSlotName').value='';
    toast(T(
      `已创建 #${r.slot.slot_no||r.slot.id}「${r.slot.slot_name}」`+(activate?'（已切换，请重启客户端）':''),
      `Created #${r.slot.slot_no||r.slot.id} "${r.slot.slot_name}"`+(activate?' (activated — restart client)':'')
    ));
    await refreshActiveAccount();
  }else toast(r.error||T('创建失败','Create failed'),true);
}
async function switchSlot(id){
  const r=await jpost('/admin/slots/switch',{id});
  if(r.ok){
    const warn=r.slot.game_running
      ? T('（检测到游戏正在运行，请重启客户端！）',' (game is running — restart client!)')
      : T('（请重启客户端生效）',' (restart client to apply)');
    toast(T(`已切换到 #${r.slot.slot_no||r.slot.id}「${r.slot.slot_name}」${warn}`,`Switched to #${r.slot.slot_no||r.slot.id} "${r.slot.slot_name}"${warn}`));
    await refreshActiveAccount();
  }else toast(r.error||T('切换失败','Switch failed'),true);
}
async function cloneSlot(id,oldName){
  const name=prompt(T('输入克隆存档名称：','Cloned save name:'), oldName+T(' · 副本',' (Copy)'));
  if(!name) return;
  const r=await jpost('/admin/slots/clone',{id,slot_name:name});
  if(r.ok){toast(T(`已克隆为「${r.slot.slot_name}」`,`Cloned to "${r.slot.slot_name}"`));await loadSlots();}
  else toast(r.error||T('克隆失败','Clone failed'),true);
}
async function renameSlot(id,oldName){
  const name=prompt(T('输入新存档名称：','New save name:'), oldName);
  if(!name) return;
  const r=await jpost('/admin/slots/rename',{id,slot_name:name});
  if(r.ok){toast(T(`已重命名为「${r.slot.slot_name}」`,`Renamed to "${r.slot.slot_name}"`));await Promise.all([loadSlots(),loadSummary()]);}
  else toast(r.error||T('重命名失败','Rename failed'),true);
}
async function protectSlot(id,slotNo,val){
  const r=await jpost('/admin/slots/protect',{id,protected:val});
  if(r.ok){toast(T(`已${val?'锁定保护':'解除保护'} #${r.slot.slot_no||slotNo}`,`${val?'Locked':'Unlocked'} slot #${r.slot.slot_no||slotNo}`));await Promise.all([loadSlots(),loadSummary()]);}
  else toast(r.error||T('操作失败','Action failed'),true);
}
async function deleteSlot(id,slotNo,name){
  if(!confirm(T(`确认永久删除存档 #${slotNo}「${name}」？此操作不可恢复。`,`Permanently delete save #${slotNo} "${name}"? This cannot be undone.`))) return;
  const r=await jpost('/admin/slots/delete',{id});
  if(r.ok){toast(T(`已删除 #${slotNo}「${name}」`,`Deleted #${slotNo} "${name}"`));await loadSlots();}
  else toast(r.error||T('删除失败','Delete failed'),true);
}
async function resetSave(){
  const btn=document.getElementById('reset-save'), status=document.getElementById('reset-result');
  if(!confirm(T('请先关闭游戏。确认重置当前激活存档并从头开始？','Close the game first. Reset the active save and start fresh?'))) return;
  btn.disabled=true; status.textContent=T('正在重置…','Resetting…');
  try{
    const r=await jpost('/admin/reset_save',{confirm:true});
    if(!r.ok) throw new Error(r.error||T('重置失败','Reset failed'));
    status.textContent=T('新档已重置，可以启动游戏。','Save reset. You can launch the game now.');
    STATE_SNAPSHOT=null;
    document.getElementById('raw').textContent=T('已重置存档，请重新点击导出…','Save reset — click Export again…');
    toast(T('当前激活存档已重置','Active save reset'));
    await refreshActiveAccount();
  }catch(err){status.textContent=err.message;toast(err.message,true);}
  finally{btn.disabled=false;}
}
async function postAction(u,b,okMsg){
  const r=await jpost(u,b);
  toast(r.ok!==false?(trInline(okMsg)||T('操作成功','Done')):(r.error||T('操作失败','Action failed')), r.ok===false);
  await Promise.all([loadSlots(),loadSummary()]);
}

/* ------------------ 全品类邮件发放 ------------------ */
async function loadMailMeta(){
  const r=await jget('/admin/mail/catalog?category=meta');
  MAIL_META=r.categories||[];
  if(!MAIL_META.some(m=>m.key===ACTIVE_MAIL_CAT) && MAIL_META.length){
    ACTIVE_MAIL_CAT=MAIL_META[0].key;
  }
  renderMailCategoryTabs();
  syncMailFilterOptions();
}
function renderMailCategoryTabs(){
  document.getElementById('mailCatTabs').innerHTML=MAIL_META.map(m=>
    `<span class="chip ${m.key===ACTIVE_MAIL_CAT?'active':''}" onclick="selectMailCat('${m.key}')">${escHtml(trMailCat(m.label))} (${m.count})</span>`
  ).join('');
}
function syncMailFilterOptions(){
  const sel=document.getElementById('mailSubFilter');
  const prev=sel?sel.value:'all';
  const meta=MAIL_META.find(m=>m.key===ACTIVE_MAIL_CAT)||{};
  const subs=meta.subcategories||[{key:'all',label:'全部'}];
  sel.innerHTML=subs.map(s=>`<option value="${escHtml(s.key)}">${escHtml(trMailCat(s.label))}</option>`).join('');
  if(subs.some(s=>String(s.key)===String(prev))) sel.value=prev;
  document.getElementById('mailGradeFilter').value='0';
  document.getElementById('mailGradeFilter').style.display=meta.has_grade?'':'none';
  document.getElementById('mailUnownedWrap').style.display=(ACTIVE_MAIL_CAT!=='currency')?'':'none';
  if(ACTIVE_MAIL_CAT==='currency') document.getElementById('mailOnlyUnowned').checked=false;
}
async function selectMailCat(cat){
  ACTIVE_MAIL_CAT=cat;
  renderMailCategoryTabs();
  syncMailFilterOptions();
  await ensureMailCatLoaded(cat, false);
  renderMailCatalog();
}
async function reloadMailCategory(){
  await ensureMailCatLoaded(ACTIVE_MAIL_CAT, true);
  renderMailCatalog();
  toast(T('已刷新当前分类目录','Category catalog refreshed'));
}
async function ensureMailCatLoaded(cat, force){
  if(!force && MAIL_CAT_CACHE[cat]) return MAIL_CAT_CACHE[cat];
  const r=await jget('/admin/mail/catalog?category='+encodeURIComponent(cat));
  MAIL_CAT_CACHE[cat]=r.items||[];
  return MAIL_CAT_CACHE[cat];
}
function gradeBadgeHtml(item){
  if(ACTIVE_MAIL_CAT==='costume') return `<span class="badge">★${item.Grade||'?'}</span>`;
  if(ACTIVE_MAIL_CAT==='equip'){
    const g=Number(item.Grade||1);
    const lbl={4:'UR',3:'SR',2:'R',1:'N'}[g]||`G${g}`;
    const cls=g>=4?'warn':(g===3?'active':'');
    const q=Number(item.Quality||0);
    const qCls=q>=3?'active':(q===2?'warn':'');
    const qHtml=item.QualityLabel?` <span class="badge ${qCls}">${escHtml(trQual(item.QualityLabel))}</span>`:'';
    return `<span class="badge ${cls}">${lbl}</span>${qHtml}`;
  }
  return item.Grade?`<span class="badge">★${item.Grade}</span>`:'';
}
function renderMailCatalog(){
  updateSortHeaders('mail');
  const items=MAIL_CAT_CACHE[ACTIVE_MAIL_CAT];
  if(!items){
    document.getElementById('mailCatalogBody').innerHTML=`<tr><td colspan="5" class="muted">${escHtml(T('正在加载目录…','Loading catalog…'))}</td></tr>`;
    return;
  }
  const sub=document.getElementById('mailSubFilter').value||'all';
  const grade=Number(document.getElementById('mailGradeFilter').value||0);
  const onlyUnowned=document.getElementById('mailOnlyUnowned').checked;
  const q=(document.getElementById('mailQ').value||'').trim().toLowerCase();
  const matched=items.filter(it=>{
    if(sub!=='all' && it.Sub!==sub) return false;
    if(grade && Number(it.Grade||0)!==grade) return false;
    if(ACTIVE_MAIL_CAT!=='currency' && onlyUnowned && it.owned) return false;
    if(!q) return true;
    return String(it.Id).includes(q)
      || String(it.Type).includes(q)
      || (it.Name||'').toLowerCase().includes(q)
      || (it.SubLabel||'').toLowerCase().includes(q)
      || trMailCat(it.SubLabel||'').toLowerCase().includes(q)
      || (it.QualityLabel||'').toLowerCase().includes(q)
      || trQual(it.QualityLabel||'').toLowerCase().includes(q)
      || (it.Desc||'').toLowerCase().includes(q)
      || (it.CharName||'').toLowerCase().includes(q);
  });
  const sorted=sortTableRows('mail', matched, {
    category:r=>trMailCat(r.SubLabel||''),
    name:r=>String(r.Name||''),
    id:r=>Number(r.Id||0),
    idCmp:(a,b)=>cmpNum(a.Type,b.Type)||cmpNum(a.Id,b.Id),
    tie:(a,b)=>cmpNum(b.Grade,a.Grade)||cmpNum(b.Quality,a.Quality)||cmpNum(a.Type,b.Type)||cmpNum(a.Id,b.Id),
  });
  document.getElementById('mailResultCount').textContent=(matched.length!==items.length)
    ? T(`匹配 ${matched.length} / ${items.length} 项`,`${matched.length} / ${items.length} matched`)
    : T(`匹配 ${matched.length} 项`,`${matched.length} items`);
  document.getElementById('mailCatalogBody').innerHTML=sorted.map(it=>{
    const qid=`mq_${it.Type}_${it.Id}`;
    const ownedTag=(ACTIVE_MAIL_CAT==='costume')
      ? (it.owned?`<span class="badge owned">${escHtml(T(`已拥有 +${it.level}`,`Owned +${it.level}`))}</span>`:`<span class="badge">${escHtml(T('未拥有','Unowned'))}</span>`)
      : (ACTIVE_MAIL_CAT!=='currency'
        ? (it.owned?`<span class="badge owned">${escHtml(T('已拥有','Owned'))}${Number(it.owned_count||0)>1?' x'+it.owned_count:''}</span>`:`<span class="badge">${escHtml(T('未拥有','Unowned'))}</span>`)
        : '');
    const maxNeed=(ACTIVE_MAIL_CAT==='costume')
      ? (it.owned?Math.max((it.MaxLevel||5)-it.level,1):((it.MaxLevel||5)+1))
      : 0;
    const extraBtn=(ACTIVE_MAIL_CAT==='costume')
      ? `<button class="sm" onclick="sendItemMail(${it.Type},${it.Id},${maxNeed},${escJs(it.Name)})">${escHtml(T(`满破(${maxNeed})`,`Max(${maxNeed})`))}</button> `
      : '';
    return `<tr>
      <td><span class="badge">${escHtml(trMailCat(it.SubLabel||''))}</span> ${gradeBadgeHtml(it)}</td>
      <td><b>${escHtml(it.Name)}</b> ${ownedTag}${it.Desc?`<div class="sub">${escHtml(it.Desc)}</div>`:''}</td>
      <td class="muted">${it.Type} / ${it.Id}</td>
      <td><input type="number" id="${qid}" min="1" value="${Number(it.DefaultCount||1)}" style="width:68px;padding:2px 5px"></td>
      <td class="act">
        ${extraBtn}<button class="sm primary" onclick="sendItemDirect(${it.Type},${it.Id},${escJs(it.Name)})">${escHtml(T('直发','Send'))}</button>
        <button class="sm" onclick="addToCart(${it.Type},${it.Id},${escJs(it.Name)})">${escHtml(T('+清单','+Cart'))}</button>
      </td>
    </tr>`;
  }).join('')||`<tr><td colspan="5" class="muted">${escHtml(T('无匹配物品','No matching items'))}</td></tr>`;
}
async function sendItemMail(type,id,count,name){
  const cnt=Math.max(1,parseInt(count||'1')||1);
  const label=name||`Type=${type} Id=${id}`;
  const r=await jpost('/admin/send_mail',{title:T(`补给：${label} x${cnt}`,`Supply: ${label} x${cnt}`),items:[{Type:type,Id:id,Count:cnt}]});
  toast(r.ok?(r.notice||T(`已投递「${r.title}」（未领邮件 ${r.unread} 封）`,`Sent "${r.title}" (unread: ${r.unread})`)):(r.error||T('投递失败','Send failed')), !r.ok);
  await Promise.all([loadSlots(),loadSummary()]);
}
async function sendItemDirect(type,id,name){
  const el=document.getElementById(`mq_${type}_${id}`);
  const cnt=Math.max(1,parseInt((el&&el.value)||'1')||1);
  await sendItemMail(type,id,cnt,name);
}
function addToCart(type,id,name){
  const el=document.getElementById(`mq_${type}_${id}`);
  const cnt=Math.max(1,parseInt((el&&el.value)||'1')||1);
  const existing=MAIL_CART.find(x=>x.Type===Number(type) && x.Id===Number(id));
  if(existing){
    existing.Count+=cnt;
  }else{
    MAIL_CART.push({Type:Number(type),Id:Number(id),Count:cnt,Name:String(name||`Type=${type} Id=${id}`)});
  }
  renderMailCart();
  toast(T(`已加入清单：${name||id} x${cnt}`,`Added to cart: ${name||id} x${cnt}`));
}
function renderMailCart(){
  document.getElementById('mailCartCount').textContent=T(`${MAIL_CART.length} 项`,`${MAIL_CART.length} items`);
  document.getElementById('mailCartBody').innerHTML=MAIL_CART.map((it,idx)=>`<tr>
    <td><b>${escHtml(it.Name)}</b></td>
    <td class="muted">${it.Type}:${it.Id}</td>
    <td><input type="number" min="1" value="${it.Count}" style="width:64px;padding:2px 5px" onchange="updateCartQty(${idx},this.value)"></td>
    <td class="act"><button class="sm danger" onclick="removeCartItem(${idx})">×</button></td>
  </tr>`).join('')||`<tr><td colspan="4" class="muted">${escHtml(T('清单为空，在左侧点击「+清单」可多附件打包发送','Cart is empty. Click "+Cart" on the left to bundle attachments.'))}</td></tr>`;
}
function updateCartQty(idx,val){
  const v=Math.max(1,parseInt(val||'1')||1);
  if(MAIL_CART[idx]) MAIL_CART[idx].Count=v;
}
function removeCartItem(idx){
  MAIL_CART.splice(idx,1);
  renderMailCart();
}
function clearMailCart(){
  MAIL_CART=[];
  renderMailCart();
}
async function sendCartMail(){
  if(!MAIL_CART.length){toast(T('待发邮件清单为空，请先在左侧点击「+清单」','Mail cart is empty. Click "+Cart" first.'),true);return;}
  const title=(document.getElementById('cartTitle').value||'').trim()
    || (MAIL_CART.length===1?T(`补给：${MAIL_CART[0].Name} x${MAIL_CART[0].Count}`,`Supply: ${MAIL_CART[0].Name} x${MAIL_CART[0].Count}`):T(`自建服全品类补给（${MAIL_CART.length} 项）`,`Supply Bundle (${MAIL_CART.length} items)`));
  const message=(document.getElementById('cartMsg').value||'').trim();
  const items=MAIL_CART.map(x=>({Type:x.Type,Id:x.Id,Count:x.Count}));
  const r=await jpost('/admin/send_mail',{title,message,items});
  if(r.ok){
    toast(r.notice||T(`已投递「${r.title}」（未领邮件 ${r.unread} 封）`,`Sent "${r.title}" (unread: ${r.unread})`));
    MAIL_CART=[];
    renderMailCart();
    await Promise.all([loadSlots(),loadSummary()]);
  }else toast(r.error||T('投递失败','Send failed'),true);
}
async function sendPresetMail(items,title){
  const trTitle=trInline(title);
  const r=await jpost('/admin/send_mail',{title:trTitle,items});
  toast(r.ok?(r.notice||T(`已投递「${r.title}」（未领邮件 ${r.unread} 封）`,`Sent "${r.title}" (unread: ${r.unread})`)):(r.error||T('投递失败','Send failed')), !r.ok);
  await Promise.all([loadSlots(),loadSummary()]);
}
async function sendQuickMail(type,id,inputId,label){
  const cnt=parseInt(document.getElementById(inputId).value||'0');
  if(!cnt||cnt<=0){toast(T('请输入大于 0 的数量','Enter a quantity > 0'),true);return;}
  const trLbl=trInline(label);
  const r=await jpost('/admin/send_mail',{title:T(`补给：${trLbl} x${cnt}`,`Supply: ${trLbl} x${cnt}`),items:[{Type:type,Id:id,Count:cnt}]});
  toast(r.ok?(r.notice||T(`已投递「${r.title}」（未领邮件 ${r.unread} 封）`,`Sent "${r.title}" (unread: ${r.unread})`)):(r.error||T('投递失败','Send failed')), !r.ok);
  await Promise.all([loadSlots(),loadSummary()]);
}
async function sendCustomMail(){
  const t=parseInt(document.getElementById('mType').value||'0'), i=parseInt(document.getElementById('mId').value||'0'), c=parseInt(document.getElementById('mCount').value||'0');
  const title=(document.getElementById('mTitle').value||'').trim()||T(`补给：Type=${t} Id=${i} x${c}`,`Supply: Type=${t} Id=${i} x${c}`);
  if(!t||c<=0){toast(T('请填写有效 Type 和 Count','Enter valid Type and Count'),true);return;}
  const r=await jpost('/admin/send_mail',{title,items:[{Type:t,Id:i,Count:c}]});
  toast(r.ok?(r.notice||T(`已投递「${r.title}」（未领邮件 ${r.unread} 封）`,`Sent "${r.title}" (unread: ${r.unread})`)):(r.error||T('投递失败','Send failed')), !r.ok);
  await Promise.all([loadSlots(),loadSummary()]);
}

/* ------------------ 抽卡卡池分类与操作 ------------------ */
function setGachaCat(scope, cat, el){
  GACHA_CAT_FILTER[scope]=cat;
  const wrapId = scope==='ov' ? 'ovGachaCatChips' : (scope==='gb' ? 'gbCatChips' : 'gcCatChips');
  document.querySelectorAll(`#${wrapId} .chip`).forEach(c=>c.classList.remove('active'));
  if(el) el.classList.add('active');
  if(scope==='ov') renderHeaderAndOverview();
  else if(scope==='gb') renderGachaBanners();
  else renderGachaCatalog();
}

function updateGachaCatCounts(){
  const banners=(OPS_CFG.gacha||{}).schedules||[];
  const bCos=banners.filter(b=>gachaCategory(b.GroupId)==='costume').length;
  const bEq=banners.filter(b=>gachaCategory(b.GroupId)==='equip').length;
  const bChips=document.querySelectorAll('#gbCatChips .chip');
  if(bChips.length===3){
    bChips[0].textContent=T(`全部 (${banners.length})`,`All (${banners.length})`);
    bChips[1].textContent=T(`服装池 (${bCos})`,`Costume (${bCos})`);
    bChips[2].textContent=T(`专武池 (${bEq})`,`Weapon (${bEq})`);
  }
  const onlyArtEl=document.getElementById('gcOnlyRealArt');
  const onlyArt=onlyArtEl?onlyArtEl.checked:false;
  const catPool=onlyArt?GACHA_CAT.filter(c=>c.HasBannerArt!==false):GACHA_CAT;
  const gcCntEl=document.getElementById('gcCatCnt');
  if(gcCntEl) gcCntEl.textContent=onlyArt?`${catPool.length}/${GACHA_CAT.length}`:String(GACHA_CAT.length);
  const cCos=catPool.filter(c=>c.Category==='costume'||Number(c.GachaType)===1).length;
  const cEq=catPool.filter(c=>c.Category==='equip'||Number(c.GachaType)===2).length;
  const cChips=document.querySelectorAll('#gcCatChips .chip');
  if(cChips.length===3){
    cChips[0].textContent=T(`全部 (${catPool.length})`,`All (${catPool.length})`);
    cChips[1].textContent=T(`服装池 (${cCos})`,`Costume (${cCos})`);
    cChips[2].textContent=T(`专武池 (${cEq})`,`Weapon (${cEq})`);
  }
}

function renderGachaBanners(){
  const list=(OPS_CFG.gacha||{}).schedules||[];
  const cat=GACHA_CAT_FILTER.gb||'all';
  const q=(document.getElementById('gbQ').value||'').trim().toLowerCase();
  const mode=document.getElementById('gbFilter').value;
  const now=Date.now();
  const filtered=sortTableRows('gacha_banners', list.filter(b=>{
    const bCat=gachaCategory(b.GroupId);
    if(cat!=='all' && bCat!==cat) return false;
    const exp=b.EndTime&&Number(b.EndTime)<now;
    const isAct=b.IsActive&&!exp;
    if(mode==='active'&&!isAct) return false;
    if(mode==='off'&&isAct) return false;
    const t=gachaTitleText(b.GroupId).toLowerCase();
    return !q||String(b.GroupId).includes(q)||t.includes(q);
  }), {
    category:b=>gachaCategoryLabel(gachaCategory(b.GroupId)),
    name:b=>gachaTitleText(b.GroupId),
    id:b=>Number(b.GroupId||0),
  });
  updateSortHeaders('gacha_banners');
  document.getElementById('gachaBannersBody').innerHTML=filtered.map(b=>{
    const bCat=gachaCategory(b.GroupId);
    const exp=b.EndTime&&Number(b.EndTime)<now;
    const st=!b.IsActive?`<span class="badge off">${escHtml(T('已停用','Disabled'))}</span>`:(exp?`<span class="badge warn">${escHtml(T('已过期','Expired'))}</span>`:`<span class="badge active">${escHtml(T('生效中','Active'))}</span>`);
    return `<tr>
      <td><b>${b.GroupId}</b></td>
      <td>${gachaTypeBadge(bCat)}</td>
      <td>${gachaTitle(b.GroupId)}</td>
      <td class="muted">${fmtTime(b.EndTime)}</td>
      <td>${st}</td>
      <td class="act">
        <button class="sm" onclick="toggleBanner(${b.GroupId},${!b.IsActive})">${b.IsActive?escHtml(T('停用','Disable')):escHtml(T('启用','Enable'))}</button>
        <button class="sm" onclick="extendBanner(${b.GroupId},30)">${escHtml(T('+30天','+30d'))}</button>
        <button class="sm danger" onclick="deleteBanner(${b.GroupId})">${escHtml(T('下架','Remove'))}</button>
      </td>
    </tr>`;
  }).join('')||`<tr><td colspan="6" class="muted">${escHtml(T('无匹配已上架卡池','No matching active banners'))}</td></tr>`;
}

function renderGachaCatalog(){
  updateGachaCatCounts();
  const cat=GACHA_CAT_FILTER.gc||'all';
  const q=(document.getElementById('gq').value||'').trim().toLowerCase();
  const onlyArtEl=document.getElementById('gcOnlyRealArt');
  const onlyArt=onlyArtEl?onlyArtEl.checked:false;
  const activeSet=new Set(((OPS_CFG.gacha||{}).schedules||[]).map(x=>Number(x.GroupId)));
  const list=sortTableRows('gacha_catalog', GACHA_CAT.filter(c=>{
    if(onlyArt && c.HasBannerArt===false) return false;
    const cCat=c.Category||(Number(c.GachaType)===2?'equip':(Number(c.GachaType)===1?'costume':'special'));
    if(cat!=='all' && cCat!==cat) return false;
    return !q||String(c.GroupId).includes(q)||String(c.PickUpItemId).includes(q)||(c.Title||'').toLowerCase().includes(q)||(c.PickUpName||'').toLowerCase().includes(q);
  }), {
    category:c=>gachaCategoryLabel(c.Category||(Number(c.GachaType)===2?'equip':(Number(c.GachaType)===1?'costume':'special'))),
    name:c=>String(c.Title||''),
    id:c=>Number(c.GroupId||0),
  });
  updateSortHeaders('gacha_catalog');
  document.getElementById('gachaCatalogBody').innerHTML=list.map(c=>{
    const on=activeSet.has(Number(c.GroupId));
    const cCat=c.Category||(Number(c.GachaType)===2?'equip':(Number(c.GachaType)===1?'costume':'special'));
    const dummy=(c.HasBannerArt===false)?` <span class="badge warn" title="${escHtml(T('官服客户端已移除此旧池横幅图，游戏内会显示紫红占位图','Official client removed banner art; shows magenta placeholder in-game'))}">${escHtml(T('占位图','Placeholder'))}</span>`:'';
    return `<tr>
      <td><b>${c.GroupId}</b> ${on?`<span class="badge active">${escHtml(T('已架','Live'))}</span>`:''}</td>
      <td>${escHtml(c.Title)}${dummy}<div class="sub">PickUp=${c.PickUpItemId} | 1x=${c.OneTimeGachaId} 10x=${c.TenTimeGachaId}</div></td>
      <td>${gachaTypeBadge(cCat)}</td>
      <td class="act"><button class="sm primary" onclick="upsertBanner(${c.GroupId})">${on?escHtml(T('更新','Update')):escHtml(T('上架','Publish'))}</button></td>
    </tr>`;
  }).join('')||`<tr><td colspan="4" class="muted">${escHtml(T('无匹配卡池','No matching banners'))}</td></tr>`;
}

function renderGachaState(){
  const st=GACHA_STATE||{};
  const users=st.users||[], fixed=st.fixed||[];
  const uTxt=users.map(u=>T(`G${u.GroupId}:${u.Point}pt/${u.TotalBuyCount}抽`,`G${u.GroupId}:${u.Point}pt/${u.TotalBuyCount} pulls`)).join(' | ')||T('暂无点数记录','No points recorded');
  const fTxt=fixed.map(f=>`Fixed${f.FixedId}(T${f.Type})=${f.Count}`).join(', ')||T('无','None');
  document.getElementById('gachaStateBrief').textContent=T(`日志=${st.log_count||0}条 · 保底=[${fTxt}]`,`Logs=${st.log_count||0} · Pity=[${fTxt}]`);
  document.getElementById('gachaState').textContent=T(`点数详情: ${uTxt}`,`Points: ${uTxt}`);
}

async function saveGachaConfig(){
  const r=await jpost('/admin/ops/gacha/config',{
    enabled:document.getElementById('opGachaEn').checked,
    mode:document.getElementById('opGachaMode').value,
    free:document.getElementById('opGachaFree').checked,
    rate_multiplier:parseFloat(document.getElementById('opGachaMult').value||'1')||1,
    fixed_char_id:parseInt(document.getElementById('opGachaFixedCid').value||'6090')||6090,
  });
  toast(r.ok?T('抽卡全局设置已保存','Gacha settings saved'):(r.error||T('保存失败','Save failed')), !r.ok);
  await loadOps();
}
async function quickSaveGacha(){
  const r=await jpost('/admin/ops/gacha/config',{
    enabled:document.getElementById('ovGachaEn').checked,
    mode:document.getElementById('ovGachaMode').value,
    free:document.getElementById('ovGachaFree').checked,
  });
  toast(r.ok?T('已实时保存抽卡全局开关','Gacha toggles saved'):(r.error||T('保存失败','Save failed')), !r.ok);
  await loadOps();
}
async function upsertBanner(gid){
  const days=parseInt(document.getElementById('gDays').value||'90')||90;
  const freeBonus=document.getElementById('gFreeBonus').checked;
  const r=await jpost('/admin/ops/gacha/banner/upsert',{GroupId:gid,duration_days:days,IsActive:true,IsGachaFreeCountBonus:freeBonus});
  toast(r.ok?T(`卡池 Group ${gid} 已上架 (${days}天)`,`Banner Group ${gid} published (${days}d)`):(r.error||T('操作失败','Action failed')), !r.ok);
  await loadOps();
}
async function toggleBanner(gid,active){
  const cur=((OPS_CFG.gacha||{}).schedules||[]).find(x=>Number(x.GroupId)===Number(gid))||{GroupId:gid};
  const r=await jpost('/admin/ops/gacha/banner/upsert',{...cur,IsActive:active});
  toast(r.ok?T(`卡池 ${gid} 已${active?'启用':'停用'}`,`Banner ${gid} ${active?'enabled':'disabled'}`):(r.error||T('失败','Failed')), !r.ok);
  await loadOps();
}
async function extendBanner(gid,days){
  const now=Date.now();
  const r=await jpost('/admin/ops/gacha/banner/upsert',{GroupId:gid,StartTime:now,EndTime:now+days*86400000,IsActive:true});
  toast(r.ok?T(`卡池 ${gid} 已延期 ${days} 天`,`Banner ${gid} extended +${days}d`):(r.error||T('失败','Failed')), !r.ok);
  await loadOps();
}
async function deleteBanner(gid){
  const r=await jpost('/admin/ops/gacha/banner/delete',{GroupId:gid});
  toast(r.ok?T(`卡池 ${gid} 已下架`,`Banner ${gid} removed`):(r.error||T('失败','Failed')), !r.ok);
  await loadOps();
}
async function resetGachaState(action){
  const r=await jpost('/admin/ops/gacha/state/reset',{action});
  toast(r.ok?T('已重置当前档抽卡状态','Gacha state reset'):(r.error||T('失败','Failed')), !r.ok);
  await loadOps();
}
async function setGachaPoints(){
  const gid=parseInt(document.getElementById('setPtGid').value||'0'), pts=parseInt(document.getElementById('setPtVal').value||'0');
  if(!gid){toast(T('请填写 GroupId','Enter GroupId'),true);return;}
  const r=await jpost('/admin/ops/gacha/state/reset',{action:'set_points',GroupId:gid,Point:pts});
  toast(r.ok?T(`已将 Group ${gid} 点数设为 ${pts}`,`Set Group ${gid} points to ${pts}`):(r.error||T('失败','Failed')), !r.ok);
  await loadOps();
}

/* ------------------ 限时活动（增删改 + EventHub） ------------------ */
function populateEventTypeSelects(){
  const opts=EVENT_TYPES.map(m=>`<option value="${m.type}">${m.type} · ${escHtml(trEvType(m.label))}</option>`).join('');
  const s1=document.getElementById('evType'), p1=s1?s1.value:'';
  const s2=document.getElementById('evTypeFilter'), p2=s2?s2.value:'all';
  const s3=document.getElementById('evDefTypeFilter'), p3=s3?s3.value:'all';
  if(s1){ s1.innerHTML=opts; if(p1 && [...s1.options].some(o=>o.value===p1)) s1.value=p1; }
  if(s2){ s2.innerHTML=`<option value="all">${escHtml(T('全部类型','All Types'))}</option>`+opts; if([...s2.options].some(o=>o.value===p2)) s2.value=p2; }
  if(s3){ s3.innerHTML=`<option value="all">${escHtml(T('全部类型','All Types'))}</option>`+opts; if([...s3.options].some(o=>o.value===p3)) s3.value=p3; }
}

function renderEvents(){
  const list=(OPS_CFG.events||{}).schedules||[];
  const tf=document.getElementById('evTypeFilter').value;
  const q=(document.getElementById('evListQ').value||'').trim().toLowerCase();
  const mode=document.getElementById('evFilter').value;
  const origId=Number(document.getElementById('evOrigId').value||0);
  const now=Date.now();
  const filtered=sortTableRows('events', list.filter(e=>{
    if(tf!=='all' && Number(e.EventType)!==Number(tf)) return false;
    const exp=e.EndDate&&Number(e.EndDate)<now;
    const isAct=e.IsActive&&!exp;
    if(mode==='active'&&!isAct) return false;
    if(mode==='off'&&isAct) return false;
    const t=eventTitleText(e).toLowerCase(), tl=eventTypeLabel(e.EventType).toLowerCase();
    return !q||String(e.Id).includes(q)||String(e.EventId).includes(q)||t.includes(q)||tl.includes(q);
  }), {
    category:e=>eventTypeLabel(e.EventType),
    name:e=>eventTitleText(e),
    id:e=>Number(e.Id||0),
  });
  updateSortHeaders('events');
  document.getElementById('eventListBody').innerHTML=filtered.map(e=>{
    const exp=e.EndDate&&Number(e.EndDate)<now;
    const st=!e.IsActive?`<span class="badge off">${escHtml(T('停用','Off'))}</span>`:(exp?`<span class="badge warn">${escHtml(T('过期','Expired'))}</span>`:`<span class="badge active">${escHtml(T('启用','Active'))}</span>`);
    const editingCls=(origId && origId===Number(e.Id))?'editing':'';
    return `<tr class="${editingCls}">
      <td><b>${e.Id}</b></td>
      <td><span class="badge">${escHtml(eventTypeLabel(e.EventType))}</span></td>
      <td class="muted">${e.EventId}${e.EventSubId?' ('+e.EventSubId+')':''}</td>
      <td>${eventTitle(e)}</td>
      <td class="muted">${fmtTime(e.EndDate)}</td>
      <td>${st}</td>
      <td class="act">
        <button class="sm primary" onclick="editEvent(${e.Id})">${escHtml(T('编辑','Edit'))}</button>
        <button class="sm" onclick="toggleEvent(${e.Id},${!e.IsActive})">${e.IsActive?escHtml(T('停用','Disable')):escHtml(T('启用','Enable'))}</button>
        <button class="sm" onclick="extendEvent(${e.Id},30)">${escHtml(T('+30天','+30d'))}</button>
        <button class="sm danger" onclick="deleteEvent(${e.Id})">${escHtml(T('删','Del'))}</button>
      </td>
    </tr>`;
  }).join('')||`<tr><td colspan="7" class="muted">${escHtml(T('无匹配活动排期','No matching event schedules'))}</td></tr>`;
}

function renderEventDefs(){
  const tf=document.getElementById('evDefTypeFilter').value;
  const q=(document.getElementById('eq').value||'').trim().toLowerCase();
  const list=sortTableRows('event_defs', EVENT_DEFS.filter(d=>{
    if(tf!=='all' && Number(d.EventType)!==Number(tf)) return false;
    return !q||String(d.EventId).includes(q)||(d.Title||'').toLowerCase().includes(q)||(d.TypeLabel||'').toLowerCase().includes(q)||trEvType(d.TypeLabel||'').toLowerCase().includes(q);
  }), {
    category:d=>trEvType(d.TypeLabel||''),
    name:d=>String(d.Title||''),
    id:d=>Number(d.EventId||0),
  });
  updateSortHeaders('event_defs');
  document.getElementById('eventDefsBody').innerHTML=list.map(d=>`<tr>
    <td><span class="badge">${escHtml(trEvType(d.TypeLabel))}</span></td>
    <td><b>${d.EventId}</b></td>
    <td>${escHtml(d.Title)}${d.Extra?`<div class="sub">${escHtml(d.Extra)}</div>`:''}</td>
    <td class="act">
      <button class="sm" onclick="fillEventFromDef(${d.EventType},${d.EventId})">${escHtml(T('填入','Fill'))}</button>
      <button class="sm primary" onclick="quickAddDefEvent(${d.EventType},${d.EventId})">${escHtml(T('上架','Publish'))}</button>
    </td>
  </tr>`).join('')||`<tr><td colspan="4" class="muted">${escHtml(T('无匹配活动定义','No matching definitions'))}</td></tr>`;
}

function renderEventFormHeader(){
  const tEl=document.getElementById('evFormTitle'), eEl=document.getElementById('evFormEditing');
  if(!tEl || !eEl) return;
  if(EV_FORM_STATE.kind==='edit'){
    tEl.textContent=T(`编辑活动排期 Id=${EV_FORM_STATE.id}`,`Edit Event Schedule Id=${EV_FORM_STATE.id}`);
    eEl.textContent=EV_FORM_STATE.text||'';
  }else if(EV_FORM_STATE.kind==='fill'){
    tEl.textContent=T('新建活动排期（Id 留空将自动顺号分配）','New Event Schedule (auto-assign Id if blank)');
    eEl.textContent=T(`已填入 ${eventTypeLabel(EV_FORM_STATE.et)} #${EV_FORM_STATE.eid}，点击「保存活动排期」即上架`,`Loaded ${eventTypeLabel(EV_FORM_STATE.et)} #${EV_FORM_STATE.eid} — click Save Event`);
  }else{
    tEl.textContent=T('新建活动排期（Id 留空将自动顺号分配）','New Event Schedule (auto-assign Id if blank)');
    eEl.textContent='';
  }
}
function presetEvRange(days){
  const now=Date.now();
  document.getElementById('evStartDt').value=toLocalInput(now);
  document.getElementById('evEndDt').value=toLocalInput(now+days*86400000);
}
function openNewEventForm(){
  document.getElementById('evOrigId').value='';
  document.getElementById('evId').value='';
  document.getElementById('evType').value=EVENT_TYPES.some(m=>m.type===4)?'4':'0';
  document.getElementById('evEventId').value='';
  document.getElementById('evSubId').value='0';
  document.getElementById('evActive').checked=true;
  presetEvRange(30);
  EV_FORM_STATE={kind:'new',id:0,text:''};
  renderEventFormHeader();
  document.getElementById('foldEvForm').open=true;
  renderEvents();
}
function fillEventFromDef(et, eid){
  openNewEventForm();
  document.getElementById('evType').value=String(et);
  document.getElementById('evEventId').value=String(eid);
  EV_FORM_STATE={kind:'fill',et,eid,text:''};
  renderEventFormHeader();
}
function editEvent(id){
  const cur=((OPS_CFG.events||{}).schedules||[]).find(x=>Number(x.Id)===Number(id));
  if(!cur) return;
  document.getElementById('evOrigId').value=String(cur.Id);
  document.getElementById('evId').value=String(cur.Id);
  document.getElementById('evType').value=String(cur.EventType);
  document.getElementById('evEventId').value=String(cur.EventId);
  document.getElementById('evSubId').value=String(cur.EventSubId||0);
  document.getElementById('evActive').checked=!!cur.IsActive;
  document.getElementById('evStartDt').value=toLocalInput(cur.StartDate||Date.now());
  document.getElementById('evEndDt').value=toLocalInput(cur.EndDate||(Date.now()+30*86400000));
  EV_FORM_STATE={kind:'edit',id:cur.Id,text:eventTitleText(cur)};
  renderEventFormHeader();
  document.getElementById('foldEvForm').open=true;
  renderEvents();
}
async function saveEventForm(){
  const orig_id=parseInt(document.getElementById('evOrigId').value||'0')||0;
  const id=parseInt(document.getElementById('evId').value||'0')||0;
  const et=parseInt(document.getElementById('evType').value||'0')||0;
  const evId=parseInt(document.getElementById('evEventId').value||'0')||0;
  const subId=parseInt(document.getElementById('evSubId').value||'0')||0;
  const start=fromLocalInput(document.getElementById('evStartDt').value)||Date.now();
  const end=fromLocalInput(document.getElementById('evEndDt').value)||(start+30*86400000);
  const active=document.getElementById('evActive').checked;
  if(!evId){toast(T('请填写 EventId','Enter EventId'),true);return;}
  const r=await jpost('/admin/ops/events/upsert',{
    orig_id, Id:id, EventType:et, EventId:evId, EventSubId:subId, StartDate:start, EndDate:end, IsActive:active,
  });
  if(r.ok){
    toast(orig_id?T(`已更新活动 Id=${r.event.Id}`,`Updated event Id=${r.event.Id}`):T(`已新建上架活动 Id=${r.event.Id}`,`Created event Id=${r.event.Id}`));
    openNewEventForm();
    document.getElementById('foldEvForm').open=false;
    await loadOps();
  }else toast(r.error||T('保存失败','Save failed'),true);
}
async function quickAddDefEvent(et, eid){
  const r=await jpost('/admin/ops/events/upsert',{Id:0, EventType:et, EventId:eid, EventSubId:0, duration_days:30, IsActive:true});
  toast(r.ok?T(`已上架 ${eventTypeLabel(et)} #${eid} -> 排期Id=${r.event.Id}`,`Published ${eventTypeLabel(et)} #${eid} -> Sched Id=${r.event.Id}`):(r.error||T('上架失败','Publish failed')), !r.ok);
  await loadOps();
}
async function toggleEvent(id,active){
  const cur=((OPS_CFG.events||{}).schedules||[]).find(x=>Number(x.Id)===Number(id))||{Id:id};
  const r=await jpost('/admin/ops/events/upsert',{...cur,IsActive:active});
  toast(r.ok?T(`活动 ${id} 已${active?'启用':'停用'}`,`Event ${id} ${active?'enabled':'disabled'}`):(r.error||T('失败','Failed')), !r.ok);
  await loadOps();
}
async function extendEvent(id,days){
  const cur=((OPS_CFG.events||{}).schedules||[]).find(x=>Number(x.Id)===Number(id))||{Id:id};
  const now=Date.now();
  const r=await jpost('/admin/ops/events/upsert',{...cur,StartDate:now,EndDate:now+days*86400000,IsActive:true});
  toast(r.ok?T(`活动 ${id} 已延期 ${days} 天`,`Event ${id} extended +${days}d`):(r.error||T('失败','Failed')), !r.ok);
  await loadOps();
}
async function deleteEvent(id){
  const r=await jpost('/admin/ops/events/delete',{Id:id});
  toast(r.ok?T(`活动 ${id} 已删除`,`Event ${id} deleted`):(r.error||T('失败','Failed')), !r.ok);
  if(Number(document.getElementById('evOrigId').value||0)===Number(id)) openNewEventForm();
  await loadOps();
}

/* ------------------ 赛季大活动中心 EventHub ------------------ */
function renderHubs(){
  const list=(OPS_CFG.events||{}).hubs||[];
  const q=(document.getElementById('hubListQ').value||'').trim().toLowerCase();
  const origUid=Number(document.getElementById('hubOrigUid').value||0);
  const now=Date.now();
  const filtered=sortTableRows('hubs', list.filter(h=>{
    const t=hubTitleText(h.HubId).toLowerCase();
    return !q||String(h.Uid).includes(q)||String(h.HubId).includes(q)||t.includes(q);
  }), {
    category:h=>(!h.IsActive?T('停用','Off'):((h.EndTime&&Number(h.EndTime)<now)?T('过期','Expired'):T('生效','Active'))),
    name:h=>hubTitleText(h.HubId),
    id:h=>Number(h.Uid||0),
  });
  updateSortHeaders('hubs');
  document.getElementById('hubListBody').innerHTML=filtered.map(h=>{
    const exp=h.EndTime&&Number(h.EndTime)<now;
    const st=!h.IsActive?`<span class="badge off">${escHtml(T('停用','Off'))}</span>`:(exp?`<span class="badge warn">${escHtml(T('过期','Expired'))}</span>`:`<span class="badge active">${escHtml(T('生效','Active'))}</span>`);
    const cls=(origUid && origUid===Number(h.Uid))?'editing':'';
    return `<tr class="${cls}">
      <td><b>${h.Uid}</b></td>
      <td>${h.HubId}</td>
      <td>${hubTitle(h.HubId)}</td>
      <td class="muted">${fmtTime(h.EndTime)}</td>
      <td class="num">${(h.SettingInfo||[]).length}</td>
      <td>${st}</td>
      <td class="act">
        <button class="sm primary" onclick="editHub(${h.Uid})">${escHtml(T('编辑','Edit'))}</button>
        <button class="sm" onclick="toggleHub(${h.Uid},${!h.IsActive})">${h.IsActive?escHtml(T('停用','Disable')):escHtml(T('启用','Enable'))}</button>
        <button class="sm" onclick="extendHub(${h.Uid},30)">${escHtml(T('+30天','+30d'))}</button>
        <button class="sm danger" onclick="deleteHub(${h.Uid})">${escHtml(T('删','Del'))}</button>
      </td>
    </tr>`;
  }).join('')||`<tr><td colspan="7" class="muted">${escHtml(T('暂无大活动中心排期','No EventHub schedules'))}</td></tr>`;
}
function renderHubCatalog(){
  const q=(document.getElementById('hq').value||'').trim().toLowerCase();
  const list=sortTableRows('hub_catalog', HUB_CAT.filter(h=>{
    const slotTxt=(h.Slots||[]).map(s=>s.Name||'').join(' ').toLowerCase();
    return !q||String(h.HubId).includes(q)||(h.Title||'').toLowerCase().includes(q)||slotTxt.includes(q);
  }), {
    category:h=>h.PackId?`Pack ${h.PackId}`:'-',
    name:h=>String(h.Title||''),
    id:h=>Number(h.HubId||0),
  });
  updateSortHeaders('hub_catalog');
  document.getElementById('hubCatalogBody').innerHTML=list.map(h=>{
    const slotPreview=(h.Slots||[]).slice(0,4).map(s=>s.Name||`T${s.HubContentType}`).join(' / ');
    return `<tr>
      <td><b>${h.HubId}</b></td>
      <td>${escHtml(h.Title)}<div class="sub">${escHtml(slotPreview)}${(h.Slots||[]).length>4?' ...':''}</div></td>
      <td class="muted">${h.PackId||'-'}</td>
      <td class="act">
        <button class="sm" onclick="fillHubFromCat(${h.HubId})">${escHtml(T('填入','Fill'))}</button>
        <button class="sm primary" onclick="quickAddHub(${h.HubId})">${escHtml(T('上架','Publish'))}</button>
      </td>
    </tr>`;
  }).join('')||`<tr><td colspan="4" class="muted">${escHtml(T('无匹配 Hub','No matching hubs'))}</td></tr>`;
}
function renderHubFormHeader(){
  const tEl=document.getElementById('hubFormTitle'), eEl=document.getElementById('hubFormEditing');
  if(!tEl || !eEl) return;
  if(HUB_FORM_STATE.kind==='edit'){
    tEl.textContent=T(`编辑 EventHub Uid=${HUB_FORM_STATE.id}`,`Edit EventHub Uid=${HUB_FORM_STATE.id}`);
    eEl.textContent=HUB_FORM_STATE.text||'';
  }else if(HUB_FORM_STATE.kind==='fill'){
    tEl.textContent=T('新建 EventHub 排期（Uid 留空将自动分配）','New EventHub Schedule (auto-assign Uid if blank)');
    eEl.textContent=T(`已填入 HubId=${HUB_FORM_STATE.id} (${hubTitleText(HUB_FORM_STATE.id)})`,`Loaded HubId=${HUB_FORM_STATE.id} (${hubTitleText(HUB_FORM_STATE.id)})`);
  }else{
    tEl.textContent=T('新建 EventHub 排期（Uid 留空将自动分配）','New EventHub Schedule (auto-assign Uid if blank)');
    eEl.textContent='';
  }
}
function presetHubRange(days){
  const now=Date.now(), end=now+days*86400000;
  document.getElementById('hubStartDt').value=toLocalInput(now);
  document.getElementById('hubPlayEndDt').value=toLocalInput(end);
  document.getElementById('hubEndDt').value=toLocalInput(end);
}
function openNewHubForm(){
  document.getElementById('hubOrigUid').value='';
  document.getElementById('hubUid').value='';
  document.getElementById('hubId').value='';
  document.getElementById('hubActive').checked=true;
  document.getElementById('hubSettings').value='[]';
  presetHubRange(30);
  HUB_FORM_STATE={kind:'new',id:0,text:''};
  renderHubFormHeader();
  document.getElementById('foldHubForm').open=true;
  renderHubs();
}
function fillHubFromCat(hid){
  openNewHubForm();
  document.getElementById('hubId').value=String(hid);
  const meta=HUB_CAT_MAP.get(Number(hid));
  if(meta && (meta.Slots||[]).length){
    const s=meta.Slots.map(x=>({Slot:x.Slot,HubContentType:x.HubContentType,EventUid:[]}));
    document.getElementById('hubSettings').value=JSON.stringify(s);
  }
  HUB_FORM_STATE={kind:'fill',id:hid,text:''};
  renderHubFormHeader();
}
function editHub(uid){
  const cur=((OPS_CFG.events||{}).hubs||[]).find(x=>Number(x.Uid)===Number(uid));
  if(!cur) return;
  document.getElementById('hubOrigUid').value=String(cur.Uid);
  document.getElementById('hubUid').value=String(cur.Uid);
  document.getElementById('hubId').value=String(cur.HubId);
  document.getElementById('hubStartDt').value=toLocalInput(cur.StartTime||Date.now());
  document.getElementById('hubPlayEndDt').value=toLocalInput(cur.PlayEndTime||cur.EndTime||Date.now());
  document.getElementById('hubEndDt').value=toLocalInput(cur.EndTime||Date.now());
  document.getElementById('hubActive').checked=!!cur.IsActive;
  document.getElementById('hubSettings').value=JSON.stringify(cur.SettingInfo||[]);
  HUB_FORM_STATE={kind:'edit',id:cur.Uid,text:hubTitleText(cur.HubId)};
  renderHubFormHeader();
  document.getElementById('foldHubForm').open=true;
  renderHubs();
}
async function saveHubForm(){
  const orig_uid=parseInt(document.getElementById('hubOrigUid').value||'0')||0;
  const uid=parseInt(document.getElementById('hubUid').value||'0')||0;
  const hid=parseInt(document.getElementById('hubId').value||'0')||0;
  if(!hid){toast(T('请填写 HubId','Enter HubId'),true);return;}
  let settings=[];
  try{
    settings=JSON.parse(document.getElementById('hubSettings').value||'[]');
    if(!Array.isArray(settings)) throw new Error(T('SettingInfo 必须是 JSON 数组','SettingInfo must be a JSON array'));
  }catch(e){toast(T('SettingInfo JSON 格式错误: ','Invalid SettingInfo JSON: ')+e.message,true);return;}
  const start=fromLocalInput(document.getElementById('hubStartDt').value)||Date.now();
  const end=fromLocalInput(document.getElementById('hubEndDt').value)||(start+30*86400000);
  const playEnd=fromLocalInput(document.getElementById('hubPlayEndDt').value)||end;
  const r=await jpost('/admin/ops/events/hub/upsert',{
    orig_uid, Uid:uid, HubId:hid, StartTime:start, PlayEndTime:playEnd, EndTime:end,
    IsActive:document.getElementById('hubActive').checked, SettingInfo:settings,
  });
  if(r.ok){
    toast(T(`已保存 EventHub Uid=${r.hub.Uid} (HubId=${r.hub.HubId})`,`Saved EventHub Uid=${r.hub.Uid} (HubId=${r.hub.HubId})`));
    openNewHubForm();
    document.getElementById('foldHubForm').open=false;
    await loadOps();
  }else toast(r.error||T('保存失败','Save failed'),true);
}
async function quickAddHub(hid){
  const meta=HUB_CAT_MAP.get(Number(hid));
  const settings=(meta&&meta.Slots)?meta.Slots.map(x=>({Slot:x.Slot,HubContentType:x.HubContentType,EventUid:[]})):[];
  const r=await jpost('/admin/ops/events/hub/upsert',{Uid:0, HubId:hid, duration_days:30, IsActive:true, SettingInfo:settings});
  toast(r.ok?T(`已上架 EventHub #${hid} -> Uid=${r.hub.Uid}`,`Published EventHub #${hid} -> Uid=${r.hub.Uid}`):(r.error||T('失败','Failed')), !r.ok);
  await loadOps();
}
async function toggleHub(uid,active){
  const cur=((OPS_CFG.events||{}).hubs||[]).find(x=>Number(x.Uid)===Number(uid));
  if(!cur) return;
  const r=await jpost('/admin/ops/events/hub/upsert',{...cur,IsActive:active});
  toast(r.ok?T(`Hub Uid=${uid} 已${active?'启用':'停用'}`,`Hub Uid=${uid} ${active?'enabled':'disabled'}`):(r.error||T('失败','Failed')), !r.ok);
  await loadOps();
}
async function extendHub(uid,days){
  const cur=((OPS_CFG.events||{}).hubs||[]).find(x=>Number(x.Uid)===Number(uid));
  if(!cur) return;
  const now=Date.now(), end=now+days*86400000;
  const r=await jpost('/admin/ops/events/hub/upsert',{...cur,StartTime:now,PlayEndTime:end,EndTime:end,IsActive:true});
  toast(r.ok?T(`Hub Uid=${uid} 已延期 ${days} 天`,`Hub Uid=${uid} extended +${days}d`):(r.error||T('失败','Failed')), !r.ok);
  await loadOps();
}
async function deleteHub(uid){
  const r=await jpost('/admin/ops/events/hub/delete',{Uid:uid});
  toast(r.ok?T(`Hub Uid=${uid} 已删除`,`Hub Uid=${uid} deleted`):(r.error||T('失败','Failed')), !r.ok);
  await loadOps();
}

/* ------------------ 通行证、公告与全局开关 ------------------ */
function renderPassCatalog(){
  const q=(document.getElementById('pq').value||'').trim().toLowerCase();
  const onlyAct=document.getElementById('passOnlyActive').checked;
  const active=new Set(((OPS_CFG.passes||{}).active_ids||[]).map(Number));
  const list=sortTableRows('passes', PASS_CAT.filter(p=>{
    if(onlyAct && !active.has(Number(p.Id))) return false;
    return !q||String(p.Id).includes(q)||(p.Title||'').toLowerCase().includes(q);
  }), {
    category:p=>String(p.PassType??''),
    name:p=>String(p.Title||''),
    id:p=>Number(p.Id||0),
  });
  updateSortHeaders('passes');
  document.getElementById('passCatalogBody').innerHTML=list.map(p=>`<tr>
    <td><input type="checkbox" class="pass-chk" value="${p.Id}" ${active.has(Number(p.Id))?'checked':''}></td>
    <td><b>${p.Id}</b></td>
    <td>${escHtml(p.Title)}</td>
    <td class="muted">${p.PassType}</td>
  </tr>`).join('')||`<tr><td colspan="4" class="muted">${escHtml(T('无匹配通行证','No matching passes'))}</td></tr>`;
}
async function savePassConfig(){
  const existing=new Set(((OPS_CFG.passes||{}).active_ids||[]).map(Number));
  document.querySelectorAll('.pass-chk').forEach(el=>{
    const id=Number(el.value);
    if(el.checked) existing.add(id); else existing.delete(id);
  });
  const r=await jpost('/admin/ops/passes/save',{
    active_ids:Array.from(existing).sort((a,b)=>a-b),
    free_premium:document.getElementById('opPassFree').checked,
  });
  toast(r.ok?T('通行证配置已保存','Pass config saved'):(r.error||T('失败','Failed')), !r.ok);
  await loadOps();
}
function renderNotices(){
  const list=sortTableRows('notices', (OPS_CFG.notices||{}).items||[], {
    category:n=>n.IsPin?T('置顶','Pinned'):T('普通','Normal'),
    name:n=>String(n.Title||''),
    id:n=>Number(n.Id||0),
  });
  updateSortHeaders('notices');
  document.getElementById('noticeListBody').innerHTML=list.map(n=>`<tr>
    <td><b>#${n.Id}</b></td>
    <td>${escHtml(n.Title)}</td>
    <td>${n.IsPin?`<span class="badge active">${escHtml(T('置顶','Pinned'))}</span>`:'-'}</td>
    <td class="act"><button class="sm danger" onclick="deleteNotice(${n.Id})">${escHtml(T('删除','Delete'))}</button></td>
  </tr>`).join('')||`<tr><td colspan="4" class="muted">${escHtml(T('暂无自定义公告条目','No custom notices'))}</td></tr>`;
}
async function saveNoticeMode(){
  const mode=document.getElementById('opNoticeMode').value;
  const r=await jpost('/admin/ops/notices/mode',{mode});
  toast(r.ok?T(`公告模式已切为 ${mode}`,`Notice mode set to ${mode}`):(r.error||T('失败','Failed')), !r.ok);
  await loadOps();
}
async function addNotice(){
  const title=(document.getElementById('nTitle').value||'').trim(), body=(document.getElementById('nBody').value||'').trim();
  if(!title){toast(T('请输入公告标题','Enter a notice title'),true);return;}
  const r=await jpost('/admin/ops/notices/upsert',{Title:title,Contents:body,IsPin:document.getElementById('nPin').checked});
  if(r.ok){document.getElementById('nTitle').value='';document.getElementById('nBody').value='';}
  toast(r.ok?T('已新增公告（需将公告模式设为 custom 才会下发）','Notice added (switch mode to custom to serve)'):(r.error||T('失败','Failed')), !r.ok);
  await loadOps();
}
async function deleteNotice(id){
  const r=await jpost('/admin/ops/notices/delete',{Id:id});
  toast(r.ok?T(`已删除公告 #${id}`,`Deleted notice #${id}`):(r.error||T('失败','Failed')), !r.ok);
  await loadOps();
}
async function saveOverrides(){
  const u=document.getElementById('opUnlockAll').value;
  const r=await jpost('/admin/ops/overrides',{unlock_all:u==='default'?null:(u==='true'), shop_free:document.getElementById('opShopFree').checked});
  toast(r.ok?T('全局覆盖开关已保存','Global overrides saved'):(r.error||T('失败','Failed')), !r.ok);
  await loadOps();
}
async function quickSaveOverrides(){
  const u=document.getElementById('ovUnlockAll').value;
  const r=await jpost('/admin/ops/overrides',{unlock_all:u==='default'?null:(u==='true'), shop_free:document.getElementById('ovShopFree').checked});
  toast(r.ok?T('全局覆盖开关已保存','Global overrides saved'):(r.error||T('失败','Failed')), !r.ok);
  await loadOps();
}

/* ------------------ 满练度工坊 ------------------ */
function resetProgressionTarget(){
  // 账号切换、切档及重置时让旧 GET/POST 全部失效，包括 A → B → A。
  ++progEpoch;
  ++progRequest;
  progSaving=progLoading=false;
  progTarget=TARGET_USER_ID;
  progLastAccount=0;
  PROG_STATUS=null;
  PROG_LAST_REPORT=null;
  PROG_LAST_RUN_LABELS=null;
  PROG_LAST_ERR='';
  document.getElementById('progLastResult').textContent=T('尚未执行。执行结果与基线快照 ID 将显示在此。','Not run yet. Results and baseline snapshot ID will appear here.');
  document.getElementById('progModules').reset();
  document.getElementById('progAutoBackup').checked=true;
  renderProgression();
}
function showProgWarnings(warnings=[]){
  const locked=PROG_STATUS?.unlocks?.force_locked_tickets||[];
  const messages=warnings.slice();
  if(locked.length && !messages.some(w=>String(w).includes('force_lock_tickets'))){
    messages.push(T(
      `全局强锁 force_lock_tickets：${locked.join('、')}。发放票据后仍可能无法进入，请检查「功能开放」策略。`,
      `Global force_lock_tickets: ${locked.join(', ')}. Access may stay blocked even after granting tickets; check Feature Unlocks policy.`
    ));
  }
  const bar=document.getElementById('progWarnings');
  bar.textContent=messages.join('\n');
  bar.hidden=!messages.length;
}
function renderProgression(){
  const s=PROG_STATUS;
  const slot=SUMMARY.slot||{};
  const user=USERS_LIST.find(u=>String(u.id)===TARGET_USER_ID);
  const target=document.getElementById('progTargetHint');
  const match=s && progTarget===TARGET_USER_ID && Number(slot.id)===Number(s.account_id);
  target.textContent=!s?T('正在确认目标存档…','Checking target save…'):!match?T('目标存档变更中，请刷新','Target save changed — please refresh'):
    `${user?.username||T('玩家 ','Player ')+TARGET_USER_ID} · #${slot.slot_no||slot.id} ${slot.slot_name||''} · ${T('存档 ID','Save ID')} ${s.account_id}`;
  document.querySelectorAll('[data-prog-run]').forEach(el=>el.disabled=!match||progSaving||progLoading);
  document.getElementById('progRefresh').disabled=progSaving;
  document.getElementById('navCntProg').textContent=s?`${s.roster.chars.cur}/${s.roster.chars.total}`:'-';
  showProgWarnings();
  if(PROG_LAST_REPORT){
    document.getElementById('progLastResult').textContent=[progressionReport(PROG_LAST_REPORT),...(PROG_LAST_REPORT.warnings||[])].join('\n');
  }else if(PROG_LAST_ERR){
    document.getElementById('progLastResult').textContent=T('未能确认执行结果：','Could not confirm result: ')+PROG_LAST_ERR;
  }else if(PROG_LAST_RUN_LABELS){
    document.getElementById('progLastResult').textContent=T(`执行中：${PROG_LAST_RUN_LABELS.join('、')}…`,`Running: ${PROG_LAST_RUN_LABELS.join(', ')}…`);
  }else{
    document.getElementById('progLastResult').textContent=T('尚未执行。执行结果与基线快照 ID 将显示在此。','Not run yet. Results and baseline snapshot ID will appear here.');
  }
  const ratio=x=>`${x.cur}/${x.total}`;
  function card(key,label,metric,text){
    const box=document.querySelector(`[data-prog="${key}"]`);
    const badge=box.querySelector('[data-prog-badge]');
    badge.textContent=`${label} ${ratio(metric)}`;
    badge.classList.toggle('active',metric.total>0 && metric.cur>=metric.total);
    box.querySelector('.prog-stats').textContent=text;
  }
  if(!s){
    document.querySelectorAll('[data-prog-badge]').forEach(b=>{b.textContent='—';b.classList.remove('active')});
    document.querySelectorAll('.prog-stats').forEach(el=>el.textContent='');
    document.querySelectorAll('[data-prog-total]').forEach(el=>el.textContent='—');
    return;
  }
  const {roster:r,currencies:c,items:i,equips:e,pictorial:p,cosmetics:o,unlocks:u}=s;
  const totals={
    chars:r.chars?.total,
    costumes:r.costumes?.total,
    potential:r.potential?.total,
    prestige_skins:r.prestige_skins?.total,
    exclusive_equips:r.exclusive_equips?.total,
    currencies_total:Object.keys(c||{}).length,
    items_core:i.core?.total,
    items_food:i.food?.total,
    items_patterns:i.patterns?.total,
    equips_exclusive:e.exclusive?.total,
    equips_regular_ur4:e.regular_ur4?.total,
    equips_regular_ur3:e.regular_ur3?.total,
    pictorial_core:p.core?.total,
    pictorial_fishing:p.fishing?.total,
    pictorial_life:p.life?.total,
    cos_titles:o.titles?.total,
    cos_lobby:o.lobby?.total,
    cos_myroom:o.myroom?.total,
    cos_trophies:o.trophies?.total,
    cos_avatar:o.avatar?.total,
    cos_idcards:o.idcards?.total,
    unlock_tickets:u.tickets?.total,
    unlock_packs:u.packs?.total,
    unlock_dating:u.dating?.total,
    unlock_fishing_max:u.fishing_max_level,
    unlock_chunks:u.chunks?.total,
    unlock_artifacts:u.artifacts?.total,
    unlock_tutorials:u.tutorials?.total,
  };
  document.querySelectorAll('[data-prog-total]').forEach(el=>{
    const v=totals[el.dataset.progTotal];
    el.textContent=(v===undefined||v===null)?'—':String(v);
  });
  card('roster',T('角色','Chars'),r.chars,T(`服装 ${ratio(r.costumes)} · 至臻 ${ratio(r.prestige_skins)} · 专属 ${ratio(r.exclusive_equips)}`,`Costumes ${ratio(r.costumes)} · Prestige ${ratio(r.prestige_skins)} · Excl. ${ratio(r.exclusive_equips)}`));
  const amounts=Object.values(c), num=v=>Number(v||0).toLocaleString(BD2_I18N.uiLocale());
  card('currencies',T('有余额','Funded'),{cur:amounts.filter(v=>v>0).length,total:amounts.length},
    T(`金币 ${num(c.gold)} · 免费钻 ${num(c.free_jewelry)} · 付费钻 ${num(c.jewelry)} · 里程 ${num(c.mileage)} · 生活币 ${num(c.life_coin)} · 魔力水晶 ${num(c.mana_crystal)}`,`Gold ${num(c.gold)} · Free Dia ${num(c.free_jewelry)} · Paid Dia ${num(c.jewelry)} · Mileage ${num(c.mileage)} · Life ${num(c.life_coin)} · Mana ${num(c.mana_crystal)}`));
  card('items',T('核心','Core'),i.core,T(`料理与食谱 ${ratio(i.food)} · 图样 ${ratio(i.patterns)}`,`Food/Recipes ${ratio(i.food)} · Patterns ${ratio(i.patterns)}`));
  card('equips',T('普通 UR IV','Reg. UR IV'),e.regular_ur4,T(`专属 UR IV ${ratio(e.exclusive)} · 活动 UR III ${ratio(e.regular_ur3)}`,`Excl. UR IV ${ratio(e.exclusive)} · Event UR III ${ratio(e.regular_ur3)}`));
  card('pictorial',T('核心','Core'),p.core,T(`Buff ${p.buff_count} 项 · 钓鱼 ${ratio(p.fishing)} · 生活 ${ratio(p.life)}`,`Buffs ${p.buff_count} · Fishing ${ratio(p.fishing)} · Life ${ratio(p.life)}`));
  card('cosmetics',T('称号','Titles'),o.titles,T(`大厅 ${ratio(o.lobby)} · 家具 ${ratio(o.myroom)} · 奖杯 ${ratio(o.trophies)} · 形象 ${ratio(o.avatar)} · 名片 ${ratio(o.idcards)}`,`Lobby ${ratio(o.lobby)} · Furniture ${ratio(o.myroom)} · Trophies ${ratio(o.trophies)} · Avatar ${ratio(o.avatar)} · ID Cards ${ratio(o.idcards)}`));
  card('unlocks',T('门禁','Gates'),u.tickets,T(`生效 ${ratio(u.effective_tickets)} · 票据 ${ratio(u.ticket_ids)} · 卡带 ${ratio(u.packs)} · 账号 Lv.${u.account_level} · 餐厅 Lv.${u.cafeteria_level} · 约会 ${ratio(u.dating)} · 钓鱼 Lv.${u.fishing_level} · 区块 ${ratio(u.chunks)} · 神器 ${ratio(u.artifacts)} · 引导 ${ratio(u.tutorials)}`,`Active ${ratio(u.effective_tickets)} · Tickets ${ratio(u.ticket_ids)} · Packs ${ratio(u.packs)} · Acct Lv.${u.account_level} · Diner Lv.${u.cafeteria_level} · Dating ${ratio(u.dating)} · Fish Lv.${u.fishing_level} · Chunks ${ratio(u.chunks)} · Artifacts ${ratio(u.artifacts)} · Tutorials ${ratio(u.tutorials)}`));
}
async function loadProgression(){
  if(CURRENT_USER?.role!=='admin') return;
  if(progTarget!==TARGET_USER_ID) resetProgressionTarget();
  if(progSaving) return;
  progLoading=true;
  const request=++progRequest, uid=TARGET_USER_ID;
  const current=()=>uid===TARGET_USER_ID && request===progRequest;
  document.querySelectorAll('[data-prog-run]').forEach(el=>el.disabled=true);
  try{
    const r=await jget('/admin/progression/status', 15000);
    if(!current()) return;
    if(!r.ok || !r.account_id) throw new Error(r.error||T('无法读取进度','Failed to load progression'));
    if(progLastAccount && progLastAccount!==r.account_id) resetProgressionTarget();
    progLoading=false;
    progLastAccount=r.account_id;
    PROG_STATUS=r;
    renderProgression();
    if(Number(SUMMARY.slot?.id)!==Number(r.account_id)) await loadSummary();
  }catch(err){
    if(!current()) return;
    progLoading=false;
    PROG_STATUS=null;
    renderProgression();
    document.getElementById('progTargetHint').textContent=T('进度读取失败，请刷新','Load failed — please refresh');
    toast(T('工坊：','Workshop: ')+err.message,true);
  }
}
function collectProgressionOptions(mod){
  const options={};
  for(const el of document.querySelectorAll(`[data-prog="${mod}"] [name]`)){
    if(el.type==='checkbox') options[el.name]=el.checked;
    else if(el.name==='count' || el.name==='regular_ur4_copies'){
      if(!el.reportValidity()) return null;
      options[el.name]=Number(el.value);
    }else options[el.name]=el.value;
  }
  return options;
}
function selectDefaultProgressionPreset(){
  document.getElementById('progModules').reset();
  document.getElementById('progAutoBackup').checked=true;
  toast(T('已恢复默认实用项，未选外观收藏与副玩法直通','Default preset restored (cosmetics & side-mode skips unchecked)'));
}
function applySingleProgression(mod){
  const options=collectProgressionOptions(mod);
  if(options) return runProgression({[mod]:options},mod);
}
function applySelectedProgression(){
  const modules={};
  for(const el of document.querySelectorAll('[data-prog-module]:checked')){
    const mod=el.closest('[data-prog]').dataset.prog;
    const options=collectProgressionOptions(mod);
    if(!options) return;
    modules[mod]=options;
  }
  if(!Object.keys(modules).length) return toast(T('请至少勾选一个模块','Select at least one module'),true);
  return runProgression(modules);
}
function progressionReport(r){
  const names=isEn()?{
    chars:'Chars',costumes:'Costumes',prestige_skins:'Prestige added',changed:'Changed',total_after:'Total items',
    exclusive:'Exclusive UR IV',regular_ur4:'Regular UR IV',regular_ur3:'Event UR III',
    core_books:'Core books',fishing_collection:'Fishing book',life_collection:'Life book',
    titles:'Titles',lobby:'Lobbies',myroom:'Furniture',trophies:'Trophies',avatar:'Avatars',idcards:'ID Cards',
    tickets_refreshed:'Tickets refreshed',packs:'Packs',cafeteria:'Cafeteria',dating:'Fated Guests',
    dating_rewards:'Dating rewards',
    fishing_items:'Fishing gear',artifacts:'Artifacts',tutorials:'Tutorials'
  }:{
    chars:'角色',costumes:'服装',prestige_skins:'新增至臻',changed:'变更',total_after:'背包总项',
    exclusive:'专属 UR IV',regular_ur4:'普通 UR IV',regular_ur3:'活动 UR III',
    core_books:'核心图鉴',fishing_collection:'钓鱼图鉴',life_collection:'生活图鉴',
    titles:'称号',lobby:'大厅',myroom:'家具',trophies:'奖杯',avatar:'形象',idcards:'名片',
    tickets_refreshed:'刷新票据',packs:'卡带',cafeteria:'餐厅',dating:'有缘之客',
    dating_rewards:'约会/心契奖励',
    fishing_items:'钓具',artifacts:'神器',tutorials:'引导'
  };
  const lines=[];
  for(const [mod,result] of Object.entries(r.results)){
    const label=document.querySelector(`[data-prog="${mod}"] .card-title`).textContent.trim();
    let detail;
    if(mod==='currencies') detail=T(
      `${result.preset==='rich'?'奢华':'标准'}保底，金币 ${r.status.currencies.gold}，免费钻 ${r.status.currencies.free_jewelry}`,
      `${result.preset==='rich'?'Rich':'Standard'} floor, Gold ${r.status.currencies.gold}, Free Dia ${r.status.currencies.free_jewelry}`
    );
    else if(mod==='equips') detail=Object.entries(result).map(([key,x])=>T(`${names[key]||'装备'} 新增 ${x.created}、强化 ${x.upgraded}`,`${names[key]||'Gear'} +${x.created} new, ${x.upgraded} upgraded`)).join(T('；','; '));
    else detail=Object.entries(result).filter(([key])=>key!=='warnings').map(([key,v])=>{
      if(key==='exclusive_equips') return T(`专属新增 ${v.created}、强化 ${v.upgraded}`,`Excl. +${v.created} new, ${v.upgraded} upgraded`);
      return `${names[key]||key} ${typeof v==='boolean'?(v?T('已更新','updated'):T('无变化','unchanged')):v}`;
    }).join(' · ');
    lines.push(`${label}${T('：',': ')}${detail||T('已按选项处理','processed')}`);
  }
  return T(
    `${r.backup?.id?'基线快照 ID：'+r.backup.id:'未创建快照'} · 已完成 ${lines.length} 个模块，请重登或重启客户端\n${lines.join('\n')}`,
    `${r.backup?.id?'Snapshot ID: '+r.backup.id:'No snapshot'} · Applied ${lines.length} module(s); re-login or restart client\n${lines.join('\n')}`
  );
}
async function runProgression(modules,mod){
  if(CURRENT_USER?.role!=='admin' || progSaving || progLoading) return;
  const uid=TARGET_USER_ID, epoch=progEpoch, aid=PROG_STATUS?.account_id;
  const current=()=>uid===TARGET_USER_ID && epoch===progEpoch;
  if(!aid || uid!==progTarget || Number(SUMMARY.slot?.id)!==Number(aid)) return toast(T('请先刷新并确认目标存档','Refresh and confirm the target save first'),true);
  const auto_backup=document.getElementById('progAutoBackup').checked;
  const labels=Object.keys(modules).map(key=>document.querySelector(`[data-prog="${key}"] .card-title`).textContent.trim());
  const risks=[];
  if(modules.cosmetics?.idcards){
    const idcTotal=PROG_STATUS?.cosmetics?.idcards?.total;
    risks.push(idcTotal?T(`名片会添加最多 ${idcTotal} 项物品。`,`ID Cards may add up to ${idcTotal} items.`):T('名片会添加大量物品。','ID Cards will add many items.'));
  }
  if(modules.unlocks?.dating || modules.unlocks?.skip_tutorials) risks.push(T('约会直通或跳过引导可能跳过剧情。','Dating fast-track or skipping tutorials may skip story scenes.'));
  if(!auto_backup) risks.push(T('未开启自动备份。','Auto-backup is disabled.'));
  const target=document.getElementById('progTargetHint').textContent;
  if((!mod || risks.length) && !confirm([T(`确认对 ${target} 执行以下模块？`,`Apply the following module(s) to ${target}?`),labels.join(T('、',', ')),...risks,T('请先退出游戏。','Close the game first.')].join('\n'))) return;
  if(!current()) return;
  const payload=mod?{module:mod,options:modules[mod]}:{modules};
  const last=document.getElementById('progLastResult');
  ++progRequest;
  progSaving=true;
  PROG_LAST_REPORT=null;
  PROG_LAST_ERR='';
  PROG_LAST_RUN_LABELS=labels;
  renderProgression();
  last.textContent=T(`执行中：${labels.join('、')}…`,`Running: ${labels.join(', ')}…`);
  try{
    const r=await jpost('/admin/progression/apply',{...payload,auto_backup,expected_account_id:aid}, 60000);
    if(!current()) return;
    if(!r.ok) throw new Error(r.error||T('执行失败','Execution failed'));
    if(r.status?.account_id!==aid) throw new Error(T('目标存档已变更，请刷新确认','Target save changed; refresh to verify'));
    PROG_STATUS=r.status;
    PROG_LAST_REPORT=r;
    PROG_LAST_RUN_LABELS=null;
    if(r.summary){++summaryRequest;SUMMARY=r.summary;renderHeaderAndOverview()}
    last.textContent=[progressionReport(r),...(r.warnings||[])].join('\n');
    toast(T(`${labels.join('、')} 已完成，请重登或重启客户端`,`${labels.join(', ')} applied — re-login or restart client`));
  }catch(err){
    if(!current()) return;
    PROG_LAST_ERR=err.message;
    PROG_LAST_RUN_LABELS=null;
    last.textContent=T('未能确认执行结果：','Could not confirm result: ')+err.message;
    toast(last.textContent,true);
    return;
  }finally{
    if(current()){
      progSaving=false;
      renderProgression();
    }
  }
  if(current()){
    try{await refreshAll()}
    catch(err){if(current()) toast(T('执行已完成，刷新失败：','Applied, but refresh failed: ')+err.message,true)}
  }
}

/* ------------------ 功能开放节点控制 ------------------ */
async function loadUnlocks(){
  const r=await jget('/admin/ops/unlocks');
  if(!r||r.ok===false) return;
  UNLOCKS_DATA=r;
  renderUnlocks();
}
function setUnlockCat(cat,el){
  UNLOCK_CAT_FILTER=cat;
  document.querySelectorAll('#unlockCatChips .chip').forEach(c=>c.classList.remove('active'));
  if(el) el.classList.add('active');
  renderUnlocks();
}
function renderUnlocks(){
  if(!UNLOCKS_DATA) return;
  const cat=UNLOCKS_DATA.catalog||[];
  const cfg=UNLOCKS_DATA.config||{};
  const owned=UNLOCKS_DATA.owned_tickets||{};
  const effSet=new Set((UNLOCKS_DATA.effective_tickets||[]).map(Number));
  const openSet=new Set((cfg.force_open_tickets||[]).map(Number));
  const lockSet=new Set((cfg.force_lock_tickets||[]).map(Number));
  const allFeat=!!cfg.unlock_all_features;

  document.getElementById('opUnlockAllFeatures').checked=allFeat;
  const openNodeCnt=cat.filter(r=>effSet.has(Number(r.TicketId))).length;
  const unlockCatCntEl=document.getElementById('unlockCatCnt');
  if(unlockCatCntEl) unlockCatCntEl.textContent=String(cat.length);
  document.getElementById('navCntUnlocks').textContent=`${openNodeCnt}/${cat.length}`;
  document.getElementById('unlockStats').textContent=T(
    `生效节点 ${openNodeCnt}/${cat.length} · 全局强开 ${openSet.size} · 全局强锁 ${lockSet.size}`,
    `Active ${openNodeCnt}/${cat.length} · Force Open ${openSet.size} · Force Lock ${lockSet.size}`
  );

  const chips=document.querySelectorAll('#unlockCatChips .chip');
  if(chips.length===5){
    chips[0].textContent=T(`全部 (${cat.length})`,`All (${cat.length})`);
    chips[1].textContent=T(`核心功能 UI (${cat.filter(x=>x.Category==='core_ui').length})`,`Core UI (${cat.filter(x=>x.Category==='core_ui').length})`);
    chips[2].textContent=T(`内容包 Pack (${cat.filter(x=>x.Category==='pack').length})`,`Packs (${cat.filter(x=>x.Category==='pack').length})`);
    chips[3].textContent=T(`狩猎场 (${cat.filter(x=>x.Category==='hunting').length})`,`Hunting (${cat.filter(x=>x.Category==='hunting').length})`);
    chips[4].textContent=T(`月卡签到 (${cat.filter(x=>x.Category==='monthly').length})`,`Monthly (${cat.filter(x=>x.Category==='monthly').length})`);
  }

  const stF=document.getElementById('unlockStateFilter').value||'all';
  const q=(document.getElementById('uq').value||'').trim().toLowerCase();
  const list=sortTableRows('unlocks', cat.filter(r=>{
    if(UNLOCK_CAT_FILTER!=='all' && r.Category!==UNLOCK_CAT_FILTER) return false;
    const tid=Number(r.TicketId||0);
    const isEff=effSet.has(tid);
    const isOv=openSet.has(tid)||lockSet.has(tid);
    if(stF==='open' && !isEff) return false;
    if(stF==='locked' && isEff) return false;
    if(stF==='override' && !isOv) return false;
    if(!q) return true;
    return String(tid).includes(q)||String(r.Id).includes(q)||(r.Title||'').toLowerCase().includes(q)||(r.GroupLabel||'').toLowerCase().includes(q)||trUnlockGrp(r.GroupLabel||'').toLowerCase().includes(q)||(r.HelpText||'').toLowerCase().includes(q);
  }), {
    category:r=>trUnlockGrp(r.GroupLabel||''),
    name:r=>String(r.Title||''),
    id:r=>Number(r.TicketId||0),
  });
  updateSortHeaders('unlocks');

  document.getElementById('unlocksBody').innerHTML=list.map(r=>{
    const tid=Number(r.TicketId||0);
    const isOwned=Object.prototype.hasOwnProperty.call(owned, String(tid));
    const isGlobalOpen=openSet.has(tid)||(allFeat && !r.IsTimed);
    const isGlobalLock=lockSet.has(tid) && !openSet.has(tid) && !(allFeat && !r.IsTimed);
    const isEff=effSet.has(tid);
    const shared=r.SharedCount>1?` <span class="badge" title="${escHtml(r.SharedPreview)}">${escHtml(T(`共用×${r.SharedCount}`,`Shared×${r.SharedCount}`))}</span>`:'';
    const badges=[];
    if(isEff) badges.push(`<span class="badge active">${escHtml(T('已生效','Active'))}</span>`);
    else badges.push(`<span class="badge off">${escHtml(T('未解锁','Locked'))}</span>`);
    if(isOwned){
      const o=owned[String(tid)]||{};
      const expNote=(r.IsTimed && o.ExpiryTime)?(T(' · 止 ',' · exp ')+fmtTime(o.ExpiryTime)):'';
      badges.push(`<span class="badge owned">${escHtml(T('存档持有','Owned'))}${expHtml(expNote)}</span>`);
    }
    if(isGlobalOpen) badges.push(`<span class="badge warn">${escHtml(T('全局强开','Force Open'))}</span>`);
    if(isGlobalLock) badges.push(`<span class="badge off">${escHtml(T('全局强锁','Force Lock'))}</span>`);
    const qTitle=escJs(r.Title);
    const inOpen=openSet.has(tid), inLock=lockSet.has(tid);
    return `<tr>
      <td><span class="badge">${escHtml(trUnlockGrp(r.GroupLabel))}</span></td>
      <td><b>${escHtml(r.Title)}</b>${r.HelpText?`<div class="sub">${escHtml(r.HelpText)}</div>`:''}</td>
      <td><b>${tid}</b>${shared}</td>
      <td>${badges.join(' ')}</td>
      <td class="act">
        <button class="sm primary" onclick="unlockAccount(${tid},true,true,${qTitle})" title="${escHtml(T('发邮至邮箱，领取即时生效','Send via mail for instant unlock'))}">${escHtml(T('发邮解锁','Mail Unlock'))}</button>
        ${isOwned
          ?`<button class="sm" onclick="unlockAccount(${tid},false,false,${qTitle})">${escHtml(T('移除券','Remove'))}</button>`
          :`<button class="sm" onclick="unlockAccount(${tid},true,false,${qTitle})">${escHtml(T('直写','Write'))}</button>`}
        <button class="sm ${inOpen?'primary':''}" onclick="toggleGlobalUnlock('open',${tid})">${inOpen?escHtml(T('撤强开','Unforce')):escHtml(T('强开','Open'))}</button>
        <button class="sm ${inLock?'danger':''}" onclick="toggleGlobalUnlock('lock',${tid})">${inLock?escHtml(T('撤强锁','Unlock')):escHtml(T('强锁','Lock'))}</button>
      </td>
    </tr>`;
  }).join('')||`<tr><td colspan="5" class="muted">${escHtml(T('无匹配功能节点','No matching feature gates'))}</td></tr>`;
}
function expHtml(s){return escHtml(s||'');}
async function unlockAccount(tid,unlocked,viaMail,title){
  const days=Math.max(1,parseInt(document.getElementById('unlockDays').value||'365')||365);
  const r=await jpost('/admin/ops/unlocks/account',{ticket_ids:[tid],unlocked,via_mail:viaMail,days,title});
  if(r.ok){
    UNLOCKS_DATA=r;
    renderUnlocks();
    toast(viaMail
      ? T(`已投递解锁邮件「${title}」(TicketId=${tid})`,`Sent unlock mail "${title}" (TicketId=${tid})`)
      : (unlocked?T(`已直写解锁 ${title} (TicketId=${tid})`,`Unlocked ${title} (TicketId=${tid})`):T(`已移除券 ${title} (TicketId=${tid})`,`Removed ticket ${title} (TicketId=${tid})`)));
    await Promise.all([loadSlots(),loadSummary()]);
  }else toast(r.error||T('操作失败','Action failed'),true);
}
async function toggleGlobalUnlock(kind,tid){
  const body=(kind==='open')?{toggle_open:tid}:{toggle_lock:tid};
  const r=await jpost('/admin/ops/unlocks/global',body);
  if(r.ok){UNLOCKS_DATA=r;renderUnlocks();toast(T(`已更新 TicketId=${tid} 全局门禁策略`,`Updated global policy for TicketId=${tid}`));}
  else toast(r.error||T('操作失败','Action failed'),true);
}
async function saveUnlockGlobalFlag(){
  const val=document.getElementById('opUnlockAllFeatures').checked;
  const r=await jpost('/admin/ops/unlocks/global',{unlock_all_features:val});
  if(r.ok){UNLOCKS_DATA=r;renderUnlocks();toast(val?T('已全局开放全部常驻功能节点','Globally unlocked all permanent features'):T('已关闭全局功能全开覆盖','Disabled global unlock-all override'));}
  else toast(r.error||T('操作失败','Action failed'),true);
}
async function applyUnlockPreset(preset){
  const mode=document.getElementById('unlockPresetMode').value||'mail';
  const days=Math.max(1,parseInt(document.getElementById('unlockDays').value||'365')||365);
  const scope=(mode==='global')?'global':'account';
  const viaMail=(mode==='mail');
  if(preset==='reset_story' && !confirm(scope==='global'
    ? T('确认清空全局强制门禁设置并恢复按各自存档判定？','Clear global gate overrides and revert to per-save status?')
    : T('确认移除当前存档全部 Type=19 开放票券（恢复按剧情解锁）？','Remove all Type=19 unlock tickets from this save (revert to story progression)?'))) return;
  const r=await jpost('/admin/ops/unlocks/preset',{preset,scope,via_mail:viaMail,days});
  if(r.ok){
    UNLOCKS_DATA=r;
    renderUnlocks();
    toast(T(`已执行功能开放预设 (${preset} · ${mode})`,`Applied unlock preset (${preset} · ${mode})`));
    await Promise.all([loadSlots(),loadSummary()]);
  }else toast(r.error||T('预设执行失败','Preset failed'),true);
}

/* ------------------ 基线快照与导出 ------------------ */
function fmtBytes(n){
  const v=Number(n||0);
  if(v<1024) return v+' B';
  if(v<1048576) return (v/1024).toFixed(1)+' KB';
  return (v/1048576).toFixed(2)+' MB';
}
async function loadBaselines(){
  const r=await jget('/admin/baseline/list');
  BASELINES=(r && r.items)||[];
  if(r && r.dir) BASELINE_DIR = r.dir;
  const hint=document.getElementById('baselineDirHint');
  if(hint && BASELINE_DIR) hint.textContent=T(`快照目录：${BASELINE_DIR}（还原/重置前自动留存备份）`,`Snapshot dir: ${BASELINE_DIR} (auto-backup before restore/reset)`);
  renderBaselines();
}
function renderBaselines(){
  const cnt=document.getElementById('navCntBaselines');
  if(cnt) cnt.textContent=String(BASELINES.length);
  const tb=document.getElementById('baselinesBody');
  if(!tb) return;
  const list=sortTableRows('baselines', BASELINES, {
    category:b=>b.is_auto?T('自动备份','Auto Backup'):T('手动基线','Manual Snapshot'),
    name:b=>String(b.name||b.id||''),
    id:b=>String(b.id||''),
  });
  updateSortHeaders('baselines');
  tb.innerHTML=list.map(b=>{
    const tags=[];
    if(b.is_auto) tags.push(`<span class="badge warn">${escHtml(T('自动备份','Auto Backup'))}</span>`);
    if(b.has_ops) tags.push('<span class="badge">Live-Ops</span>');
    if(b.has_server_cfg) tags.push('<span class="badge">server.json</span>');
    if(b.has_db) tags.push(`<span class="badge active">${escHtml(T(`全库(${b.accounts||0}档/${b.users||0}账号)`,`DB (${b.accounts||0} saves / ${b.users||0} users)`))}</span>`);
    const qName=escJs(b.name||b.id);
    const qId=escJs(b.id);
    return `<tr>
      <td><b>${escHtml(b.name||b.id)}</b><div class="sub">${escHtml(b.id)}${b.note?' · '+escHtml(b.note):''}</div></td>
      <td>${escHtml(b.created_at_text||fmtTime(b.created_at))}</td>
      <td>${tags.join(' ')||'-'}</td>
      <td class="num">${fmtBytes(b.size_bytes)}</td>
      <td class="act">
        <button class="sm" onclick="restoreBaseline(${qId},'ops',${qName})" ${b.has_ops||b.has_server_cfg?'':'disabled'}>${escHtml(T('仅还原配置','Config Only'))}</button>
        <button class="sm primary" onclick="restoreBaseline(${qId},'full',${qName})" ${b.has_db?'':'disabled'}>${escHtml(T('全量还原(含存档)','Full Restore'))}</button>
        <button class="sm danger" onclick="deleteBaseline(${qId},${qName})">${escHtml(T('删除','Delete'))}</button>
      </td>
    </tr>`;
  }).join('') || `<tr><td colspan="5" class="muted" style="text-align:center;padding:12px">${escHtml(T('暂无基线快照，点击上方「保存为基线快照」创建初始基线','No snapshots yet. Click "Save Snapshot" above to create one.'))}</td></tr>`;
}
async function saveBaseline(){
  const name=(document.getElementById('baseName').value||'').trim();
  const note=(document.getElementById('baseNote').value||'').trim();
  const include_db=!!document.getElementById('baseIncDb').checked;
  const r=await jpost('/admin/baseline/save',{name,note,include_db});
  if(r.ok===false){toast(r.error||T('保存基线失败','Failed to save snapshot'),true);return;}
  document.getElementById('baseName').value='';
  document.getElementById('baseNote').value='';
  toast(T(`已保存基线快照「${(r.item&&r.item.name)||''}」`,`Saved snapshot "${(r.item&&r.item.name)||''}"`));
  await loadBaselines();
}
async function restoreBaseline(id, mode, name){
  const isFull=(mode==='full');
  const tip=isFull
    ? T(`确认将服务端运营配置与全量数据库还原至「${name}」？\n系统会在还原前自动创建一份安全备份。`,`Restore server config and full database to "${name}"?\nA safety backup will be created automatically.`)
    : T(`确认仅将 Live-Ops 与 server.json 配置还原至「${name}」（保留当前玩家存档）？`,`Restore only Live-Ops and server.json to "${name}" (keeps player saves)?`);
  if(!confirm(tip)) return;
  const r=await jpost('/admin/baseline/restore',{id, restore_ops:true, restore_db:isFull, confirm:true});
  if(r.ok===false){toast(r.error||T('还原失败','Restore failed'),true);return;}
  toast(T(`已还原至「${name}」(自动留档: ${r.auto_backup_id||'-'})`,`Restored to "${name}" (backup: ${r.auto_backup_id||'-'})`));
  await refreshAll();
}
async function resetOpsBaseline(){
  if(!confirm(T('确认一键将 Live-Ops 运营配置重置为纯净初始基线（不影响玩家数据库存档，重置前会自动备份）？','Reset Live-Ops config to clean default baseline? (Keeps saves; auto-backup first.)'))) return;
  const r=await jpost('/admin/baseline/reset_ops',{confirm:true});
  if(r.ok===false){toast(r.error||T('重置失败','Reset failed'),true);return;}
  toast(T('已将 Live-Ops 重置为纯净初始基线','Live-Ops reset to clean baseline'));
  await refreshAll();
}
async function syncOpsTemplates(){
  if(!confirm(T('确认从最新官方模板同步卡池排期、活动、EventHub、通行证与公告（保留你的免费抽/全局开关及自定义公告模式，同步前会自动备份）？','Sync banners, events, EventHub, passes, and notices from official templates? (Keeps free pulls, global toggles & custom notices; auto-backup first.)'))) return;
  const r=await jpost('/admin/ops/sync_templates',{preserve_custom_notices:true,sync_passes:true});
  if(r.ok===false){toast(r.error||T('同步官方模板失败','Template sync failed'),true);return;}
  const sm=r.summary||{};
  const passCnt=(sm.pass_ids||[]).length;
  const noticeNote=sm.notices_preserved_custom?T('（保留自定义公告）',' (kept custom notices)'):'';
  toast(T(
    `已同步模板：卡池 ${sm.gacha_schedules||0} · 活动 ${sm.event_schedules||0} · Hub ${sm.event_hubs||0} · 通行证 ${passCnt} · 公告 ${sm.notices||0}${noticeNote}（备份: ${r.auto_backup_id||'-'}）`,
    `Synced: ${sm.gacha_schedules||0} banners · ${sm.event_schedules||0} events · ${sm.event_hubs||0} hubs · ${passCnt} passes · ${sm.notices||0} notices${noticeNote} (backup: ${r.auto_backup_id||'-'})`
  ));
  await refreshAll();
}
async function deleteBaseline(id, name){
  if(!confirm(T(`确认永久删除基线快照「${name}」？`,`Permanently delete snapshot "${name}"?`))) return;
  const r=await jpost('/admin/baseline/delete',{id});
  if(r.ok===false){toast(r.error||T('删除失败','Delete failed'),true);return;}
  toast(T(`已删除快照「${name}」`,`Deleted snapshot "${name}"`));
  await loadBaselines();
}
async function loadState(){
  STATE_SNAPSHOT=await jget('/admin/state');
  renderStateView();
}
function setExportKey(k,el){
  EXPORT_KEY=k;
  document.querySelectorAll('#exportChips .chip').forEach(c=>c.classList.remove('active'));
  if(el) el.classList.add('active');
  if(!STATE_SNAPSHOT) loadState(); else renderStateView();
}
function renderStateView(){
  if(!STATE_SNAPSHOT) return;
  const obj=EXPORT_KEY==='all'?STATE_SNAPSHOT:(STATE_SNAPSHOT[EXPORT_KEY]??{});
  const pre=document.getElementById('raw');
  pre.className='json-view';
  pre.textContent=JSON.stringify(obj,null,2);
}
async function copyStateJson(){
  if(!STATE_SNAPSHOT) await loadState();
  const txt=document.getElementById('raw').textContent;
  try{await navigator.clipboard.writeText(txt);toast(T('已复制 JSON 到剪贴板','JSON copied to clipboard'));}
  catch(e){toast(T('剪贴板写入失败，请手动复制','Clipboard write failed; copy manually'),true);}
}

/* ------------------ 启动初始化 ------------------ */
async function loadOpsCatalogs(){
  const [gc, ec, em, pc]=await Promise.all([
    jget('/admin/ops/gacha/catalog'),
    jget('/admin/ops/events/catalog'),
    jget('/admin/ops/events/meta'),
    jget('/admin/ops/passes/catalog'),
  ]);
  GACHA_CAT=gc.catalog||[];
  GACHA_CAT_MAP=new Map(GACHA_CAT.map(x=>[Number(x.GroupId), x]));
  EVENT_CAT=ec.catalog||[];
  EVENT_TYPES=em.types||[];
  EVENT_TYPE_MAP=new Map(EVENT_TYPES.map(m=>[Number(m.type), m]));
  EVENT_DEFS=em.definitions||[];
  EVENT_DEF_MAP=new Map(EVENT_DEFS.map(d=>[`${Number(d.EventType)}:${Number(d.EventId)}`, d]));
  HUB_CAT=em.hubs_catalog||[];
  HUB_CAT_MAP=new Map(HUB_CAT.map(h=>[Number(h.HubId), h]));
  PASS_CAT=pc.catalog||[];
  const ovGachaCntEl=document.getElementById('ovGachaCatCnt');
  if(ovGachaCntEl) ovGachaCntEl.textContent=String(GACHA_CAT.length);
  const gcCntEl=document.getElementById('gcCatCnt');
  if(gcCntEl) gcCntEl.textContent=String(GACHA_CAT.length);
  const hubCntEl=document.getElementById('evHubCatCnt');
  if(hubCntEl) hubCntEl.textContent=String(HUB_CAT.length);
  populateEventTypeSelects();
  openNewEventForm();
  openNewHubForm();
  document.getElementById('foldEvForm').open=false;
  document.getElementById('foldHubForm').open=false;
}

async function loadOps(){
  const [cfgR, stR]=await Promise.all([jget('/admin/ops/config'), jget('/admin/ops/gacha/state')]);
  OPS_CFG=cfgR.config||{};
  GACHA_STATE=stR.state||{};
  const g=OPS_CFG.gacha||{};
  document.getElementById('opGachaEn').checked=!!g.enabled;
  document.getElementById('opGachaMode').value=g.mode||'table';
  document.getElementById('opGachaFree').checked=!!g.free;
  document.getElementById('opGachaMult').value=String(g.rate_multiplier??1.0);
  document.getElementById('opGachaFixedCid').value=String(g.fixed_char_id||6090);

  const ov=OPS_CFG.overrides||{};
  document.getElementById('opUnlockAll').value=(ov.unlock_all===null||ov.unlock_all===undefined)?'default':String(!!ov.unlock_all);
  document.getElementById('opShopFree').checked=!!ov.shop_free;
  document.getElementById('opPassFree').checked=!!(OPS_CFG.passes||{}).free_premium;
  document.getElementById('opNoticeMode').value=(OPS_CFG.notices||{}).mode||'template';

  updateGachaCatCounts();
  renderGachaBanners();
  renderGachaCatalog();
  renderGachaState();
  renderEvents();
  renderEventDefs();
  renderHubs();
  renderHubCatalog();
  renderPassCatalog();
  renderNotices();
  renderHeaderAndOverview();
}

let summaryRequest=0;
async function loadSummary(){
  const uid=TARGET_USER_ID, request=++summaryRequest;
  const summary=await jget('/admin/summary');
  if(uid!==TARGET_USER_ID || request!==summaryRequest) return;
  SUMMARY=summary;
  renderHeaderAndOverview();
  if(PROG_STATUS) renderProgression();
}
async function refreshMailCostumeState(){
  MAIL_CAT_CACHE={};
  await ensureMailCatLoaded(ACTIVE_MAIL_CAT, true);
  renderMailCatalog();
}
async function loadCheats(){
  const r=await jget('/admin/cheats/state');
  if(r.ok!==false){CHEATS_STATE=r; renderCheats();}
}
function renderCheats(){
  const s=CHEATS_STATE||{};
  const caf=s.cafeteria||{};
  document.getElementById('chCafTime').textContent=fmtTime(caf.reward_receipt_time);
  document.getElementById('chCafMins').textContent=T(`${caf.accumulated_minutes??0} 分 / ${caf.daily_npc_currency??0}`,`${caf.accumulated_minutes??0} min / ${caf.daily_npc_currency??0}`);

  const fish=s.fishing||{};
  const fid=Number(fish.forced_fish_id||0);
  const badge=document.getElementById('chFishLockBadge');
  badge.textContent=fid>0?T(`锁定 #${fid}${fish.forced_fish_persist?' (持续)':''}`,`Locked #${fid}${fish.forced_fish_persist?' (persist)':''}`):T('未锁定','Unlocked');
  badge.className='badge '+(fid>0?'warn':'');
  document.getElementById('chFishLv').textContent=T(`Lv.${fish.level||1} / ${fish.collection_count||0} 种`,`Lv.${fish.level||1} / ${fish.collection_count||0} species`);
  const ab=fish.active_bite;
  document.getElementById('chFishBite').textContent=ab?`#${ab.Id} (Size ${ab.Size})`:T('无','None');
  const sel=document.getElementById('chFishSelect');
  if(sel && !sel.options.length && Array.isArray(fish.catalog)){
    sel.innerHTML=fish.catalog.map(f=>`<option value="${f.Id}">#${f.Id} ${escHtml(f.PrefabName)} (Lv.${f.Grade}, ${f.MinSize}-${f.MaxSize})</option>`).join('');
  }
  if(fid>0 && sel) sel.value=String(fid);
  document.getElementById('chFishPersist').checked=!!fish.forced_fish_persist;

  const life=s.life||{};
  document.getElementById('chLifeCnt').textContent=T(`${life.placed_object_count||0} 物件`,`${life.placed_object_count||0} objects`);
  document.getElementById('chLifeStat').textContent=T(`${life.chunk_count||0} 区块 / ${life.placed_object_count||0} 物件`,`${life.chunk_count||0} chunks / ${life.placed_object_count||0} objects`);
  document.getElementById('chLifeRegen').textContent=life.regen_at?fmtTime(life.regen_at):T('未触发','Not triggered');

  const ec=s.evil_castle||{};
  const lp=ec.last_ping;
  document.getElementById('chEcPoint').textContent=lp?T(`关#${lp.StageIndex} · ${lp.Point}pt`,`Stage #${lp.StageIndex} · ${lp.Point}pt`):'Point: -';

  const logs=sortTableRows('cheats_log', s.client_logs||[], {
    category:l=>String(l.source||'client'),
    name:l=>String(l.log_data||''),
    id:l=>Number(l.owner_index||0),
  });
  updateSortHeaders('cheats_log');
  const tb=document.getElementById('chLogBody');
  tb.innerHTML=logs.length?logs.map(l=>`<tr><td>${escHtml(fmtTime(l.ts))}</td><td class="num">${escHtml(l.owner_index)}</td><td><span class="badge">${escHtml(l.source||'client')}</span></td><td>${escHtml(l.log_data)}</td></tr>`).join('')
    :`<tr><td colspan="4" class="muted" style="text-align:center;padding:12px">${escHtml(T('暂无 ClientCustomLog 记录','No ClientCustomLog entries'))}</td></tr>`;
}
async function cheatAction(u,b,okMsg){
  const r=await jpost(u,b);
  if(r.state){CHEATS_STATE=r.state; renderCheats();}
  else await loadCheats();
  const out=Object.assign({},r); delete out.state;
  const el=document.getElementById('chActionResult');
  if(el) el.textContent=JSON.stringify(out,null,2);
  toast(r.ok!==false?(trInline(okMsg)||T('执行成功','Done')):(r.error||T('执行失败','Action failed')), r.ok===false);
  await loadSummary();
}
function cheatCafRewind(){
  const m=Number(document.getElementById('chCafMinsInput').value||60);
  cheatAction('/admin/cheats/cafeteria_rewind',{minutes:m},T(`已倒扣餐厅领奖时间 ${m} 分钟`,`Rewound diner timer by ${m} min`));
}
function cheatCafReset(){
  cheatAction('/admin/cheats/cafeteria_spawn_reset',{},T('已刷新餐厅当日缘分/常客','Reset daily diner guests'));
}
function cheatFishForce(enable){
  const fid=enable?Number(document.getElementById('chFishSelect').value||1):0;
  const persist=enable&&document.getElementById('chFishPersist').checked;
  cheatAction('/admin/cheats/fishing_force',{fish_id:fid,persist},enable?T(`已锁定下一杆鱼种 #${fid}`,`Locked next cast to fish #${fid}`):T('已取消鱼种锁定','Cleared fish lock'));
}
function cheatFishBiteNow(){
  const fid=Number(document.getElementById('chFishSelect').value||1);
  cheatAction('/admin/cheats/fishing_bite_now',{fish_id:fid},T(`已触发鱼种 #${fid} 咬钩`,`Triggered bite for fish #${fid}`));
}
function cheatEcPing(){
  const s=Number(document.getElementById('chEcStage').value||1);
  cheatAction('/admin/cheats/evil_castle_ping',{stage_index:s},T(`EvilCastlePing 关卡#${s} 完成`,`EvilCastlePing stage #${s} done`));
}
function cheatBattleTest(){
  const p=Number(document.getElementById('chBattlePack').value||1);
  const r=Number(document.getElementById('chBattleRes').value||1);
  cheatAction('/admin/cheats/battle_end_test',{pack_id:p,battle_result:r},T(`BattleEndTest (Pack=${p}) 执行完成`,`BattleEndTest (Pack=${p}) complete`));
}
function cheatWriteLog(){
  const inp=document.getElementById('chLogInput');
  const txt=(inp.value||'').trim()||'Admin Test Log';
  inp.value='';
  cheatAction('/admin/cheats/client_log',{log_data:txt},T('已写入自定义测试日志','Custom test log written'));
}

async function refreshActiveAccount(){
  if(CURRENT_USER?.role==='admin') resetProgressionTarget();
  if(CURRENT_USER && CURRENT_USER.role !== 'admin'){
    await Promise.all([loadSummary(),refreshMailCostumeState()]);
    return;
  }
  await Promise.all([loadSlots(),loadUsers(),loadSummary(),refreshMailCostumeState(),loadOps(),loadUnlocks(),loadCheats(),loadBaselines(),loadProgression()]);
  if(ACTIVE_TAB==='export' || STATE_SNAPSHOT) await loadState();
}
async function refreshAll(){
  MAIL_CAT_CACHE={};
  if(CURRENT_USER && CURRENT_USER.role !== 'admin'){
    await Promise.all([loadSummary(),refreshMailCostumeState()]);
    toast(T('已刷新我的邮件数据','Mail data refreshed'));
    return;
  }
  await Promise.all([loadSlots(),loadUsers(),loadSummary(),refreshMailCostumeState(),loadOps(),loadUnlocks(),loadCheats(),loadBaselines(),loadProgression()]);
  if(ACTIVE_TAB==='export') await loadState();
  toast(T('已刷新全部控制台数据','All console data refreshed'));
}

function renderTargetUserSelector(){
  const sel=document.getElementById('targetUserSel');
  if(!sel || !CURRENT_USER || CURRENT_USER.role!=='admin') return;
  const list=USERS_LIST||[];
  if(!list.length) return;
  if(!TARGET_USER_ID || !list.some(u=>String(u.id)===String(TARGET_USER_ID))){
    TARGET_USER_ID=String(CURRENT_USER.id);
    sessionStorage.setItem('bd2_admin_target_uid', TARGET_USER_ID);
  }
  sel.innerHTML=list.map(u=>{
    const selfMark=(String(u.id)===String(CURRENT_USER.id))?T('（我）',' (me)'):'';
    const roleTag=u.role==='admin'?T('[管]','[A]'):T('[玩]','[P]');
    return `<option value="${u.id}">${escHtml(roleTag+' '+u.username+selfMark+' (#'+u.owner_index+')')}</option>`;
  }).join('');
  sel.value=String(TARGET_USER_ID);
  const managingOther=TARGET_USER_ID && String(TARGET_USER_ID)!==String(CURRENT_USER.id);
  sel.style.borderColor=managingOther?'#f59e0b':'';
  sel.style.color=managingOther?'#fcd34d':'';
}
async function setTargetUser(uid, jumpOverview){
  if(!CURRENT_USER || CURRENT_USER.role!=='admin') return;
  TARGET_USER_ID=String(uid||CURRENT_USER.id);
  sessionStorage.setItem('bd2_admin_target_uid', TARGET_USER_ID);
  renderTargetUserSelector();
  if(jumpOverview) switchTab('overview');
  await refreshAll();
  const tu=(USERS_LIST||[]).find(x=>String(x.id)===String(TARGET_USER_ID));
  toast(T('已切换管理视角至：','Managing player: ')+(tu?tu.username:('#'+TARGET_USER_ID)));
}
function renderUsers(){
  if(!CURRENT_USER || CURRENT_USER.role !== 'admin') return;
  const cntEl=document.getElementById('navCntUsers');
  if(cntEl) cntEl.textContent=String(USERS_LIST.length);
  const badge=document.getElementById('usersCountBadge');
  if(badge) badge.textContent=T(USERS_LIST.length+' 个账号',USERS_LIST.length+' accounts');
  const tb=document.getElementById('usersBody');
  if(!tb) return;
  const sorted=sortTableRows('users', USERS_LIST, {
    category:u=>u.role==='admin'?T('管理员','Admin'):T('普通玩家','Player'),
    name:u=>String(u.username||''),
    id:u=>Number(u.id||0),
  });
  updateSortHeaders('users');
  tb.innerHTML=sorted.map(u=>{
    const isAdmin=u.role==='admin';
    const isSelf=CURRENT_USER && Number(CURRENT_USER.id)===Number(u.id);
    const isTargeted=String(TARGET_USER_ID||CURRENT_USER.id)===String(u.id);
    const nextRole=isAdmin?'player':'admin';
    return `<tr style="${isTargeted?'background:rgba(245,158,11,.08)':''}">
      <td class="num">${u.id}</td>
      <td><b>${escHtml(u.username)}</b>${isTargeted?` <span class="badge active">${escHtml(T('管理中','Managing'))}</span>`:''}<div class="sub">${escHtml(u.display_name||'')}</div></td>
      <td><span class="badge ${isAdmin?'active':''}">${escHtml(isAdmin?T('管理员','Admin'):T('普通玩家','Player'))}</span></td>
      <td class="num">${u.owner_index}<div class="sub">account#${u.account_id} · ${u.slot_count||1}${escHtml(T('档',' slots'))}</div></td>
      <td class="num">Pack ${u.pack}</td>
      <td class="num">${u.char_count} / ${u.costume_count}</td>
      <td class="num">${Number(u.gold||0).toLocaleString()} / ${Number(u.diamonds||0).toLocaleString()}</td>
      <td>${u.last_login?escHtml(fmtTime(u.last_login)):`<span class="muted">${escHtml(T('未登录','Never'))}</span>`}</td>
      <td class="act">
        <button class="sm primary" onclick="setTargetUser(${u.id},true)">${escHtml(T('管理','Manage'))}</button>
        <button class="sm" onclick="userResetSave(${u.id},${escJs(u.username)})">${escHtml(T('重置档','Reset'))}</button>
        <button class="sm" onclick="userSetRole(${u.id},'${nextRole}')" ${isSelf?'disabled':''}>${isAdmin?escHtml(T('降为玩家','Set Player')):escHtml(T('设为管理员','Set Admin'))}</button>
        <button class="sm" onclick="userResetPw(${u.id},${escJs(u.username)})">${escHtml(T('改密','PW'))}</button>
        <button class="sm danger" onclick="userDelete(${u.id},${escJs(u.username)})" ${isSelf?'disabled':''}>${escHtml(T('删除','Delete'))}</button>
      </td>
    </tr>`;
  }).join('') || `<tr><td colspan="9" class="muted" style="text-align:center;padding:14px">${escHtml(T('暂无注册账号','No registered users'))}</td></tr>`;
}
async function loadUsers(){
  if(!CURRENT_USER || CURRENT_USER.role !== 'admin') return;
  const uid=TARGET_USER_ID;
  const r=await jget('/admin/users');
  if(r.ok===false || uid!==TARGET_USER_ID) return;
  USERS_LIST=r.users||[];
  renderTargetUserSelector();
  renderUsers();
  if(uid!==TARGET_USER_ID) await loadProgression();
  else if(PROG_STATUS) renderProgression();
}
async function adminCreateUser(){
  const username=(document.getElementById('newUserName').value||'').trim();
  const display_name=(document.getElementById('newUserDisplay').value||'').trim();
  const password=document.getElementById('newUserPass').value||'';
  const role=document.getElementById('newUserRole').value||'player';
  if(!username || password.length<4){toast(T('请填写用户名且密码至少 4 位','Enter a username and password (min 4 chars)'), true);return;}
  const r=await jpost('/admin/users/create',{username,display_name,password,role});
  if(r.ok===false){toast(r.error||T('新建账号失败','Failed to create user'), true);return;}
  document.getElementById('newUserName').value='';
  document.getElementById('newUserDisplay').value='';
  document.getElementById('newUserPass').value='';
  toast(T(`已创建账号 ${username} (${role})`,`Created account ${username} (${role})`));
  await loadUsers();
}
async function userResetSave(uid, uname){
  if(!confirm(T(`确认将玩家 ${uname} 的当前存档重置为 Pack=21 全新初期档？`,`Reset ${uname}'s active save to a fresh Pack=21 starter save?`))) return;
  const r=await jpost('/admin/users/reset_save',{id:uid});
  toast(r.ok!==false?T(`已重置 ${uname} 存档`,`Reset save for ${uname}`):(r.error||T('重置失败','Reset failed')), r.ok===false);
  if(String(TARGET_USER_ID)===String(uid)) await refreshAll();
  else await loadUsers();
}
async function userSetRole(uid, role){
  const r=await jpost('/admin/users/role',{id:uid, role});
  toast(r.ok!==false?T(`已更新账号权限为 ${role}`,`Updated role to ${role}`):(r.error||T('修改失败','Update failed')), r.ok===false);
  await loadUsers();
}
async function userResetPw(uid, uname){
  const np=prompt(T(`输入用户 ${uname} 的新密码（至少4位）：`,`New password for ${uname} (min 4 chars):`));
  if(!np) return;
  const r=await jpost('/admin/users/reset_password',{id:uid, new_password:np});
  toast(r.ok!==false?T(`已重置 ${uname} 密码`,`Password reset for ${uname}`):(r.error||T('重置失败','Reset failed')), r.ok===false);
}
async function userDelete(uid, uname){
  if(!confirm(T(`确认删除注册账号 ${uname} 及其全部独立存档？`,`Delete user ${uname} and all their saves?`))) return;
  const r=await jpost('/admin/users/delete',{id:uid, delete_save:true});
  toast(r.ok!==false?T(`已删除账号 ${uname}`,`Deleted user ${uname}`):(r.error||T('删除失败','Delete failed')), r.ok===false);
  if(String(TARGET_USER_ID)===String(uid)){
    TARGET_USER_ID=String(CURRENT_USER.id);
    sessionStorage.setItem('bd2_admin_target_uid', TARGET_USER_ID);
    await refreshAll();
  }else{
    await Promise.all([loadUsers(),loadSlots()]);
  }
}
async function openChangePw(){
  const op=prompt(T('请输入当前原密码：','Enter current password:'));
  if(op===null) return;
  const np=prompt(T('请输入新密码（至少4位）：','Enter new password (min 4 chars):'));
  if(!np) return;
  const r=await jpost('/admin/auth/change_password',{old_password:op, new_password:np});
  toast(r.ok!==false?T('密码修改成功','Password changed'):(r.error||T('修改失败','Change failed')), r.ok===false);
}
async function doWebLogout(){
  await jpost('/auth/api/logout',{});
  location.href='/auth/login?next=/admin&lang='+encodeURIComponent(BD2_I18N.getUiLang());
}

async function checkServerUpdate(){
  try{
    const r=await fetch('/auth/update_check');
    if(!r.ok) return;
    LAST_UPDATE_INFO=await r.json();
    renderUpdateBadge();
  }catch(e){}
}

(async function bootAdminPortal(){
  BD2_I18N.applyAdminStaticI18n();
  const slotPill=document.getElementById('topSlotPill');
  if(slotPill) slotPill.textContent=T('加载中…','Loading…');
  const verHint=document.getElementById('sideVerHint');
  if(verHint) verHint.textContent=T('当前版本：检测中…','Version: checking…');
  const authPill=document.getElementById('authUserPill');
  if(authPill) authPill.textContent=T('未登录','Signed out');
  const chRes=document.getElementById('chActionResult');
  if(chRes) chRes.textContent=T('暂无调试返回','No debug output yet');
  const progT=document.getElementById('progTargetHint');
  if(progT) progT.textContent=T('正在确认目标存档…','Checking target save…');
  const progR=document.getElementById('progLastResult');
  if(progR) progR.textContent=T('尚未执行。执行结果与基线快照 ID 将显示在此。','Not run yet. Results and baseline snapshot ID will appear here.');
  const uBadge=document.getElementById('usersCountBadge');
  if(uBadge) uBadge.textContent=T('0 个账号','0 accounts');
  const mBadge=document.getElementById('mailCartCount');
  if(mBadge) mBadge.textContent=T('0 项','0 items');
  const fLock=document.getElementById('chFishLockBadge');
  if(fLock) fLock.textContent=T('未锁定','Unlocked');
  const lCnt=document.getElementById('chLifeCnt');
  if(lCnt) lCnt.textContent=T('0 物件','0 objects');
  try{
    checkServerUpdate();
    const me=await jget('/auth/api/me');
    if(!me || !me.authenticated || !me.user){
      location.href='/auth/login?next='+encodeURIComponent(location.pathname||'/admin')+'&lang='+encodeURIComponent(BD2_I18N.getUiLang());
      return;
    }
    CURRENT_USER=me.user;
    const isAdmin=CURRENT_USER.role==='admin';
    renderAuthChrome();
    document.querySelectorAll('[data-admin-only="1"]').forEach(el=>{
      el.style.display=isAdmin?'':'none';
    });
    if(!isAdmin){
      switchTab('mail');
      renderMailCart();
      await loadMailMeta();
      await Promise.all([loadSummary(),ensureMailCatLoaded(ACTIVE_MAIL_CAT,true)]);
      renderMailCatalog();
      return;
    }
    if(!TARGET_USER_ID) TARGET_USER_ID=String(CURRENT_USER.id);
    switchTab(ACTIVE_TAB,true);
    switchEventSub(ACTIVE_EV_SUB);
    renderMailCart();
    await loadOpsCatalogs();
    await loadMailMeta();
    await Promise.all([loadSlots(),loadUsers(),loadSummary(),ensureMailCatLoaded(ACTIVE_MAIL_CAT,true),loadOps(),loadUnlocks(),loadCheats(),loadBaselines(),loadProgression()]);
    renderMailCatalog();
  }catch(e){
    toast(T('控制台初始化失败: ','Console initialization failed: ')+e, true);
  }
})();
