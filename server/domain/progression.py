"""满练度工坊：按账号补齐目标状态，不触发重复奖励或自动兑换。"""
from __future__ import annotations

from collections import defaultdict

import gamedata
import live_ops
import store
from domain import baseline as baseline_dom
from domain import economy, side_fishing_ib, side_life, singleplayer_qol, social_life, world_quest
from store import repo
from store.repos import account_repo, economy_repo, roster_repo, world_repo
from store.uow import UnitOfWork, _depth_of


def _strict_int(val, name: str) -> int:
    if isinstance(val, bool) or not isinstance(val, (int, str)):
        raise ValueError(f'{name} 必须为整数')
    if isinstance(val, str):
        s = val.strip()
        if not s or (s.startswith(('+', '-')) and not s[1:].isdigit()) or (not s.startswith(('+', '-')) and not s.isdigit()):
            raise ValueError(f'{name} 必须为整数')
        return int(s)
    return int(val)


def _opt_bool(opts: dict, key: str, default: bool = False) -> bool:
    if key not in opts:
        return default
    val = opts[key]
    if not isinstance(val, bool):
        raise ValueError(f'{key} 必须为布尔值')
    return val


def _raise_to(row: dict, key: str, target: int) -> None:
    row[key] = max(int(row.get(key) or 0), target)


def _expand_slots(account_id: int, **targets: int) -> None:
    profile = account_repo.get_profile(account_id)
    extra = dict(profile['extra_user'])
    for field, target in targets.items():
        _raise_to(extra, field, target)
    if extra != profile['extra_user']:
        account_repo.upsert_profile(account_id, {**profile, 'extra_user': extra})


def _ensure_item(account_id: int, kind: int, iid: int, target: int, *,
                 first_counts: dict | None = None) -> bool:
    current = economy_repo.item_count(account_id, kind, iid)
    if current >= target:
        return False
    # 旧档可能分栈：item_count 求和，但 set_item_count 仅更新首行。
    if current:
        if first_counts is None:
            first_counts = {}
        if not first_counts:
            for it in economy_repo.list_items(account_id):
                first_counts.setdefault((it['Type'], it.get('Id', 0)), it['Count'])
        target -= current - first_counts[kind, iid]
    economy_repo.set_item_count(account_id, kind, iid, target,
                                default_inven_fn=lambda: account_repo.next_inven_index(account_id))
    return True


def _ensure_max_equips(account_id: int, equip_ids: list[int], *, copies: int = 1,
                       upgrade_existing: bool = True) -> dict:
    def _max_base(eid, existing_base=None):
        erow = gamedata.equip_row(eid)
        if not erow:
            raise ValueError(f'未知装备: {eid}')
        base = gamedata.ensure_equip_base(existing_base, eid)
        _raise_to(base, 'Level', int(erow.get('MaxLevel') or 9))
        for key in ('MainOption', 'SubOption'):
            old = base[key]
            slots = []
            for i, group in enumerate(erow.get(key + 'GroupId') or []):
                gid = int(group)
                opt = old[i] if i < len(old) else None
                if not (isinstance(opt, dict) and int(opt.get('GroupId') or 0) == gid
                        and gamedata.equip_option_valid(gid, int(opt.get('Id') or 0))):
                    opt = gamedata.roll_equip_option(gid)
                if not opt:
                    raise ValueError(f'装备 {eid} 缺少词条组 {gid}')
                slots.append(opt)
            base[key] = slots
        base['Rank'] = gamedata.equip_max_ranks(int(erow.get('RankGroupId') or 0),
                                                 sub_count=len(base['SubOption']))
        return base

    with UnitOfWork(account_id):
        equips = economy_repo.list_equips(account_id)
        grouped = defaultdict(list)
        for eq in equips:
            grouped[eq['BaseInfo']['Id']].append(eq)
        upgraded = created = 0
        for eid in dict.fromkeys(equip_ids):
            owned = grouped[eid]
            if upgrade_existing:
                for eq in owned:
                    base = _max_base(eid, eq['BaseInfo'])
                    if base != eq['BaseInfo']:
                        economy_repo.upsert_equip(account_id, {**eq, 'BaseInfo': base})
                        upgraded += 1
            for _ in range(copies - len(owned)):
                economy_repo.upsert_equip(account_id, {
                    'InvenIndex': account_repo.next_inven_index(account_id), 'BaseInfo': _max_base(eid),
                })
                created += 1
        total = len(equips) + created
        _expand_slots(account_id, EquipSlot=max(500, total + 100), EquipStorageSlot=200)
        return {'upgraded': upgraded, 'created': created, 'total_after': total}


def _ensure_prestige(account_id: int) -> int:
    original = repo.get_section(account_id, 'prestige:skins') or {}
    skins = dict(original)
    for row in gamedata.prestige_skin_rows():
        sid = int(row['Id'])
        skins[str(sid)] = {
            'IsSet': False, 'TimeValue': economy._now_ms(), **(skins.get(str(sid)) or {}),
            'CostumeId': int(row['CostumeId']), 'CostumeDesignId': sid,
        }
        _ensure_item(account_id, 45, sid, 1)
    if skins != original:
        repo.save_section(account_id, 'prestige:skins', skins)
    economy.sync_prestige_skin_lobby_items(account_id)
    return len(skins) - len(original)


def max_roster(account_id: int, options: dict | None = None) -> dict:
    opts = options or {}
    with UnitOfWork(account_id):
        account = account_repo.get_account_by_id(account_id)
        if not account:
            raise ValueError(f'账号不存在: {account_id}')
        owner = int(account['owner_index'])
        chars = {}
        temporary = set()
        for ch in roster_repo.list_chars(account_id):
            if ch.get('Type') == 1 or gamedata.is_temp_char(ch['Id']):
                temporary.add(ch['InvenIndex'])
                continue
            chars[gamedata.unique_char_id(ch['Id'])] = ch
        costumes = {co['Id']: co for co in roster_repo.list_costumes(account_id)
                    if co.get('UseChar') not in temporary and co.get('Type') != 1}
        # 延迟写入，确保双向绑定完成后才保存；只写发生变化的行。
        before_chars = {uid: dict(ch) for uid, ch in chars.items()}
        before_costumes = {cid: dict(co) for cid, co in costumes.items()}
        original = repo.get_section(account_id, 'roster:awake') or {}
        awake = dict(original)

        def add_costume(cid: int, ch: dict | None) -> None:
            co = costumes.get(cid)
            if not co:
                co = costumes[cid] = {'InvenIndex': account_repo.next_inven_index(account_id),
                                      'Id': cid, 'Level': 0, 'UseChar': 0, 'TimeValue': economy._now_ms()}
            if ch and not ch.get('UseCostume') and not co.get('UseChar'):
                ch['UseCostume'] = co['InvenIndex']
                co['UseChar'] = ch['InvenIndex']

        for uid in gamedata.playable_unique_char_ids():
            ch = chars.get(uid)
            if not ch:
                if not opts.get('chars', True):
                    continue
                base = gamedata.base_char_for_unique(uid)
                if not base or int(base.get('Type') or 0) == 1:
                    continue
                default = int(base['DefaultCostumeId'])
                ch = chars[uid] = economy._build_char_db(account_id, int(base['Id']), 0, default, base)
                add_costume(default, ch)
            if opts.get('level_star', True):
                cid = ch['Id'] = gamedata.char_max_star_id(ch['Id'])
                _raise_to(ch, 'Level', gamedata.max_level_for_char(cid))
                ch.pop('Exp', None)  # 仓储缺省写入 0，读取时省略 0。
            if opts.get('talent', True):
                _raise_to(ch, 'TalentLevel', gamedata.char_max_talent_level(ch['Id']))
            if opts.get('solidarity', True):
                _raise_to(ch, 'SolidarityReward', gamedata.solidarity_max_level())
            if opts.get('awake_imprint', True):
                ch['IsAwake'] = True
                entry = dict(awake.get(str(uid)) or {})
                entry.update(UniqueCharId=uid, OwnerIndex=owner, IsAwake=True)
                for i, cap in enumerate(gamedata.char_imprint_max_levels(uid), 1):
                    _raise_to(entry, f'ImprintSlot{i}Level', cap)
                awake[str(uid)] = entry

        for row in gamedata.playable_costumes():
            cid = int(row['CostumeId'])
            if opts.get('costumes', True):
                if cid not in costumes:
                    add_costume(cid, chars.get(row['UniqueCharId']))
                _raise_to(costumes[cid], 'Level', int(row.get('MaxLevel') or 5))
            if opts.get('potential', True) and cid in costumes:
                co = costumes[cid]
                group = int((gamedata.costume_row(cid) or {}).get('CostumeNodeGroupId') or cid)
                nodes = set(map(int, co.get('PotentialId') or []))
                co['PotentialId'] = sorted(nodes.union(gamedata.costume_node_ids(group)))

        changed_costumes = 0
        for cid, co in costumes.items():
            if co != before_costumes.get(cid):
                roster_repo.upsert_costume(account_id, co)
                changed_costumes += 1
        if awake != original:
            repo.save_section(account_id, 'roster:awake', awake)
        result = {'chars': 0, 'costumes': changed_costumes}
        if opts.get('prestige_skins', True):
            result['prestige_skins'] = _ensure_prestige(account_id)
        if opts.get('exclusive_equips', True):
            upgrade_existing = opts.get('upgrade_existing', True)
            if not isinstance(upgrade_existing, bool):
                raise ValueError('upgrade_existing 必须为布尔值')
            result['exclusive_equips'] = _ensure_max_equips(
                account_id,
                gamedata.progression_equip_catalog()['exclusive'],
                upgrade_existing=upgrade_existing,
            )
        if opts.get('level_star', True):
            from domain import roster as roster_dom
            hp_ctx = roster_dom._hp_calc_context(account_id)
            for uid in gamedata.playable_unique_char_ids():
                ch = chars.get(uid)
                if ch is not None:
                    _raise_to(ch, 'Hp', roster_dom.calc_char_max_hp(account_id, ch, ctx=hp_ctx))
        changed_chars = 0
        for uid, ch in chars.items():
            if ch != before_chars.get(uid):
                roster_repo.upsert_char(account_id, ch)
                changed_chars += 1
        result['chars'] = changed_chars
        return result


def max_currencies(account_id: int, options: dict | None = None) -> dict:
    opts = options or {}
    preset = opts.get('preset', 'standard')
    if preset not in ('standard', 'rich'):
        raise ValueError('preset 必须为 standard 或 rich')
    rich = preset == 'rich'
    gold = 1_500_000_000 if rich else 999_999_999
    large = 9_999_999 if rich else 999_999
    coin = 999_999 if rich else 99_999
    ap = 99_999 if rich else 9_999
    with UnitOfWork(account_id):
        profile = account_repo.get_profile(account_id)
        extra = dict(profile['extra_user'])
        balances = {}
        if opts.get('core', True):
            for kind, field in economy.PROFILE_CURRENCY_COL.items():
                target = {4: gold, 20: coin}.get(kind, large)
                value = max(int(profile.get(field) or 0), target)
                if kind in (3, 4):
                    value = max(value, economy_repo.item_count(account_id, kind, 0))
                    _ensure_item(account_id, kind, 0, value)
                balances[field] = value
        for kind, field in economy.EXTRA_USER_CURRENCY_FIELD.items():
            if kind in (22, 68):
                category = 'core'
            elif 'Ap' in field or field.startswith('PvpTicket'):
                category = 'ap'
            else:
                category = 'coin'
            if not opts.get(category, True):
                continue
            target = ap if category == 'ap' else coin
            if kind == 40:
                target = max(target, economy_repo.item_count(account_id, 40, 0))
                economy_repo.delete_item(account_id, 40, 0)
            _raise_to(extra, field, target)
        if extra != profile['extra_user'] or any(profile.get(k) != v for k, v in balances.items()):
            account_repo.upsert_profile(account_id, {**profile, **balances, 'extra_user': extra})
        if opts.get('coin', True):
            for load, field, add in ((side_life._life_state, 'coin', side_life.add_life_coin),
                                     (side_life._la_state, 'mana_crystal', side_life.add_mana_crystal)):
                current = int(load(account_id)[field])
                if current < coin:
                    current = add(account_id, coin - current)
                balances['life_coin' if field == 'coin' else field] = current
        return {'preset': preset, 'balances': balances, 'extra_user': extra}


def max_items(account_id: int, options: dict | None = None) -> dict:
    opts = options or {}
    count = max(1, min(99_999, _strict_int(opts.get('count', 9999), 'count')))
    catalog = gamedata.progression_item_catalog()
    groups = {'core': opts.get('core_materials', True), 'food': opts.get('food_and_recipes', False),
              'patterns': opts.get('costume_patterns', False)}
    with UnitOfWork(account_id):
        changed = 0
        first_counts = {}
        for group, enabled in groups.items():
            if not enabled:
                continue
            for row in catalog[group]:
                kind = row['Type']
                target = min(count, row['DefaultCount']) if kind in (7, 14, 69) else count
                changed += _ensure_item(account_id, kind, row['Id'], target, first_counts=first_counts)
        total = len(economy_repo.list_items(account_id))
        _expand_slots(account_id, InvenSlot=max(100, total + 100))
        return {'changed': changed, 'total_after': total}


def max_equips(account_id: int, options: dict | None = None) -> dict:
    opts = options or {}
    catalog = gamedata.progression_equip_catalog()
    result = {}
    with UnitOfWork(account_id):
        for group, ids in catalog.items():
            if not opts.get(group, group != 'regular_ur3'):
                continue
            copies = 1
            if group == 'regular_ur4':
                copies = max(1, min(3, _strict_int(opts.get('regular_ur4_copies', 1), 'regular_ur4_copies')))
            upgrade_existing = opts.get('upgrade_existing', True)
            if not isinstance(upgrade_existing, bool):
                raise ValueError('upgrade_existing 必须为布尔值')
            result[group] = _ensure_max_equips(account_id, ids, copies=copies,
                                               upgrade_existing=upgrade_existing)
    return result


def _merge_ids(state: dict, key: str, ids) -> None:
    state[key] = sorted(set(map(int, state.get(key) or ())).union(ids))


def _save_changed(account_id: int, section: str, state: dict) -> bool:
    if state == repo.get_section(account_id, section):
        return False
    repo.save_section(account_id, section, state)
    return True


def max_pictorial(account_id: int, options: dict | None = None) -> dict:
    opts = options or {}
    result = {}
    with UnitOfWork(account_id):
        if opts.get('core_books', True):
            section = singleplayer_qol.SEC_PICTORIAL_UNLOCKED
            books = dict(repo.get_section(account_id, section) or {})
            for group, rows in gamedata.pictorial_book_entries().items():
                if group != 'costume':
                    _merge_ids(books, group, (int(r['Id']) for r in rows if int(r.get('Id') or 0) > 0))
                    continue
                levels = dict(books.get(group) or {})
                for row in rows:
                    eid = int(row.get('Id') or 0)
                    if eid > 0:
                        _raise_to(levels, str(eid), max(map(int, row.get('EnhanceValue') or []), default=0))
                books[group] = levels
            result['core_books'] = _save_changed(account_id, section, books)
        if opts.get('fishing_collection', True):
            fish = side_fishing_ib._fish_state(account_id)
            now = economy._now_ms()
            for row in gamedata.fishing_fish_rows():
                fid = int(row['Id'])
                entry = fish['collections'].setdefault(str(fid), {})
                low = int(row.get('MinSize') or 1)
                entry['FishId'] = fid
                entry['MinSize'] = min(int(entry.get('MinSize') or low), low)
                _raise_to(entry, 'MaxSize', int(row.get('MaxSize') or low))
                entry['CreateTime'] = min(int(entry.get('CreateTime') or now), now)
            result['fishing_collection'] = _save_changed(account_id, side_fishing_ib.SEC_FISHING, fish)
        if opts.get('life_collection', True):
            life = side_life._life_state(account_id)
            _merge_ids(life, 'collections', gamedata.life_unlock_catalog()['collection_ids'])
            result['life_collection'] = _save_changed(account_id, side_life.SEC_LIFE, life)
    return result


def max_cosmetics(account_id: int, options: dict | None = None) -> dict:
    opts = options or {}
    catalog = gamedata.progression_cosmetic_catalog()
    result = {}
    with UnitOfWork(account_id):
        for group, rows in catalog.items():
            if opts.get(group, group != 'idcards'):
                result[group] = sum(_ensure_item(account_id, r['Type'], r['Id'], 1) for r in rows)
        items = economy_repo.list_items(account_id)
        if opts.get('trophies', True):
            trophies = dict(repo.get_section(account_id, 'myroom:trophies') or {})
            for it in items:
                if it['Type'] != 28 or it['Count'] <= 0:
                    continue
                tid = int(it['Id'])
                entry = trophies.setdefault(str(tid), {})
                entry['Id'] = tid
                entry['InvenIndex'] = it.get('InvenIndex') or entry.get('InvenIndex', 0)
                for key in ('ContentsType', 'Season', 'UseCount'):
                    entry.setdefault(key, 0)
            _save_changed(account_id, 'myroom:trophies', trophies)
        _expand_slots(account_id, InvenSlot=len(items) + 100)
    return result


def _ticket_nodes() -> list[int]:
    # 多个门禁节点共用同一票据；节点按行统计，发放按 TicketId 去重。
    return [int(r['TicketId']) for r in gamedata.content_open_catalog() if int(r.get('TicketId') or 0) > 0]


def _ticket_overrides(config: dict) -> tuple[set[int], list[int]]:
    opened = set(map(int, config.get('force_open_tickets') or []))
    locked = set(map(int, config.get('force_lock_tickets') or []))
    if config.get('unlock_all_features'):
        opened.update(gamedata.content_open_preset_tickets('all_permanent'))
    return opened, sorted(locked - opened)


def _unlock_tickets(account_id: int) -> int:
    owned = {it['Id']: int(it.get('ExpiryTime') or 0) for it in economy_repo.list_items(account_id)
             if it['Type'] == 19 and it['Count'] > 0}
    timed = gamedata.content_open_timed_tickets()
    # 以天为续期粒度，避免重复调用不断改写到期毫秒及 updated_at。
    threshold = economy._now_ms() + 364 * 86_400_000
    pending = [tid for tid in sorted(set(_ticket_nodes()))
               if owned.get(tid, 0) < (threshold if tid in timed else economy.SENTINEL_EXPIRY)]
    if pending:
        economy.set_account_content_tickets(account_id, pending, True, days=365)
    return len(pending)


def _pack_ids() -> set[int]:
    return {int(pid) for pid, row in gamedata._pack_table().items()
            if 0 < int(pid) < 10000 and not row.get('PackHide')}


def _unlock_profile(account_id: int, opts: dict) -> None:
    original = account_repo.get_profile(account_id)
    profile = dict(original)
    extra = profile['extra_user'] = dict(original['extra_user'])
    if opts.get('expand_slots', True):
        for key in ('preset_slot', 'guild_raid_preset_slot'):
            _raise_to(profile, key, 10)
        for key in ('InvenSlot', 'StorageSlot', 'EquipSlot', 'EquipStorageSlot', 'MyRoomSlot',
                    'FishingFishInvenSlot', 'FishingRodInvenSlot', 'FishingItemInvenSlot'):
            _raise_to(extra, key, 1000)
        for key in ('TotalWarPresetSlot', 'MonsterHuntPresetSlot', 'ColosseumPresetSlot'):
            _raise_to(extra, key, 10)
    if opts.get('account_level', True):
        level, exp = gamedata.achievement_level_cap()
        _raise_to(profile, 'level_reward', max(60, level))
        _raise_to(profile, 'exp', max(150_000, exp))
    if opts.get('dating'):
        _raise_to(extra, 'DatingApFree', 999)
    if profile != original:
        account_repo.upsert_profile(account_id, profile)


def _unlock_fishing(account_id: int) -> int:
    data = gamedata.fishing_unlock_catalog()
    granted = sum(_ensure_item(account_id, kind, iid, 1)
                  for kind, key in ((57, 'rod_ids'), (58, 'fishing_item_ids')) for iid in data[key])
    owned_rods = [
        it for it in economy_repo.list_items(account_id)
        if int(it.get('Type') or 0) == 57 and int(it.get('Count') or 0) > 0 and int(it.get('InvenIndex') or 0) > 0
    ]
    owned_rod_invens = [int(it['InvenIndex']) for it in owned_rods]
    fish = side_fishing_ib._fish_state(account_id)
    max_lv = max(1, int(data.get('char_max_level') or 35))
    fish['level'] = max_lv
    fish['exp'] = 0
    max_boat = max(1, int(data.get('boat_max_level') or 5))
    fish['boat_level'] = max_boat
    _merge_ids(fish, 'maps', data['map_ids'])
    _merge_ids(fish, 'skins', data['boat_skin_ids'])
    if owned_rod_invens and int(fish.get('rod_inven') or 0) not in owned_rod_invens:
        best_rod = max(owned_rods, key=lambda it: (int(it.get('Id') or 0), int(it['InvenIndex'])))
        fish['rod_inven'] = int(best_rod['InvenIndex'])
    _save_changed(account_id, side_fishing_ib.SEC_FISHING, fish)
    return granted


def _unlock_life(account_id: int) -> int:
    data = gamedata.life_unlock_catalog()
    life = side_life._life_state(account_id)
    _merge_ids(life, 'chunks', data['chunk_ids'])
    for skill in ('LoggingLevel', 'MiningLevel', 'FarmingLevel'):
        _raise_to(life['char_level'], skill, data['char_max_level'])
    for gid, cap in data['tool_max_by_group'].items():
        _raise_to(life['tools'], str(gid), cap)
    _save_changed(account_id, side_life.SEC_LIFE, life)
    la = side_life._la_state(account_id)
    arts = la.get('artifacts') if isinstance(la.get('artifacts'), dict) else {}
    existing_art_ids = {
        int((entry.get('Artifact') or {}).get('ArtifactId') or 0)
        for entry in arts.values()
        if isinstance(entry, dict)
    } - {0}
    max_seq = max((int(k) for k in arts if str(k).isdigit()), default=0)
    _merge_ids(la, 'collection_ids', existing_art_ids)
    _raise_to(la, 'next_art', max_seq + 1)
    _save_changed(account_id, side_life.SEC_LIFE_ACTION, la)
    owned = set(map(int, la['collection_ids'])) | existing_art_ids
    missing = sorted(set(data['artifact_ids']) - owned)
    for aid in missing:
        side_life.grant_life_artifact(account_id, aid, 1)
    return len(missing)


def max_unlocks(account_id: int, options: dict | None = None) -> dict:
    opts = options or {}
    result = {'warnings': []}
    with UnitOfWork(account_id):
        if _opt_bool(opts, 'content_tickets', True):
            result['tickets_refreshed'] = _unlock_tickets(account_id)
            config = live_ops.get_content_open_config()
            _, locked = _ticket_overrides(config)
            if locked and not config.get('unlock_all_features'):
                result['warnings'].append(f'全局 force_lock_tickets 仍限制票据：{locked}')
        if _opt_bool(opts, 'packs', True):
            unlocked = {p['pack_id'] for p in world_repo.list_packs(account_id)
                        if p['is_buy'] and p['clear_quest_count'] >= world_quest.UNLOCK_COUNT}
            missing = _pack_ids() - unlocked
            if missing:
                world_quest.unlock_all_packs(account_id)
            result['packs'] = len(missing)
        _opt_bool(opts, 'expand_slots', True)
        _opt_bool(opts, 'account_level', True)
        _opt_bool(opts, 'dating', False)
        _unlock_profile(account_id, opts)
        if _opt_bool(opts, 'cafeteria', False):
            caf, _ = social_life._caf_state(account_id)
            facilities, parttime = gamedata.cafeteria_all_manage_ids()
            _raise_to(caf, 'level', gamedata.cafeteria_max_level())
            _merge_ids(caf, 'facilities', facilities)
            _merge_ids(caf, 'part_timers', parttime)
            result['cafeteria'] = _save_changed(account_id, social_life.SEC_CAFETERIA, caf)
        if _opt_bool(opts, 'dating', False):
            dating = social_life._dating_state(account_id)
            for gid, (last, points) in gamedata.dating_episode_summary().items():
                ep = dating['episodes'].setdefault(str(gid), {'GroupId': gid, 'LastMessageGroupId': 0,
                                                              'LastMessageId': 0, 'LastMessageUpdateTime': 0})
                _raise_to(ep, 'LastClearId', last)
                _raise_to(ep, 'DatingPoint', points)
            result['dating'] = _save_changed(account_id, social_life.SEC_DATING, dating)
            granted_dating = sum(_ensure_item(account_id, kind, iid, 1)
                                 for kind, iid in gamedata.dating_unlock_rewards())
            result['dating_rewards'] = granted_dating
            if granted_dating > 0:
                _expand_slots(account_id, InvenSlot=len(economy_repo.list_items(account_id)) + 100)
        if _opt_bool(opts, 'fishing_max', False):
            result['fishing_items'] = _unlock_fishing(account_id)
        if _opt_bool(opts, 'life_max', False):
            result['artifacts'] = _unlock_life(account_id)
        if _opt_bool(opts, 'skip_tutorials', False):
            missing = set(gamedata.focus_tutorial_ids()) - set(account_repo.list_tutorials(account_id))
            for tid in sorted(missing):
                account_repo.add_tutorial(account_id, tid)
            result['tutorials'] = len(missing)
    return result


def _coverage(targets, owned) -> dict:
    expected = set(targets)
    return {'cur': len(expected.intersection(owned)), 'total': len(expected)}


def _unlock_status(account_id: int, items: list[dict], profile: dict) -> dict:
    nodes = _ticket_nodes()
    now = economy._now_ms()
    owned = {it['Id'] for it in items if it['Type'] == 19 and it['Count'] > 0
             and int(it.get('ExpiryTime') or 0) > now}
    opened, locked = _ticket_overrides(live_ops.get_content_open_config())
    effective = (owned | opened) - set(locked)
    packs = {p['pack_id'] for p in world_repo.list_packs(account_id) if p['is_buy']}
    dating = social_life._dating_state(account_id)['episodes']
    episodes = gamedata.dating_episode_summary()
    cleared = sum(min(last, int(dating.get(str(gid), {}).get('LastClearId') or 0))
                  for gid, (last, _) in episodes.items())
    fishing = side_fishing_ib._fish_state(account_id)
    life = gamedata.life_unlock_catalog()
    return {
        'tickets': {'cur': sum(t in owned for t in nodes), 'total': len(nodes)},
        'ticket_ids': _coverage(nodes, owned),
        'effective_tickets': {'cur': sum(t in effective for t in nodes), 'total': len(nodes)},
        'force_locked_tickets': locked,
        'packs': _coverage(_pack_ids(), packs),
        'tutorials': _coverage(gamedata.focus_tutorial_ids(), account_repo.list_tutorials(account_id)),
        'account_level': profile['level_reward'], 'exp': profile['exp'],
        'cafeteria_level': social_life._caf_state(account_id)[0]['level'],
        'dating': {'cur': cleared, 'total': sum(last for last, _ in episodes.values())},
        'fishing_level': fishing['level'], 'fishing_max_level': int(gamedata.fishing_char_max_level()), 'boat_level': fishing['boat_level'],
        'chunks': _coverage(life['chunk_ids'], side_life._life_state(account_id)['chunks']),
        'artifacts': _coverage(life['artifact_ids'], side_life._la_state(account_id)['collection_ids']),
    }


def get_progression_status(account_id: int) -> dict:
    """只统计当前配表中的目标；库存按类型和 ID 去重，不计重复装备或过期票据。"""
    if not account_repo.get_account_by_id(account_id):
        raise ValueError(f'账号不存在: {account_id}')
    items = economy_repo.list_items(account_id)
    owned = {(it['Type'], it.get('Id', 0)) for it in items if it['Count'] > 0}
    profile = account_repo.get_profile(account_id)
    extra = profile['extra_user']
    balances = {field: int(profile.get(field) or 0) for field in economy.PROFILE_CURRENCY_COL.values()}
    balances.update({field: int(extra.get(field) or 0) for field in economy.EXTRA_USER_CURRENCY_FIELD.values()})
    for kind, key in ((3, 'free_jewelry'), (4, 'gold'), (40, 'CafeteriaCoin')):
        _raise_to(balances, key, economy_repo.item_count(account_id, kind, 0))
    life = side_life._life_state(account_id)
    balances.update(life_coin=life['coin'], mana_crystal=side_life._la_state(account_id)['mana_crystal'])

    def item_status(catalog):
        return {key: _coverage(((r['Type'], r['Id']) for r in rows), owned) for key, rows in catalog.items()}

    equip_ids = {eq['BaseInfo']['Id'] for eq in economy_repo.list_equips(account_id)}
    equips = {key: _coverage(ids, equip_ids) for key, ids in gamedata.progression_equip_catalog().items()}
    chars = {gamedata.unique_char_id(ch['Id']) for ch in roster_repo.list_chars(account_id)
             if ch.get('Type') != 1 and not gamedata.is_temp_char(ch['Id'])}
    costumes_by_id = {co['Id']: co for co in roster_repo.list_costumes(account_id) if co.get('Type') != 1}
    costumes = set(costumes_by_id)
    pot_cur = 0
    pot_total = 0
    for row in gamedata.playable_costumes():
        cid = int(row['CostumeId'])
        group = int((gamedata.costume_row(cid) or {}).get('CostumeNodeGroupId') or cid)
        node_ids = set(gamedata.costume_node_ids(group))
        pot_total += len(node_ids)
        co = costumes_by_id.get(cid)
        if co is not None:
            owned_nodes = {int(n) for n in (co.get('PotentialId') or [])}
            pot_cur += len(node_ids.intersection(owned_nodes))
    skins = repo.get_section(account_id, 'prestige:skins') or {}
    entries, buffs = singleplayer_qol._pictorial_collect(account_id)
    total = sum(len({r['Id'] for r in rows if int(r.get('Id') or 0) > 0})
                for rows in gamedata.pictorial_book_entries().values())
    fish_ids = side_fishing_ib._fish_state(account_id)['collections']
    return {
        'account_id': account_id,
        'roster': {
            'chars': _coverage(gamedata.playable_unique_char_ids(), chars),
            'costumes': _coverage((r['CostumeId'] for r in gamedata.playable_costumes()), costumes),
            'potential': {'cur': pot_cur, 'total': pot_total},
            'prestige_skins': _coverage((r['Id'] for r in gamedata.prestige_skin_rows()),
                                        (int(r.get('CostumeDesignId') or k) for k, r in skins.items())),
            'exclusive_equips': equips['exclusive'],
        },
        'currencies': balances, 'items': item_status(gamedata.progression_item_catalog()),
        'equips': equips,
        'pictorial': {
            'core': {'cur': len(entries), 'total': total}, 'buff_count': len(buffs),
            'fishing': _coverage((r['Id'] for r in gamedata.fishing_fish_rows()), map(int, fish_ids)),
            'life': _coverage(gamedata.life_unlock_catalog()['collection_ids'], life['collections']),
        },
        'cosmetics': item_status(gamedata.progression_cosmetic_catalog()),
        'unlocks': _unlock_status(account_id, items, profile),
    }


_MODULES = {
    'unlocks': max_unlocks, 'currencies': max_currencies, 'roster': max_roster,
    'equips': max_equips, 'items': max_items, 'pictorial': max_pictorial, 'cosmetics': max_cosmetics,
}


def _sync_roster_max_hp(account_id: int) -> None:
    """在装备/图鉴/外观等后续模块写入后，按最新加成同步永久角色 MaxHP。"""
    from domain import roster as roster_dom
    hp_ctx = roster_dom._hp_calc_context(account_id)
    for ch in roster_repo.list_chars(account_id):
        if ch.get('Type') == 1 or gamedata.is_temp_char(ch['Id']):
            continue
        target_hp = roster_dom.calc_char_max_hp(account_id, ch, ctx=hp_ctx)
        if target_hp > int(ch.get('Hp') or 0):
            roster_repo.update_char_fields(account_id, int(ch['InvenIndex']), hp=target_hp)


def apply_progression(account_id: int, modules: dict | None = None, *, single_module: str = '',
                      single_options: dict | None = None, auto_backup: bool = True) -> dict:
    """单模块或按依赖顺序批量执行。未选中的模块不写入，失败统一回滚。"""
    if single_module and modules:
        raise ValueError('不能同时指定单模块和批量模块')
    selected = {single_module: single_options if single_options is not None else {}} if single_module else modules
    if not isinstance(selected, dict):
        raise ValueError('请指定进度模块')
    plan = {}
    for name, value in selected.items():
        if name not in _MODULES:
            raise ValueError(f'未知进度模块: {name}')
        if value is False or value is None:
            continue
        if value is True:
            value = {}
        if not isinstance(value, dict):
            raise ValueError(f'无效模块配置: {name}')
        if _opt_bool(value, 'enabled', True):
            options = value.get('options', value)
            if not isinstance(options, dict):
                raise ValueError(f'无效模块选项: {name}')
            plan[name] = options
    if not plan:
        raise ValueError('请至少选择一个进度模块')
    if 'roster' in plan and 'equips' in plan and 'upgrade_existing' not in plan['roster']:
        if 'upgrade_existing' in plan['equips']:
            plan['roster'] = {**plan['roster'], 'upgrade_existing': plan['equips']['upgrade_existing']}
    if not account_repo.get_account_by_id(account_id):
        raise ValueError(f'账号不存在: {account_id}')
    if not isinstance(auto_backup, bool):
        raise ValueError('auto_backup 必须为布尔值')
    backup = None
    if auto_backup:
        conn = store.get_conn()
        if _depth_of(conn) > 0 or getattr(conn, 'in_transaction', False):
            raise RuntimeError('外层事务进行中禁止创建自动备份快照')
        backup = baseline_dom.save_baseline(name='满练度前自动备份', note=f'account={account_id}', include_db=True)
    with UnitOfWork(account_id):
        results = {}
        warnings = []
        for name, run in _MODULES.items():
            if name in plan:
                results[name] = run(account_id, plan[name])
                warnings.extend(results[name].get('warnings', []))
        if ('roster' in plan and plan['roster'].get('level_star', True)
                and any(m in plan for m in ('equips', 'items', 'pictorial', 'cosmetics'))):
            _sync_roster_max_hp(account_id)
        status = get_progression_status(account_id)
    return {'results': results, 'warnings': warnings, 'status': status, 'backup': backup}
