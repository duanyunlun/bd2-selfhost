/* 装备编辑：只改已穿戴装备。依赖 admin.js 的 jget / jpost / toast / escHtml / T。 */
let GEAR=null, gearChar=0, gearReq=0;
const GEAR_FORM=new Map(), GEAR_UNDO=new Map();

document.head.insertAdjacentHTML('beforeend',`<style>
.gear-layout{display:grid;grid-template-columns:210px minmax(0,1fr);gap:10px;flex:1;min-height:0}
#gearChars button{display:flex;justify-content:space-between;width:100%;border:0;border-radius:0;background:none;padding:7px 10px;text-align:left}
#gearChars button:hover{background:var(--bg-hover)}#gearChars button.active{background:#1f487e;color:#eaf3ff}
.gear-pieces{overflow:auto;display:grid;grid-template-columns:repeat(auto-fill,minmax(400px,1fr));gap:10px;align-content:start;grid-auto-rows:max-content}
.gear-line{display:grid;grid-template-columns:64px minmax(0,1fr) 116px 74px;gap:6px;align-items:center;margin:3px 0}
.gear-line.wide{grid-template-columns:64px minmax(0,1fr) 74px}
.gear-line select{width:100%;min-width:0}.gear-val{text-align:right;color:var(--green);font-variant-numeric:tabular-nums}
</style>`);

const _gearSwitchTab=switchTab;
switchTab=function(tab,booting=false){
  _gearSwitchTab(tab,booting);
  if(ACTIVE_TAB==='gear') loadGear();
};

const _gearRefreshAll=refreshAll;
refreshAll=async function(){
  if(ACTIVE_TAB==='gear') loadGear();
  return _gearRefreshAll();
};

const gearSnap=g=>({level:g.level,main:[...g.main],sub:[...g.sub],ranks:[...g.ranks]});
const gearSlots=(g,level)=>Math.min(Math.floor(level/3),g.sub_options.length);
const gearDirty=g=>{
  const f=GEAR_FORM.get(g.inven), n=gearSlots(g,f.level);
  return f.level!==g.level || f.main.join()!==g.main.join() || f.sub.slice(0,n).join()!==g.sub.join()
    || f.ranks.slice(0,n).join()!==g.ranks.slice(0,g.sub.length).join();
};
function gearInitForm(g){
  const f=gearSnap(g);
  g.main_options.forEach((o,i)=>{ if(!f.main[i]) f.main[i]=o[0]?.id; });
  g.sub_options.forEach((o,i)=>{ if(!f.sub[i]) f.sub[i]=o[0]?.id; if(!f.ranks[i]) f.ranks[i]=1; });
  GEAR_FORM.set(g.inven,f);
}
function gearFmt(o,v){ return o.flat ? '+'+Math.round(v) : '+'+(v*100).toFixed(2).replace(/\.?0+$/,'')+'%'; }
function gearValue(g,f,o,isSub){
  if(!o) return '';
  if(isSub) return gearFmt(o,o.base);
  const n=gearSlots(g,f.level);
  let s=o.levels[Math.min(f.level,o.levels.length-1)]||0;
  for(let i=0;i<n;i++) s+=o.ranks[i]?.[f.ranks[i]-1]||0;
  return gearFmt(o,o.base+o.growth*s);
}
function gearSelect(opts,val,attrs){
  return `<select ${attrs}>${opts.map(o=>`<option value="${o.id}"${o.id===val?' selected':''}>${escHtml(o.name)}</option>`).join('')}</select>`;
}

/* 前 n 条副词条开放时，每个精炼总分对应的档位组合；同分时取各条最平均的一组 */
function gearRankCombos(g,n){
  let sets=[[]];
  for(let i=0;i<n;i++) sets=sets.flatMap(x=>g.rank_values[i].map((_,k)=>[...x,k+1]));
  const out=new Map(), spread=x=>Math.max(...x)-Math.min(...x);
  if(n) for(const x of sets){
    const t=x.reduce((a,k,i)=>a+g.rank_values[i][k-1],0), old=out.get(t);
    if(!old || spread(x)<spread(old)) out.set(t,x);
  }
  return out;
}
function gearScore(inven,val){
  const [,g]=gearFind(inven), f=GEAR_FORM.get(inven), total=Number(val);
  let ranks=gearRankCombos(g,gearSlots(g,f.level)).get(total);
  if(!ranks){ f.level=g.max_level; ranks=gearRankCombos(g,gearSlots(g,f.level)).get(total); }
  if(ranks) ranks.forEach((k,i)=>{ f.ranks[i]=k; });
  redrawGear(g);
}

async function loadGear(){
  if(CURRENT_USER?.role!=='admin') return;
  const req=++gearReq, uid=TARGET_USER_ID;
  try{
    const r=await jget('/admin/gear',20000);
    if(req!==gearReq || uid!==TARGET_USER_ID) return;
    if(!r.ok) throw new Error(r.error||'读取失败');
    GEAR=r; GEAR_FORM.clear(); GEAR_UNDO.clear();
    r.chars.forEach(c=>c.gear.forEach(gearInitForm));
    if(!r.chars.some(c=>c.inven===gearChar)) gearChar=r.chars[0]?.inven||0;
    document.getElementById('navCntGear').textContent=r.chars.length;
    document.getElementById('gearHint').textContent=r.chars.length
      ? `存档 #${r.account_id}：${r.chars.length} 名角色穿戴了装备`
      : `存档 #${r.account_id} 没有已穿戴的装备，请在页面上方切换到你的游戏账号`;
    renderGearChars(); renderGearPieces();
  }catch(err){
    if(req!==gearReq) return;
    GEAR=null;
    document.getElementById('gearHint').textContent='读取失败，请刷新';
    document.getElementById('gearChars').innerHTML=document.getElementById('gearPieces').innerHTML='';
    toast('装备编辑：'+err.message,true);
  }
}
function renderGearChars(){
  const q=document.getElementById('gearSearch').value.trim();
  document.getElementById('gearChars').innerHTML=(GEAR?.chars||[]).filter(c=>c.name.includes(q)).map(c=>
    `<button class="${c.inven===gearChar?'active':''}" onclick="pickGearChar(${c.inven})"><span>${escHtml(c.name)}${c.gear.some(gearDirty)?' <span class="badge warn">未保存</span>':''}</span><span class="muted">Lv.${c.level} · ${c.gear.length}件</span></button>`).join('')
    || '<div class="muted" style="padding:10px">没有符合的角色</div>';
}
function pickGearChar(id){ gearChar=id; renderGearChars(); renderGearPieces(); }
const gearFind=inven=>{ for(const c of GEAR?.chars||[]) for(const g of c.gear) if(g.inven===inven) return [c,g]; return []; };

function renderGearPieces(){
  const c=(GEAR?.chars||[]).find(x=>x.inven===gearChar);
  document.getElementById('gearPieces').innerHTML=c?c.gear.map(g=>`<div class="card" id="gear-${g.inven}">${gearCard(g)}</div>`).join('')
    +`<div class="card" id="gearAll" style="border-color:#356db8">${gearAllCard(c)}</div>`:'';
}
function gearCard(g){
  const f=GEAR_FORM.get(g.inven), n=gearSlots(g,f.level), id=g.inven;
  const score=f.ranks.slice(0,n).reduce((a,r,i)=>a+(g.rank_values[i][r-1]||0),0);
  const max=g.rank_values.reduce((a,v)=>a+v[v.length-1],0);
  const levels=Array.from({length:g.max_level+1},(_,i)=>`<option value="${i}"${i===f.level?' selected':''}>+${i}</option>`).join('');
  const main=g.main_options.map((o,i)=>`<div class="gear-line wide"><span class="muted">主词条${i+1}</span>${gearSelect(o,f.main[i],`onchange="gearSet(${id},'main',${i},this.value)"`)}<span class="gear-val">${gearValue(g,f,o.find(x=>x.id===f.main[i]))}</span></div>`).join('');
  const sub=g.sub_options.map((o,i)=>i<n
    ? `<div class="gear-line"><span class="muted">副词条${i+1}</span>${gearSelect(o,f.sub[i],`onchange="gearSet(${id},'sub',${i},this.value)"`)}<select onchange="gearSet(${id},'ranks',${i},this.value)">${g.rank_values[i].map((v,k)=>`<option value="${k+1}"${k+1===f.ranks[i]?' selected':''}>精炼${k+1}档 (${v}分)</option>`).join('')}</select><span class="gear-val">${gearValue(g,f,o.find(x=>x.id===f.sub[i]),true)}</span></div>`
    : `<div class="gear-line wide"><span class="muted">副词条${i+1}</span><span class="muted">+${(i+1)*3} 开放</span><span></span></div>`).join('');
  const here=gearRankCombos(g,n), all=[...new Set([...here.keys(),...gearRankCombos(g,gearSlots(g,g.max_level)).keys()])].sort((a,b)=>a-b);
  const scores=(n?'':`<option value="0" selected disabled>0 / ${max}</option>`)
    +all.map(t=>`<option value="${t}"${n&&t===score?' selected':''}>${t} / ${max}${here.has(t)?'':`（升到 +${g.max_level}）`}</option>`).join('');
  const dirty=gearDirty(g), lost=g.sub.length>n;
  return `<div class="card-head"><h3 class="card-title">${escHtml(g.slot)} · ${escHtml(g.name)}</h3><span class="badge">${escHtml(g.quality)}${g.exclusive?' · '+escHtml(g.exclusive)+'专属':''}</span></div>
    <div class="row"><label>强化 <select onchange="gearSet(${id},'level',0,this.value)">${levels}</select></label>
      <label>精炼等级 <select onchange="gearScore(${id},this.value)">${scores}</select></label>
      <button class="sm" onclick="gearMax(${id})">等级与精炼拉满</button></div>
    ${main}${g.private?`<div class="gear-line wide"><span class="muted">专属</span><span>${escHtml(g.private.name)}（固定）</span><span class="gear-val">${gearValue(g,f,g.private)}</span></div>`:''}${sub}
    ${lost?`<div class="prog-caution">降到 +${f.level} 会移除 ${g.sub.length-n} 条副词条</div>`:''}
    <div class="row" style="margin-top:6px"><button class="sm" ${dirty?'':'disabled'} onclick="resetGear(${id})">还原这件</button>
      ${dirty?'<span class="badge warn">未保存</span>':''}</div>`;
}
/* 右下角「整套操作」：一次设置该角色全部装备，统一保存 */
const gearCur=()=>GEAR?.chars.find(c=>c.inven===gearChar);
function gearAllCard(c){
  const forms=c.gear.map(g=>GEAR_FORM.get(g.inven)), dirty=c.gear.filter(gearDirty).length, k=c.gear.length;
  const score=g=>{ const f=GEAR_FORM.get(g.inven); return f.ranks.slice(0,gearSlots(g,f.level)).reduce((a,x,i)=>a+g.rank_values[i][x-1],0); };
  const lvs=new Set(forms.map(f=>f.level)), scs=new Set(c.gear.map(score));
  const lv=lvs.size===1?[...lvs][0]:-1, sc=scs.size===1?[...scs][0]:-1;
  const top=Math.max(...c.gear.map(g=>g.max_level));
  const totals=[...new Set(c.gear.flatMap(g=>[...gearRankCombos(g,g.sub_options.length).keys()]))].sort((a,b)=>a-b);
  const none=t=>`<option value="" selected disabled>${t}</option>`;
  return `<div class="card-head"><h3 class="card-title">整套操作 · ${escHtml(c.name)}</h3><span class="badge${dirty?' warn':''}">${dirty?dirty+' 件未保存':'没有未保存的修改'}</span></div>
    <div class="row"><label>全部强化 <select onchange="gearAllLevel(this.value)">${lv<0?none('不一致'):''}${Array.from({length:top+1},(_,i)=>`<option value="${i}"${i===lv?' selected':''}>+${i}</option>`).join('')}</select></label>
      <label>全部精炼等级 <select onchange="gearAllScore(this.value)">${totals.includes(sc)?'':none(sc<0?'不一致':sc+' / 24')}${totals.map(t=>`<option value="${t}"${t===sc?' selected':''}>${t} / 24</option>`).join('')}</select></label>
      <button class="sm" onclick="gearAllMax()">全部拉满</button></div>
    <div class="muted" style="margin:6px 0">设置会应用到这 ${k} 件装备。选择精炼等级时，未到 +9 的装备会升到 +9。主副词条仍在各装备上单独选择。</div>
    <div class="row"><button class="primary" ${dirty?'':'disabled'} onclick="saveAllGear(this)">全部保存</button>
      <button ${dirty?'':'disabled'} onclick="gearAllReset()">全部还原</button>
      ${GEAR_UNDO.has(c.inven)?'<button onclick="undoAllGear(this)">撤销上次保存</button>':''}</div>`;
}
function redrawGearAll(){
  const el=document.getElementById('gearAll'), c=gearCur();
  if(el && c) el.innerHTML=gearAllCard(c);
  renderGearChars();
}
function redrawGear(g){
  const el=document.getElementById('gear-'+g.inven);
  if(el) el.innerHTML=gearCard(g);
  redrawGearAll();
}
function gearAllLevel(val){
  for(const g of gearCur().gear) GEAR_FORM.get(g.inven).level=Math.min(Number(val),g.max_level);
  renderGearPieces(); renderGearChars();
}
function gearAllScore(val){
  for(const g of gearCur().gear){
    const f=GEAR_FORM.get(g.inven), ranks=gearRankCombos(g,gearSlots(g,g.max_level)).get(Number(val));
    if(ranks){ f.level=g.max_level; f.ranks=[...ranks]; }
  }
  renderGearPieces(); renderGearChars();
}
function gearAllMax(){ gearCur().gear.forEach(g=>gearMax(g.inven)); }
function gearAllReset(){ gearCur().gear.forEach(gearInitForm); renderGearPieces(); renderGearChars(); }
function gearSet(inven,key,i,val){
  const [,g]=gearFind(inven), f=GEAR_FORM.get(inven);
  if(key==='level') f.level=Number(val); else f[key][i]=Number(val);
  redrawGear(g);
}
function gearMax(inven){
  const [,g]=gearFind(inven), f=GEAR_FORM.get(inven);
  f.level=g.max_level; f.ranks=g.rank_values.map(v=>v.length);
  redrawGear(g);
}
function resetGear(inven){ const [,g]=gearFind(inven); gearInitForm(g); redrawGear(g); }

let gearBusy=false;
/* 逐件提交；中途失败时已保存的保留，其余维持未保存状态 */
async function sendGearBatch(c,jobs,undo){
  if(gearBusy) return;
  gearBusy=true;
  const aid=GEAR.account_id, uid=TARGET_USER_ID, done=[];
  const pieces=document.getElementById('gearPieces');
  pieces.inert=true;
  let error='';
  try{
    for(const [g,want] of jobs){
      const before=gearSnap(g);
      try{
        const r=await jpost('/admin/gear/edit',{expected_account_id:aid,char:c.inven,inven:g.inven,before,...want},20000);
        if(!r.ok) throw new Error(r.error||'保存失败');
        Object.assign(g,r.gear); gearInitForm(g); done.push([g.inven,before]);
      }catch(err){ error=`${g.slot} · ${g.name}：${err.message}`; break; }
    }
  }finally{ gearBusy=false; pieces.inert=false; }
  if(uid!==TARGET_USER_ID || GEAR?.account_id!==aid) return;
  if(undo){
    const left=(GEAR_UNDO.get(c.inven)||[]).filter(([i])=>!done.some(([d])=>d===i));
    if(left.length) GEAR_UNDO.set(c.inven,left); else GEAR_UNDO.delete(c.inven);
  }else if(done.length) GEAR_UNDO.set(c.inven,done);
  renderGearPieces(); renderGearChars();
  if(error) toast(`${undo?'已撤销':'已保存'} ${done.length} / ${jobs.length} 件，停在 ${error}`,true);
  else toast(`${undo?'已撤销':'已保存'} ${done.length} 件装备，重新登录游戏后生效`);
}
function saveAllGear(){
  const c=gearCur(), jobs=[]; let lost=0;
  for(const g of c.gear.filter(gearDirty)){
    const f=GEAR_FORM.get(g.inven), n=gearSlots(g,f.level);
    lost+=Math.max(0,g.sub.length-n);
    jobs.push([g,{level:f.level,main:[...f.main],sub:f.sub.slice(0,n),ranks:f.ranks.slice(0,n)}]);
  }
  if(!jobs.length || (lost && !confirm(`降低等级会移除共 ${lost} 条副词条，确认保存？`))) return;
  return sendGearBatch(c,jobs,false);
}
function undoAllGear(){
  const c=gearCur();
  if(c.gear.some(gearDirty) && !confirm('撤销会放弃这些装备上未保存的修改，确认继续？')) return;
  const jobs=(GEAR_UNDO.get(c.inven)||[]).map(([i,o])=>[c.gear.find(g=>g.inven===i),
    {level:o.level,main:o.main,sub:o.sub,ranks:o.ranks.slice(0,o.sub.length)}]).filter(([g])=>g);
  return sendGearBatch(c,jobs,true);
}
