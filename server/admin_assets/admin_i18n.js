/* BD2 Self-Host Admin Console i18n (Chinese <-> English) */
(function (global) {
  'use strict';

  const LANG_KEY = 'bd2_ui_lang';

  function resolveInitialLang() {
    try {
      const qs = new URLSearchParams(global.location ? global.location.search : '');
      const qp = (qs.get('lang') || '').trim().toLowerCase();
      if (qp === 'en' || qp === 'zh') {
        try { global.localStorage.setItem(LANG_KEY, qp); } catch (e) {}
        return qp;
      }
    } catch (e) {}
    try {
      const saved = (global.localStorage.getItem(LANG_KEY) || '').trim().toLowerCase();
      if (saved === 'en' || saved === 'zh') return saved;
    } catch (e) {}
    const nav = String((global.navigator && global.navigator.language) || 'zh').toLowerCase();
    return nav.startsWith('zh') ? 'zh' : 'en';
  }

  let currentLang = resolveInitialLang();

  function getUiLang() {
    return currentLang;
  }

  function isEn() {
    return currentLang === 'en';
  }

  function setUiLang(lang) {
    currentLang = lang === 'en' ? 'en' : 'zh';
    try { global.localStorage.setItem(LANG_KEY, currentLang); } catch (e) {}
    return currentLang;
  }

  function toggleUiLang() {
    return setUiLang(isEn() ? 'zh' : 'en');
  }

  function T(zh, en) {
    return isEn() ? en : zh;
  }

  function uiLocale() {
    return isEn() ? 'en-US' : 'zh-CN';
  }

  // Exact static DOM text map (admin_ui.html -> English)
  const ADMIN_TEXT_EN = {
    'BD2 单机管理与运营控制台': 'BD2 Self-Host Admin & Live-Ops Console',
    'BD2 单机运营控制台': 'BD2 Admin Console',
    '加载中…': 'Loading…',
    '金币': 'Gold',
    '免费钻': 'Free Dia',
    '角色/服装': 'Chars/Costumes',
    '装备': 'Equips',
    '未领邮件': 'Unread Mail',
    '生效卡池': 'Active Banners',
    '生效活动': 'Active Events',
    '未登录': 'Signed out',
    '改密': 'Password',
    '退出': 'Logout',
    '刷新全部': 'Refresh All',
    '总览': 'Overview',
    '总览看板': 'Dashboard',
    '1屏': '1-view',
    '存档与玩家': 'Saves & Players',
    '存档槽位': 'Save Slots',
    '注册玩家': 'Players',
    '满练度工坊': 'Max Workshop',
    '装备编辑': 'Gear Editor',
    '装备编辑（仅限角色已穿戴的装备）': 'Gear Editor (equipped gear only)',
    '正在读取…': 'Loading…',
    '直接修改原装备，不会新增或删除。副词条在 +3 / +6 / +9 各开放一条。保存后需重新登录游戏才会显示。': 'Edits the piece in place; nothing is added or removed. Sub stats open at +3 / +6 / +9. Log in to the game again to see changes.',
    '邮件发放': 'Mail Delivery',
    'Live-Ops 运营': 'Live-Ops',
    '抽卡卡池': 'Gacha Banners',
    '限时活动': 'Events',
    '通行证与公告': 'Pass & Notices',
    '功能开放': 'Feature Unlocks',
    '调试': 'Debug',
    'GM 调试作弊': 'GM Cheats',
    '基线与快照': 'Baselines & Snapshots',
    'Live-Ops 改动即时持久化到': 'Live-Ops changes persist immediately to',
    '并在游戏请求时生效。': 'and apply on the next game request.',
    '邮件发放游戏内即时可领；切换存档槽位需': 'Mail is claimable immediately in-game; switching save slots requires',
    '重启客户端': 'restarting the client',
    '当前版本：检测中…': 'Version: checking…',
    '免费开源严禁倒卖（付费购得请退款）·': 'Free & open-source · No resale (refund if paid) ·',
    '官方仓库': 'Official Repo',
    '当前激活存档': 'Active Save',
    '管理槽位 →': 'Manage Slots →',
    'Owner / 店长名': 'Owner / Nickname',
    '所在包 / 操控模式': 'Pack / Control Mode',
    '金币 / 免费钻': 'Gold / Free Dia',
    '角色 · 服装 · 道具 · 装备': 'Chars · Costumes · Items · Equips',
    '解锁全部包': 'Unlock All Packs',
    '切换 / 重置档': 'Switch / Reset Save',
    '抽卡系统 (Live-Ops) · 生效卡池前瞻': 'Gacha System (Live-Ops) · Active Banners',
    '全部': 'All',
    '服装池': 'Costume',
    '专武池': 'Weapon',
    '配置': 'Configure',
    '卡池 →': 'Banners →',
    '启用抽卡': 'Enable Gacha',
    '模式': 'Mode',
    'table (真表+保底)': 'table (real rates + pity)',
    'fixed (固定角色)': 'fixed (fixed char)',
    '免费抽': 'Free Pulls',
    '卡池名称 / UP': 'Banner / Rate-Up',
    '类别': 'Category',
    '有效期至': 'Expires',
    '状态': 'Status',
    '快捷操作': 'Actions',
    '快捷邮件补给': 'Quick Mail Supply',
    '全品类发邮件 →': 'Full Mail Catalog →',
    '发免费钻': 'Send Dia',
    '发金币': 'Send Gold',
    '发特效药': 'Send Elixir',
    '发抽卡券': 'Send Tickets',
    '无需重启游戏，发送后直接在游戏内邮箱「全部领取」。': 'No restart needed — claim directly via in-game mailbox.',
    '限时活动排期摘要': 'Event Schedule Summary',
    '增删改活动 →': 'Manage Events →',
    '类型': 'Type',
    '活动名称': 'Event Name',
    '操作': 'Actions',
    '通行证 · 公告 · 全局开关': 'Passes · Notices · Global Overrides',
    '进入设置 →': 'Settings →',
    '激活通行证 / 免扣费': 'Active Passes / Free Buy',
    '公告模式 / 条目数': 'Notice Mode / Count',
    '全内容包': 'All Packs',
    '跟随server.json': 'Follow server.json',
    '全解锁': 'Unlock All',
    '按剧情': 'By Story',
    '商店0元购': 'Free Shop',
    '多存档槽位管理': 'Save Slot Management',
    '新建空白档': 'New Blank Save',
    '新建并切换': 'New & Switch',
    '重置当前存档': 'Reset Current Save',
    '刷新': 'Refresh',
    '槽位名称与状态': 'Slot Name & Status',
    '道具': 'Items',
    '注册玩家账号与联机进度一览': 'Registered Players & Progress',
    '0 个账号': '0 accounts',
    '刷新列表': 'Refresh List',
    '新建账号：': 'Create Account:',
    '普通玩家': 'Player',
    '管理员': 'Admin',
    '新建账号': 'Create Account',
    '用户名 / 角色名': 'Username / Display Name',
    '权限': 'Role',
    'OwnerIndex / 档号': 'OwnerIndex / Slot',
    '主线包': 'Story Pack',
    '角色 / 服装': 'Chars / Costumes',
    '金币 / 钻石': 'Gold / Diamonds',
    '最近登录': 'Last Login',
    '管理操作': 'Manage',
    '全品类邮件发放（游戏内邮箱即时领取，无需重启）': 'Mail Delivery (Claim In-Game Immediately, No Restart)',
    '刷新当前分类': 'Refresh Category',
    '全部子分类': 'All Subcategories',
    '全部品质': 'All Grades',
    '仅未拥有': 'Unowned Only',
    '子分类 / 品质': 'Subcategory / Grade',
    '名称 · 说明 / 持有状态': 'Name · Notes / Ownership',
    '数量': 'Qty',
    '待发邮件清单（多附件打包）': 'Mail Draft Cart (Multi-Attachment)',
    '0 项': '0 items',
    '清空': 'Clear',
    '附件名称': 'Attachment',
    '删': 'Del',
    '支持任意道具/服装/武器/货币混发一封': 'Mix items, costumes, weapons, and currencies in one mail',
    '一键投递本封邮件': 'Send Mail Cart',
    '常用补给快捷直达': 'Quick Supply Presets',
    '一键发邮': '1-Click Send',
    '免费钻 +3000': 'Free Dia +3000',
    '金币 +50000': 'Gold +50000',
    '天赋神药 +500': 'Talent Elixir +500',
    '抽卡券 +50': 'Pull Tickets +50',
    '希望粉末 +200': 'Powder of Hope +200',
    '米饭 +100': 'Cooked Rice +100',
    '手动高级自定义邮件（原始 Type / Id / Count）': 'Advanced Custom Mail (Raw Type / Id / Count)',
    '发送': 'Send',
    '全局抽卡控制': 'Global Gacha Settings',
    'table（真表+保底）': 'table (real rates + pity)',
    'fixed（固定角色）': 'fixed (fixed char)',
    '免费抽（不扣钻券）': 'Free Pulls (no cost)',
    '5★/UR倍率': '5★/UR Rate',
    'fixed角色Id': 'fixed CharId',
    '同步官方模板': 'Sync Official Templates',
    '保存全局抽卡设置': 'Save Gacha Settings',
    '提示：修改卡池排期（上架/下架/停用/延期）后需重新登录游戏（或重启客户端）生效；已轮换下架的旧卡池可能无横幅图或文案被官服复用，如需特定服装建议直接用「邮件发放」。': 'Note: Banner schedule changes require re-logging or restarting the game client. Rotated old banners may lack banner art or reuse official text; use Mail Delivery for specific costumes.',
    '已上架卡池排期': 'Active Banner Schedule',
    '全部状态': 'All Statuses',
    '仅生效': 'Active Only',
    '停用/过期': 'Disabled / Expired',
    '名称 / UP': 'Name / Rate-Up',
    '结束时间': 'End Time',
    '官方卡池目录 (': 'Official Banner Catalog (',
    '池)': 'banners)',
    '天数': 'Days',
    '首日免费': 'Free Day 1',
    '仅看有横幅图': 'With Banner Art',
    '名称 / UP 物品': 'Name / Rate-Up Item',
    '上架': 'Publish',
    '当前激活档 · 抽卡点数与大小保底状态调优': 'Active Save · Gacha Points & Pity Tuning',
    '设点数': 'Set Points',
    '清空保底': 'Reset Pity',
    '清空抽卡记录': 'Clear Gacha History',
    '活动体系管理': 'Event Management',
    '单功能活动排期 (EventSchedule)': 'Individual Events (EventSchedule)',
    '赛季大活动中心 (EventHub ·': 'Season Event Hub (EventHub ·',
    '套)': 'hubs)',
    '按官方 Define_EventType (0~25) 与 PackEventHubTable 管理活动全周期（新增/编辑/启停/延期/删除）': 'Manage full event lifecycle via official Define_EventType (0~25) and PackEventHubTable (create/edit/toggle/extend/delete)',
    '提示：修改活动或 EventHub 排期后需重新登录游戏生效。': 'Note: Re-login to the game after modifying Events or EventHub schedules.',
    '当前活动排期列表': 'Event Schedules',
    '+ 新建活动': '+ New Event',
    '全部类型': 'All Types',
    '官方活动定义目录 (全子表聚合)': 'Official Event Definitions',
    '活动定义名称': 'Definition Name',
    '加入排期': 'Add to Schedule',
    '新建活动排期（点击表格「编辑」可修改已有活动）': 'New Event Schedule (click Edit in table to modify)',
    '排期Id': 'Sched Id',
    '活动类型': 'Event Type',
    '启用 (IsActive)': 'Active (IsActive)',
    '开始': 'Start',
    '结束': 'End',
    '今天起 7 天': '7 Days from Now',
    '今天起 30 天': '30 Days from Now',
    '常驻 10 年': '10 Years (Permanent)',
    '重置为新建': 'Reset to New',
    '保存活动排期': 'Save Event',
    '当前大活动中心 (EventHubInfo)': 'Active Event Hubs (EventHubInfo)',
    '+ 新建 Hub': '+ New Hub',
    '大活动中心名称': 'Hub Name',
    '槽位': 'Slots',
    '官方 EventHub 目录 (PackEventHubTable)': 'Official EventHub Catalog (PackEventHubTable)',
    '活动中心名称 · 包含玩法槽位': 'Hub Name · Included Slots',
    '新建 / 编辑大活动中心排期 (EventHubDBInfo)': 'Create / Edit EventHub (EventHubDBInfo)',
    '玩法截止': 'Play End',
    '展示结束': 'Display End',
    '启用': 'Active',
    'SettingInfo (JSON: 绑定子活动槽位': 'SettingInfo (JSON: bind child event slots',
    '保存 EventHub': 'Save EventHub',
    '全局运行覆盖开关': 'Global Runtime Overrides',
    '全内容解锁': 'Unlock All Packs',
    '跟随 server.json': 'Follow server.json',
    '强制全解锁': 'Force Unlock All',
    '按剧情解锁': 'Unlock by Story',
    '村镇商店 0 元购': 'Free Village Shops',
    '保存开关': 'Save Overrides',
    '通行证激活配置 (PassInfo)': 'Battle Pass Activation (PassInfo)',
    'PassBuy 免扣费': 'Free PassBuy',
    '仅看已启用': 'Active Only',
    '保存勾选': 'Save Selection',
    '通行证名称': 'Pass Name',
    '游戏公告管理 (NoticeInfo)': 'In-Game Notices (NoticeInfo)',
    '官方模板 (template)': 'Official Template (template)',
    '自定义列表 (custom)': 'Custom List (custom)',
    '关闭显示 (empty)': 'Disabled (empty)',
    '切换模式': 'Apply Mode',
    '新增自定义公告（切换为 custom 模式时下发）': 'Add Custom Notice (served in custom mode)',
    '置顶': 'Pin',
    '新增': 'Add',
    '标题': 'Title',
    '全局 Live-Ops 门禁策略': 'Global Live-Ops Gate Policy',
    '全局开放全部常驻功能节点（覆盖所有存档，免通剧情）': 'Globally unlock all permanent feature gates (overrides all saves)',
    '月卡天数': 'Pass Days',
    '刷新状态': 'Refresh',
    '批量预设作用方式': 'Preset Scope',
    '当前档 · 发邮即时解锁（无需重启）': 'Current save · Mail unlock (instant)',
    '当前档 · 直写存档（需重登）': 'Current save · Direct write (re-login)',
    '全局 Live-Ops 覆盖（不改存档）': 'Global Live-Ops override (keep saves)',
    '核心功能全开(抽卡/活动/商店/小屋/公会等)': 'Unlock Core UI (Gacha/Events/Shop/MyRoom/Guild)',
    '全部内容包+狩猎场': 'All Packs + Hunting Grounds',
    '全部月卡签到': 'All Monthly Passes',
    '重置/按剧情解锁': 'Reset / By Story',
    '功能开放节点目录 (': 'Feature Gate Catalog (',
    '门禁 · ContentOpenTable)': 'gates · ContentOpenTable)',
    '核心功能 UI': 'Core UI',
    '内容包 Pack': 'Packs',
    '狩猎场': 'Hunting',
    '月卡与高级签到': 'Monthly Passes',
    '仅已生效': 'Active Only',
    '仅未解锁': 'Locked Only',
    '仅全局强开/强锁': 'Global Overrides',
    '分类': 'Category',
    '功能节点 · 原剧情解锁条件': 'Feature Gate · Story Requirement',
    '当前生效状态': 'Status',
    '当前档操作 / 全局策略': 'Save Actions / Global Policy',
    '满练度工坊（逐模块练度与进度直通）': 'Max Progression Workshop (Per-Module)',
    '正在确认目标存档…': 'Checking target save…',
    '执行前自动创建基线快照': 'Auto-create baseline snapshot before applying',
    '刷新进度': 'Refresh Status',
    '全选默认实用项': 'Select Default Preset',
    '一键执行已勾选模块': 'Apply Selected Modules',
    '请先退出游戏，完成后重登或重启客户端生效。模块勾选仅控制批量执行；独立执行只应用本卡选项。重复执行只补齐缺失进度。': 'Exit the game first, then re-login or restart after applying. Checkboxes control batch runs; Run applies only that card. Re-running fills only missing progress.',
    '全角色满练度': 'Max All Characters',
    '独立执行': 'Run',
    '补齐': 'Fill',
    '名角色': 'characters',
    '满星满级': 'Max Star & Level',
    '满天赋': 'Max Talent',
    '满羁绊 Lv.10': 'Bond Lv.10',
    '全觉醒与三槽刻印 Lv.10': 'Awaken & 3× Imprint Lv.10',
    '件服装 +5': 'costumes +5',
    '个潜能节点': 'potential nodes',
    '款至臻皮肤与配套大厅': 'prestige skins & lobbies',
    '件专属 UR IV +9 / SSS': 'exclusive UR IV +9 / SSS',
    '全货币体力': 'Max Currencies & AP',
    '核心货币': 'Core Currencies',
    '体力与挑战次数': 'AP & Entry Tickets',
    '玩法代币与生活货币': 'Mode Tokens & Life Coins',
    '保底档位': 'Floor Tier',
    '标准保底': 'Standard Floor',
    '奢华保底': 'Rich Floor',
    '覆盖': 'Covers',
    '种货币、体力与代币。余额高于保底值时保留原值，不重复累加。': 'currencies, AP, and tokens. Higher existing balances are kept without stacking.',
    '全实用道具': 'All Utility Items',
    '种核心材料与票券': 'core materials & tickets',
    '种料理与食谱': 'dishes & recipes',
    '种服装图样': 'costume patterns',
    '每种数量': 'Qty Each',
    '排除功能开关、任务道具、随机箱、过期券、历史活动币、Type=63 增益与 602 删除项。洗分券、改名券、食谱分别最多补至 99、10、1。': 'Excludes feature toggles, quest items, random boxes, expired tickets, legacy event coins, Type=63 buffs, and 602 removed items. Caps score/rename tickets and recipes at 99, 10, and 1.',
    '全顶级装备': 'Top-Tier Equipment',
    '种普通 UR IV': 'regular UR IV types',
    '每种普通 UR IV': 'Regular UR IV copies',
    '1 件': '1x',
    '2 件': '2x',
    '3 件': '3x',
    '件活动 UR III': 'event UR III items',
    '强化已有同款': 'Upgrade existing',
    '强化 +9，补齐主词条、3 条副词条与最高 Rank。专属装备与角色模块共用，不重复发放。': 'Enhances to +9 with main stat, 3 substats, and max Rank. Exclusive gear is shared with the roster module without duplicates.',
    '核心图鉴与 Buff': 'Collections & Buffs',
    '9 大图鉴共': '9 books totaling',
    '项': 'entries',
    '钓鱼图鉴': 'Fishing Collection',
    '生活图鉴': 'Life Collection',
    '图鉴解锁与实际持有取并集，增益不重复结算，不向背包添加低星装备。': 'Unions unlocked books with owned items without duplicating buffs or adding low-tier gear to inventory.',
    '独立外观收藏': 'Cosmetics Collection',
    '称号': 'Titles',
    '大厅/心契之约': 'Lobbies / Dating',
    '小屋家具': 'MyRoom Furniture',
    '奖杯': 'Trophies',
    '形象与动作': 'Avatars & Motions',
    '名片': 'ID Cards',
    '（海量物品）': '(many items)',
    '全模块开放与副玩法进度': 'Feature Unlocks & Side Modes',
    '开放': 'Unlock',
    '个门禁节点': 'feature gates',
    '张非隐藏卡带': 'visible packs',
    '扩容背包、仓库与预设槽': 'Expand bag, storage & preset slots',
    '账号 Lv.60': 'Account Lv.60',
    '可选直通 · 可能跳过剧情': 'Optional fast-track · may skip story',
    '餐厅 Lv.30 与全设施': 'Cafeteria Lv.30 & all facilities',
    '有缘之客': 'Fated Guests',
    '话 + 心契之约': 'episodes + dating rewards',
    '钓鱼 Lv.': 'Fishing Lv.',
    '(满级) 与船只、钓具': '(max) + boats & tackle',
    '生活全': 'All',
    '区块、技能、工具与': 'life chunks, skills, tools &',
    '件神器': 'artifacts',
    '跳过': 'Skip',
    '项引导': 'tutorials',
    '尚未执行。执行结果与基线快照 ID 将显示在此。': 'Not run yet. Results and baseline snapshot ID will appear here.',
    '格鲁菲餐厅调试 (Cafeteria Cheat)': 'Glupy Diner Debug (Cafeteria Cheat)',
    '当前领奖时间戳': 'Last Claim Timestamp',
    '已累计分钟 / NPC币': 'Accumulated Min / NPC Coin',
    '倒扣分钟': 'Rewind Minutes',
    '+60分': '+60m',
    '+360分': '+360m',
    '+1440分': '+1440m',
    '倒扣收益冷却': 'Rewind Reward Timer',
    '重置今日客人': 'Reset Daily Guests',
    '钓鱼指定鱼种 (Fishing Cheat)': 'Force Fish Species (Fishing Cheat)',
    '未锁定': 'Unlocked',
    '钓鱼等级 / 图鉴数': 'Fishing Lv / Collection',
    '当前咬钩 (`active_bite`)': 'Active Bite (`active_bite`)',
    '鱼种': 'Species',
    '持续锁定': 'Persist Lock',
    '锁定下一杆': 'Lock Next Cast',
    '立即触发咬钩': 'Trigger Bite Now',
    '取消锁定': 'Clear Lock',
    '生活建造与采集 (Life Cheat)': 'Life Build & Gather (Life Cheat)',
    '0 物件': '0 objects',
    '已解锁区块 / 物件': 'Unlocked Chunks / Objects',
    '上次刷新冷却时间': 'Last Regen Cooldown',
    '一键完成生活区建造倒计时并刷新采集点再生冷却。': 'Instantly complete building timers and refresh gathering cooldowns.',
    '一键瞬间完工': 'Finish All Builds',
    '立即刷新采集点': 'Refresh Gather Nodes',
    '战斗测试与恶魔城探针': 'Battle Test & Evil Castle Probe',
    '恶魔城关卡': 'Evil Castle Stage',
    '恶魔城探针 (EvilCastlePing)': 'Evil Castle Probe (EvilCastlePing)',
    '卡带ID': 'Pack ID',
    '结果': 'Result',
    '胜利 (1)': 'Win (1)',
    '失败 (2)': 'Loss (2)',
    '模拟战斗结算': 'Simulate Battle End',
    '暂无调试返回': 'No debug output yet',
    '客户端自定义日志 (ClientCustomLog)': 'Client Custom Log (ClientCustomLog)',
    '写入日志': 'Write Log',
    '时间': 'Time',
    '来源': 'Source',
    '服务端基线与快照管理（一键留档 / 还原）': 'Server Baselines & Snapshots (Backup / Restore)',
    '快照保存目录：server/state/backups（还原前自动备份）': 'Snapshot dir: server/state/backups (auto-backup before restore)',
    '同步最新官方模板': 'Sync Official Templates',
    '一键重置运营基线 (Live-Ops)': 'Reset Live-Ops Baseline',
    '包含数据库存档 (bd2.sqlite3)': 'Include database saves (bd2.sqlite3)',
    '保存为基线快照': 'Save Snapshot',
    '快照名称 / ID': 'Snapshot Name / ID',
    '创建时间': 'Created At',
    '内容范围': 'Contents',
    '大小': 'Size',
    '当前激活档 · v2 正规表快照': 'Active Save · v2 Normalized Snapshot',
    '导出 / 刷新': 'Export / Refresh',
    '复制 JSON': 'Copy JSON',
    '点击右上角「导出 / 刷新」加载当前存档完整 JSON 快照…': 'Click "Export / Refresh" to load the active save JSON snapshot…',
  };

  const ADMIN_ATTR_EN = {
    '搜索角色名': 'Search character',
    '切换当前管理的玩家账号视角': 'Switch managed player account view',
    '修改当前登录密码': 'Change current password',
    '退出登录并返回认证页': 'Sign out and return to login page',
    '重新拉取全部状态': 'Reload all data',
    '免费钻数量': 'Free diamond quantity',
    '金币数量': 'Gold quantity',
    '天赋特效药数量': 'Talent elixir quantity',
    '抽卡券数量': 'Pull ticket quantity',
    '新空白存档名称，例如：重走剧情测试档': 'New save name, e.g. Story Replay Test',
    '用户名 (3~32位英文/数字)': 'Username (3-32 letters/digits)',
    '游戏昵称 (可选)': 'Display name (optional)',
    '密码 (至少4位)': 'Password (min 4 chars)',
    '搜名称 / 角色 / 说明 / Type / Id': 'Search name / char / desc / Type / Id',
    '邮件标题（留空自动生成）': 'Mail title (auto if blank)',
    '正文备注（可选）': 'Message note (optional)',
    '邮件标题（可选）': 'Mail title (optional)',
    '从最新官方模板同步卡池排期/活动/EventHub/通行证/公告，保留你的免费抽与全局开关': 'Sync banners, events, EventHub, passes, and notices from official templates while keeping free pulls and global toggles',
    '搜名称/Id': 'Search name/Id',
    '隐藏已被官服替换为 dummy 紫红占位图的归档旧池': 'Hide archived banners whose official banner art is replaced with dummy placeholders',
    '搜角色/武器/GroupId': 'Search char/weapon/GroupId',
    '从最新官方模板同步卡池排期/活动/EventHub/通行证/公告，保留你的个性化开关': 'Sync banners, events, EventHub, passes, and notices from official templates while keeping your custom toggles',
    '搜活动名/Id/EventId': 'Search event/Id/EventId',
    '搜名称 / EventId': 'Search name / EventId',
    '留空自动分配': 'Auto-assign if blank',
    '对应子表Id': 'Sub-table Id',
    '搜 Hub 名称 / Uid / HubId': 'Search Hub name / Uid / HubId',
    '搜名称 / HubId / 槽位内容': 'Search name / HubId / slots',
    '搜通行证名/Id': 'Search pass name/Id',
    '公告标题': 'Notice title',
    '正文内容': 'Notice content',
    '搜功能名 / TicketId / 解锁条件': 'Search feature / TicketId / requirement',
    '输入自定义测试日志...': 'Enter custom test log...',
    '从最新官方模板同步卡池/活动/EventHub/通行证/公告，保留你的免费抽/全局开关等个性化配置（同步前自动备份）': 'Sync banners/events/EventHub/passes/notices from latest official templates while preserving custom toggles (auto-backup first)',
    '将 live_ops.json 还原至默认纯净基线，不改动玩家存档': 'Reset live_ops.json to default clean baseline without touching player saves',
    '基线名称，如：纯净初始基线': 'Snapshot name, e.g. Clean Baseline',
    '备注说明（可选）': 'Note (optional)',
  };

  // Mail catalog main & subcategory labels (server/gamedata/catalogs.py)
  const MAIL_CAT_EN = {
    '角色服装': 'Costumes',
    '全部服装': 'All Costumes',
    '武器装备': 'Equipment',
    '全部装备': 'All Equipment',
    '专属装备': 'Exclusive Gear',
    '普通装备': 'Regular Gear',
    '货币体力': 'Currencies & AP',
    '全部货币': 'All Currencies',
    '核心货币': 'Core Currencies',
    '体力票券': 'AP & Tickets',
    '玩法代币': 'Mode Tokens',
    '道具材料': 'Items & Materials',
    '全部道具材料': 'All Materials',
    '抽卡与兑换券': 'Pull & Exchange Tickets',
    '史莱姆与技能书': 'Slimes & Skill Books',
    '潜能圣石与魔石': 'Potential Crystals',
    '强化精炼与活动素材': 'Upgrade & Event Mats',
    '强化精炼与素材': 'Upgrade & Crafting Mats',
    '服装图样': 'Costume Patterns',
    '特殊使用道具': 'Special Usables',
    '料理食谱': 'Food & Recipes',
    '全部料理食谱': 'All Food & Recipes',
    '成品料理': 'Dishes',
    '料理食材': 'Ingredients',
    '随机/自选箱': 'Boxes & Selectors',
    '全部宝箱': 'All Boxes',
    '背包可开/自选箱': 'Openable / Selector Box',
    '直接开启支援箱': 'Instant Support Box',
    '皮肤装扮': 'Cosmetics',
    '全部装扮': 'All Cosmetics',
    '至臻皮肤': 'Prestige Skin',
    '玩家称号': 'Title',
    '大厅背景/特别视频': 'Lobby BG / Special Video',
    '大厅背景/视频': 'Lobby BG / Video',
    '小屋家具': 'MyRoom Furniture',
    '小屋奖杯': 'MyRoom Trophy',
    '形象外观': 'Avatar Look',
    '形象动作': 'Avatar Motion',
    '形象角色': 'Avatar Character',
    '形象套装': 'Avatar Set',
    '名片装扮': 'ID Card Deco',
    '票券与其他': 'Tickets & Others',
    '全部其他': 'All Others',
    '玩法/内容包解锁券': 'Feature / Pack Ticket',
    '图鉴收藏物': 'Collection Item',
    '任务道具': 'Quest Item',
    '钓鱼竿与渔具': 'Rods & Tackle',
    '钓鱼竿': 'Fishing Rod',
    '渔具道具': 'Fishing Tackle',
    '生活系统道具': 'Life System Item',
    '领地建筑': 'Life Building',
    '生活魔力神器': 'Life Artifact',
    '全部': 'All',
  };

  const QUALITY_EN = {
    'I普通': 'I Common',
    'II高级': 'II Rare',
    'III顶级': 'III Epic',
    'IV传说': 'IV Legend',
  };

  // Event types (server/gamedata/world.py EVENT_TYPE_META 0..25)
  const EVENT_TYPE_EN = {
    '常驻签到': 'Always Attendance',
    '限时签到': 'Limited Attendance',
    '世界增益': 'World Buff',
    '季度增益': 'Season Buff',
    '活动任务': 'Event Mission',
    '通行证': 'Battle Pass',
    '额外掉落': 'Bonus Drop',
    '代币兑换': 'Coin Exchange',
    '活动内容包': 'Event Pack',
    '活动战斗': 'Event Battle',
    '活动剧情': 'Event Story',
    '活动小游戏': 'Event Mini-Game',
    '棋盘掷骰': 'Board Dice',
    '宾果小游戏': 'Bingo Mini-Game',
    '失落金币': 'Lost Coin',
    '活动商店': 'Event Shop',
    '阶梯抽卡': 'Step-Up Gacha',
    '拼图活动': 'Puzzle Event',
    '体能消耗': 'Charge Cost',
    '轮盘小游戏': 'Roulette Mini-Game',
    '策略宾果': 'Tactics Bingo',
    '野外刷新': 'Field Spawn',
    '烟花活动': 'Fireworks Event',
    '角色人气投票': 'Popularity Vote',
    '好感特别剧情': 'Bond Special Ep',
    '玩家激活内容': 'Active Content',
  };

  // ContentOpen group labels (server/gamedata/catalogs.py CONTENT_OPEN_GROUP_META)
  const UNLOCK_GROUP_EN = {
    '内容包(Pack)': 'Pack',
    '内容包 Pack': 'Packs',
    '狩猎场': 'Hunting Grounds',
    '抽卡系统': 'Gacha System',
    '限时活动入口': 'Events Entry',
    '商店入口': 'Shop Entry',
    '魔兽追踪者': 'Fiend Hunter',
    '月卡与高级签到': 'Monthly Passes',
    '狩猎派遣': 'Hunting Dispatch',
    '我的小屋': 'My Room',
    '公会系统': 'Guild System',
    '救赎之塔(肉鸽)': 'Tower of Salvation',
    '格鲁菲餐厅(约会)': 'Glupy Diner (Dating)',
    '钓鱼捕鱼笼': 'Fishing & Trap',
    '策略宾果': 'Tactics Bingo',
    '角色人气投票': 'Popularity Vote',
    '亲密度系统': 'Affinity System',
    '奇幻广场领地': 'Fantasy Plaza',
    '核心功能 UI': 'Core UI',
  };

  // Messages passed inline from admin_ui.html onclick handlers
  const INLINE_MSG_EN = {
    '已解锁全部内容包': 'All content packs unlocked',
    '免费钻': 'Free Diamonds',
    '金币': 'Gold',
    '天赋特效药': 'Talent Elixir',
    '抽卡券': 'Pull Tickets',
    '补给：免费钻石 x3000': 'Supply: Free Diamonds x3000',
    '补给：金币 x50000': 'Supply: Gold x50000',
    '补给：天赋神药 x500': 'Supply: Talent Elixir x500',
    '补给：抽抽乐券 x50': 'Supply: Pull Tickets x50',
    '补给：希望粉末 x200': 'Supply: Powder of Hope x200',
    '补给：米饭 x100': 'Supply: Cooked Rice x100',
    '已一键完成生活建筑建造': 'All life buildings finished',
    '已刷新全部采集点冷却': 'All gathering nodes refreshed',
    '已清空客户端自定义日志': 'Client custom logs cleared',
  };

  function trMailCatLabel(label) {
    if (!isEn() || !label) return String(label || '');
    const s = String(label);
    if (MAIL_CAT_EN[s]) return MAIL_CAT_EN[s];
    const m = s.match(/^★(\d+)\s*服装$/);
    if (m) return `★${m[1]} Costume`;
    return s;
  }

  function trQualityLabel(q) {
    if (!isEn() || !q) return String(q || '');
    return QUALITY_EN[String(q)] || String(q);
  }

  function trEventTypeLabel(label) {
    if (!isEn() || !label) return String(label || '');
    return EVENT_TYPE_EN[String(label)] || String(label);
  }

  function trUnlockGroupLabel(label) {
    if (!isEn() || !label) return String(label || '');
    const s = String(label);
    if (UNLOCK_GROUP_EN[s]) return UNLOCK_GROUP_EN[s];
    const m = s.match(/^功能组\s*(\d+)$/);
    if (m) return `Group ${m[1]}`;
    return s;
  }

  function trMsg(msg) {
    if (!isEn() || !msg) return String(msg || '');
    return INLINE_MSG_EN[String(msg)] || String(msg);
  }

  const origTextMap = new WeakMap();
  const origAttrMap = new WeakMap();
  const CJK_RE = /[\u4e00-\u9fff]/;
  const SKIP_TEXT_IDS = new Set([
    'topSlotPill', 'authUserPill', 'updateBadge', 'sideVerHint', 'ovOwner', 'ovPack',
    'ovNoticePreview', 'usersCountBadge', 'mailResultCount', 'mailCartCount',
    'progTargetHint', 'progLastResult', 'progWarnings', 'baselineDirHint', 'raw',
    'chActionResult', 'chFishLockBadge', 'chFishBite', 'chLifeCnt', 'chLifeStat',
    'chLifeRegen', 'chEcPoint', 'chCafMins', 'chCafTime', 'chFishLv',
    'gachaStateBrief', 'gachaState', 'unlockStats', 'evFormTitle', 'evFormEditing',
    'hubFormTitle', 'hubFormEditing', 'ovGachaMeta', 'ovPassStat', 'ovNoticeStat',
    'reset-result',
  ]);
  const SKIP_TAGS = new Set(['SCRIPT', 'STYLE', 'CODE', 'PRE']);

  function shouldSkipTextNode(node) {
    let p = node.parentElement;
    while (p) {
      if (SKIP_TAGS.has(p.tagName)) return true;
      if (p.id && SKIP_TEXT_IDS.has(p.id)) return true;
      if (p.tagName === 'TBODY') return true;
      if (p.classList && p.classList.contains('prog-stats')) return true;
      if (p.id === 'evType' || p.id === 'evTypeFilter' || p.id === 'evDefTypeFilter' || p.id === 'mailSubFilter' || p.id === 'targetUserSel' || p.id === 'chFishSelect') {
        return true;
      }
      if (p.id === 'mailCatTabs' || p.id === 'gbCatChips' || p.id === 'gcCatChips' || p.id === 'unlockCatChips') {
        return true;
      }
      p = p.parentElement;
    }
    return false;
  }

  function applyAdminStaticI18n() {
    if (!global.document || !global.document.body) return;
    const en = isEn();
    global.document.documentElement.lang = en ? 'en' : 'zh-CN';
    global.document.title = T('BD2 单机管理与运营控制台', 'BD2 Self-Host Admin & Live-Ops Console');

    // Walk text nodes
    const walker = global.document.createTreeWalker(global.document.body, 4 /* NodeFilter.SHOW_TEXT */);
    let node;
    while ((node = walker.nextNode())) {
      if (shouldSkipTextNode(node)) continue;
      if (!origTextMap.has(node)) {
        const raw = node.nodeValue;
        const trimmed = raw.trim();
        if (trimmed && CJK_RE.test(trimmed)) {
          const lead = raw.slice(0, raw.indexOf(trimmed));
          const tail = raw.slice(raw.indexOf(trimmed) + trimmed.length);
          origTextMap.set(node, { raw, trimmed, lead, tail });
        } else {
          continue;
        }
      }
      const rec = origTextMap.get(node);
      if (!rec) continue;
      if (en && ADMIN_TEXT_EN[rec.trimmed]) {
        node.nodeValue = rec.lead + ADMIN_TEXT_EN[rec.trimmed] + rec.tail;
      } else {
        node.nodeValue = rec.raw;
      }
    }

    // Walk attributes (placeholder, title, aria-label)
    const els = global.document.body.querySelectorAll('[placeholder],[title],[aria-label]');
    els.forEach((el) => {
      if (el.id === 'btnToggleLang' || el.id === 'updateBadge') return;
      if (el.closest('tbody')) return;
      let rec = origAttrMap.get(el);
      if (!rec) {
        rec = {};
        let hasAny = false;
        for (const attr of ['placeholder', 'title', 'aria-label']) {
          const val = el.getAttribute(attr);
          if (val && CJK_RE.test(val)) {
            rec[attr] = val;
            hasAny = true;
          }
        }
        if (!hasAny) return;
        origAttrMap.set(el, rec);
      }
      for (const attr of Object.keys(rec)) {
        const orig = rec[attr];
        el.setAttribute(attr, en ? (ADMIN_ATTR_EN[orig] || orig) : orig);
      }
    });

    const btn = global.document.getElementById('btnToggleLang');
    if (btn) {
      btn.textContent = en ? '中文' : 'EN';
      btn.title = en ? '切换界面为简体中文' : 'Switch UI to English';
    }
  }

  global.BD2_I18N = {
    LANG_KEY,
    getUiLang,
    isEn,
    setUiLang,
    toggleUiLang,
    T,
    uiLocale,
    applyAdminStaticI18n,
    trMailCatLabel,
    trQualityLabel,
    trEventTypeLabel,
    trUnlockGroupLabel,
    trMsg,
    ADMIN_TEXT_EN,
    ADMIN_ATTR_EN,
  };
  global.T = T;
  global.isEn = isEn;
})(typeof window !== 'undefined' ? window : globalThis);
