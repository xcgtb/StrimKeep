"""公开频道监控：读 Telegram 给游客看的 t.me/s/<频道> 预览页。

为什么不用 Bot API 的 channel_post：那要求 bot 是频道管理员，而资源频道基本
都不是自己的，这个前提不成立。公开频道有一份服务端渲染的预览页，未登录的
普通 HTTP 客户端就能读，还支持 ?before=<消息ID> 往回翻，所以监控别人的频道
既不需要 bot 权限，也不需要用户账号和 api_id/api_hash。

边界（写在代码里，别指望它万能）：
- 只适用于公开频道；私密频道/群组没有预览页。
- 预览只给最近的消息，翻页深度有限，所以首次接入只登记游标、不回溯历史。
- 拿不到编辑历史、评论、投票细节；帖子被删就永久消失。

每个频道可以单独配：是否启用、落库方式（免转存 STRM / 转存到 115 目录）、
正文正则（命中才收 / 命中就跳过）。全局可以配轮询间隔或 cron。
"""
import asyncio
import html as html_lib
import json
import re
import time
from contextlib import nullcontext
from datetime import datetime

from croniter import croniter

from strimkeep.adapters.cloud_errors import CloudError
from strimkeep.app import share_service
from strimkeep.app.share_service import enqueue_organize
from strimkeep.app.transfer import shares as parse_shares
from strimkeep.domain.message_templates import channel_notice, channel_post_text, offline_submitted
from strimkeep.adapters.telegram_security import is_public_poster_url

PREVIEW = 'https://t.me/s/{name}'
USER_AGENT = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
              '(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36')
CHANNEL_NAME = re.compile(r'[A-Za-z][A-Za-z0-9_]{3,31}')
MESSAGE_HEAD = re.compile(r'<div class="tgme_widget_message[^"]*"[^>]*data-post="([^"/]+)/(\d+)"')
TITLE = re.compile(r'<meta property="og:title" content="([^"]*)"')
TIME = re.compile(r'<time[^>]*datetime="([^"]+)"')
HREF = re.compile(r'href="([^"]+)"')
TAG = re.compile(r'<[^>]+>')
HAS_MORE = 'js-messages_more'
MAX_TEXT = 4000
RULE_DEFAULTS = {'enabled': True, 'share_mode': '', 'share_cid': '', 'share_label': '',
                 'offline_cid': '', 'offline_label': '', 'magnet_cid': None, 'magnet_label': None,
                 'ed2k_cid': None, 'ed2k_label': None, 'include': '', 'exclude': '', 'routes': [],
                 'organize_after': False, 'media_spoiler': False, 'inbox_mode': False,
                 'source': 'preview', 'history_pages': 1}
OFFLINE_PREFIX = ('magnet:', 'ed2k://')


def normalize_channel(value, strict=False):
    """把 @name / name / t.me/name / t.me/s/name 统一成 name；邀请链接一律拒绝。"""
    text = str(value or '').strip()
    text = re.sub(r'(?i)^(?:https?://)?(?:www\.)?t(?:elegram)?\.me/', '', text)
    text = re.sub(r'(?i)^s/', '', text)
    text = text.lstrip('@').split('?')[0].strip('/')
    if CHANNEL_NAME.fullmatch(text):
        return text
    # 私密频道没有 username：用用户会话读取时允许数字 id（含 -100 前缀）。
    if re.fullmatch(r'-?\d{6,}', text):
        return text
    if strict:
        raise ValueError('只支持公开频道用户名，例如 @channel 或 https://t.me/channel；邀请链接不行。')
    return ''


def normalize_rule(raw):
    """老配置里频道是纯字符串；落点从「单 mode + 单目录」迁到「分享 + 离线」两路。"""
    rule = dict(RULE_DEFAULTS)
    if isinstance(raw, str):
        rule['name'] = normalize_channel(raw)
    elif isinstance(raw, dict):
        rule.update({k: raw[k] for k in RULE_DEFAULTS if k in raw})
        rule['name'] = normalize_channel(raw.get('name'))
    else:
        return None
    source = raw if isinstance(raw, dict) else {}
    legacy_mode = str(source.get('mode') or '')
    legacy_target = str(source.get('target_cid') or '')
    legacy_label = str(source.get('target_label') or '')
    rule['enabled'] = bool(rule['enabled'])
    share_mode = str(rule.get('share_mode') or '')
    if not share_mode:
        # 老规则迁移：strm 只生成 STRM；transfer 转存到原目录；offline 原来不处理分享。
        share_mode = {'strm': 'strm', 'transfer': 'transfer', 'offline': 'transfer'}.get(legacy_mode, 'strm')
    if share_mode == 'none':
        share_mode = 'transfer'      # 旧「不处理分享」= 115 网盘落盘 + 空转存目录
    rule['share_mode'] = share_mode if share_mode in ('strm', 'transfer') else 'strm'
    rule['share_cid'] = str(rule.get('share_cid') or (legacy_target if legacy_mode == 'transfer' else ''))
    rule['share_label'] = str(rule.get('share_label') or (legacy_label if legacy_mode == 'transfer' else ''))
    rule['offline_cid'] = str(rule.get('offline_cid') or (legacy_target if legacy_mode == 'offline' else ''))
    rule['offline_label'] = str(rule.get('offline_label') or (legacy_label if legacy_mode == 'offline' else ''))
    for kind in ('magnet', 'ed2k'):
        # Legacy STRM mode skipped both types even if an old directory existed.
        if rule.get(kind+'_cid') is None:
            if rule['share_mode'] == 'strm':
                rule[kind+'_cid'] = ''
                rule[kind+'_label'] = ''
            else:
                # 模式 A：分享转存、磁力、ED2K 统一落到同一个 115 落盘目录。
                rule[kind+'_cid'] = rule['share_cid'] or rule['offline_cid']
                rule[kind+'_label'] = rule['share_label'] or rule['offline_label']
        else:
            rule[kind+'_cid'] = str(rule[kind+'_cid'] or '')
            rule[kind+'_label'] = str(rule.get(kind+'_label') or '')
    rule['organize_after'] = bool(rule.get('organize_after'))
    rule['media_spoiler'] = bool(rule.get('media_spoiler'))
    rule['inbox_mode'] = bool(rule.get('inbox_mode'))
    # 来源：preview=公开预览页（游客可看）；session=用户会话（可读私密频道）
    rule['source'] = 'session' if str(rule.get('source') or '') == 'session' else 'preview'
    try:
        rule['history_pages'] = max(1, min(20, int(rule.get('history_pages') or 1)))
    except (TypeError, ValueError):
        rule['history_pages'] = 1
    rule['include'] = str(rule['include'] or '')
    rule['exclude'] = str(rule['exclude'] or '')
    routes = []
    for raw_route in (rule.get('routes') or []):
        if not isinstance(raw_route, dict):
            continue
        cid = str(raw_route.get('target_cid') or '')
        keywords = str(raw_route.get('keywords') or '').strip()
        if not cid or not keywords:
            continue
        routes.append({'keywords': keywords, 'target_cid': cid,
                       'target_label': str(raw_route.get('target_label') or '') or cid})
    rule['routes'] = routes
    return rule if rule['name'] else None


def route_target(rule, text):
    """按关键词选目录：命中第一条分流规则就用它的目录，否则用频道默认目录。"""
    lowered = str(text or '').casefold()
    for route in rule.get('routes') or []:
        words = [w.strip().casefold() for w in str(route.get('keywords') or '').split(',') if w.strip()]
        if words and any(w in lowered for w in words):
            return route['target_cid'], route['target_label']
    return rule['target_cid'], rule['target_label']


def _plain(fragment):
    text = re.sub(r'<br\s*/?>', '\n', fragment, flags=re.I)
    return html_lib.unescape(TAG.sub('', text)).strip()


def _preview_photo(chunk):
    for tag in re.findall(r'<a\b[^>]*\btgme_widget_message_photo_wrap\b[^>]*>', chunk, re.I):
        # The preview uses a CSS background URL instead of an image element.
        match = re.search(r'''url\(\s*['"]?(https://[^'"\s)]+)''', html_lib.unescape(tag))
        if match and is_public_poster_url(match.group(1)):
            return match.group(1)
    return ''


def parse_channel(page):
    """解析预览页：返回 {'title', 'messages': [{id, text, links, at}], 'has_more'}。"""
    title_match = TITLE.search(page)
    title = html_lib.unescape(title_match.group(1)) if title_match else ''
    parts = MESSAGE_HEAD.split(page)
    messages = []
    # parts = [前导, 频道名1, 消息ID1, 片段1, 频道名2, 消息ID2, 片段2, ...]
    for index in range(1, len(parts) - 2, 3):
        message_id = int(parts[index + 1])
        chunk = parts[index + 2]
        start = chunk.find('class="tgme_widget_message_text')
        if start >= 0:
            start = chunk.find('>', start) + 1
            end = chunk.find('tgme_widget_message_footer', start)
            if end >= 0:
                end = chunk.rfind('<', start, end)
            body = chunk[start:end if end > 0 else len(chunk)]
        else:
            body = ''
        links = [html_lib.unescape(url) for url in HREF.findall(chunk)]
        time_match = TIME.search(chunk)
        message = {'id': message_id, 'text': _plain(body)[:MAX_TEXT],
                   'links': links, 'at': time_match.group(1) if time_match else ''}
        if 'tgme_widget_message_noforwards' in chunk:
            message['protected'] = True
        else:
            photo = _preview_photo(chunk)
            if photo:
                message['photo_url'] = photo
        messages.append(message)
    messages.sort(key=lambda item: item['id'])
    return {'title': title, 'messages': messages, 'has_more': HAS_MORE in page}


class ChannelMonitor:
    """按频道游标增量读预览页；两次请求之间留间隔，429 就退避。"""

    MIN_INTERVAL = 60
    GAP = 1.5              # 两次请求 t.me 之间至少隔这么久
    MAX_PAGES = 2          # 一次最多往回翻两页（40 条），够追上突发

    def __init__(self, engine):
        self.engine, self.store = engine, engine.store
        self.task = None
        self.clock = time.monotonic
        self.sleep = asyncio.sleep
        self._next_fetch = 0.0
        self._tick_lock = asyncio.Lock()
        with self.store.db:
            self.store.db.execute('''CREATE TABLE IF NOT EXISTS channel_state(
                name TEXT PRIMARY KEY, title TEXT NOT NULL DEFAULT '',
                last_message_id INTEGER, checked REAL NOT NULL DEFAULT 0,
                state TEXT NOT NULL DEFAULT 'new', error TEXT NOT NULL DEFAULT '',
                posts INTEGER NOT NULL DEFAULT 0, added REAL NOT NULL)''')
            self.store.db.execute('''CREATE TABLE IF NOT EXISTS channel_shares(
                share_code TEXT PRIMARY KEY, name TEXT NOT NULL,
                message_id INTEGER NOT NULL, job_id INTEGER, created REAL NOT NULL)''')
            self.store.db.execute('''CREATE TABLE IF NOT EXISTS channel_posts(
                name TEXT NOT NULL, message_id INTEGER NOT NULL,
                created REAL NOT NULL, PRIMARY KEY(name, message_id))''')
            self.store.db.execute('''CREATE TABLE IF NOT EXISTS channel_cancelled_shares(
                share_code TEXT PRIMARY KEY, created REAL NOT NULL)''')
            self.store.db.execute('''CREATE TABLE IF NOT EXISTS channel_share_attempts(
                name TEXT NOT NULL, message_id INTEGER NOT NULL, share_code TEXT NOT NULL,
                attempts INTEGER NOT NULL, skipped INTEGER NOT NULL DEFAULT 0,
                last_error TEXT NOT NULL DEFAULT '', updated REAL NOT NULL,
                PRIMARY KEY(name, message_id, share_code))''')
            self.store.db.execute('''CREATE TABLE IF NOT EXISTS channel_backfill(
                name TEXT PRIMARY KEY, cursor INTEGER NOT NULL, before_id INTEGER NOT NULL,
                title TEXT NOT NULL, messages TEXT NOT NULL)''')
            columns = {row[1] for row in self.store.db.execute('PRAGMA table_info(channel_state)')}
            for name, ddl in (('failures', ' INTEGER NOT NULL DEFAULT 0'),
                              ('last_success', ' REAL NOT NULL DEFAULT 0')):
                if name not in columns:
                    self.store.db.execute('ALTER TABLE channel_state ADD COLUMN %s%s' % (name, ddl))
        # STRM jobs and their share claims are committed together. On restart,
        # replay posts beyond the durable cursor; already queued shares deduplicate.
        # Offline submissions may have reached 115, so never replay those here.
        with self.store.db:
            for rule in self.config()['channels']:
                if rule['share_mode'] == 'strm':
                    self.store.db.execute('''DELETE FROM channel_posts WHERE name=? AND message_id >
                        COALESCE((SELECT last_message_id FROM channel_state WHERE name=?), 0)''',
                        (rule['name'], rule['name']))

    def config(self):
        raw = self.store.get('channel_monitor') or {}
        channels, seen = [], set()
        for item in raw.get('channels') or []:
            rule = normalize_rule(item)
            if rule and rule['name'] not in seen:
                seen.add(rule['name'])
                channels.append(rule)
        try:
            interval = int(raw.get('interval') or 300)
        except (TypeError, ValueError):
            interval = 300
        cron = str(raw.get('cron') or '').strip()
        return {'enabled': bool(raw.get('enabled')), 'notify': bool(raw.get('notify', True)),
                'schedule_mode': 'cron' if raw.get('schedule_mode') == 'cron' and cron else 'interval',
                'interval': max(self.MIN_INTERVAL, min(86400, interval)), 'cron': cron,
                'channels': channels}

    def save(self, config):
        self.store.set_many({'channel_monitor': config})
        for rule in config['channels']:
            with self.store.db:
                self.store.db.execute('INSERT OR IGNORE INTO channel_state(name,added) VALUES(?,?)',
                                      (rule['name'], time.time()))
        self._mark_duplicates()
        return self.config()

    def _mark_duplicates(self):
        """Only aliases with a verified Telegram peer ID share a cursor."""
        cols = {row[1] for row in self.store.db.execute('PRAGMA table_info(channel_state)')}
        if 'duplicate_of' not in cols:
            with self.store.db:
                self.store.db.execute('ALTER TABLE channel_state ADD COLUMN duplicate_of TEXT')
        names = {rule['name'] for rule in self.config()['channels']}
        rows = self.store.db.execute(
            "SELECT name,peer_id,duplicate_of FROM channel_state "
            "ORDER BY CASE WHEN state='error' THEN 1 ELSE 0 END, added").fetchall()
        seen, changed = {}, []
        with self.store.db:
            for row in rows:
                if row['name'] not in names:
                    # 已经从配置里移除：游标留着（误删恢复能续上），但不参与判重。
                    continue
                peer_id = row['peer_id']
                owner = seen.get(peer_id) if peer_id else None
                if peer_id and not owner:
                    seen[peer_id] = row['name']
                if row['duplicate_of'] != owner:
                    self.store.db.execute('UPDATE channel_state SET duplicate_of=? WHERE name=?',
                                          (owner, row['name']))
                    if owner:
                        changed.append((row['name'], owner))
        # 只在判定变化时通知一次：每轮抓取都发会刷屏（0.9.15 踩过同样的坑）。
        for name, owner in changed:
            self.store.event('channel', '频道 %s 与 %s 是同一个频道，已跳过以免重复抓取。'
                             % (name, owner))
        return seen

    def rule(self, name):
        for item in self.config()['channels']:
            if item['name'] == name:
                return item
        return dict(RULE_DEFAULTS, name=name)

    def forget(self, name):
        with self.store.db:
            self.store.db.execute('DELETE FROM channel_state WHERE name=?', (name,))
            self.store.db.execute('DELETE FROM channel_posts WHERE name=?', (name,))
            self.store.db.execute('DELETE FROM channel_cancelled_shares WHERE share_code IN '
                                  '(SELECT share_code FROM channel_shares WHERE name=?)', (name,))
            self.store.db.execute('DELETE FROM channel_shares WHERE name=?', (name,))
            self.store.db.execute('DELETE FROM channel_backfill WHERE name=?', (name,))
            self.store.db.execute('DELETE FROM channel_share_attempts WHERE name=?', (name,))
        config = self.config()
        config['channels'] = [c for c in config['channels'] if c['name'] != name]
        self.store.set_many({'channel_monitor': config})
        return self.config()

    def _adopt_orphan(self, name, title, peer_id):
        if not peer_id:
            return None
        state = self._state(name)
        if state and state['last_message_id']:
            return None      # 自己已经抓出东西了，不用接续
        names = {rule['name'] for rule in self.config()['channels']}
        rows = self.store.db.execute(
            'SELECT name,last_message_id FROM channel_state '
            'WHERE peer_id=? AND name<>? AND last_message_id IS NOT NULL',
            (peer_id, name)).fetchall()
        orphans = [row for row in rows if row['name'] not in names]
        if not orphans:
            return None
        # 同名旧行有好几条时，挑跟进最远的那个。
        orphan = max(orphans, key=lambda row: row['last_message_id'])['name']
        old = self._state(orphan)
        with self.store.db:
            # 新名字下可能是上一轮留下的空账本，先清掉；主键撞上就跳过那条。
            self.store.db.execute('DELETE FROM channel_posts WHERE name=?', (name,))
            self.store.db.execute('UPDATE OR IGNORE channel_posts SET name=? WHERE name=?',
                                  (name, orphan))
            self.store.db.execute('UPDATE OR IGNORE channel_backfill SET name=? WHERE name=?',
                                  (name, orphan))
            self.store.db.execute('UPDATE channel_shares SET name=? WHERE name=?', (name, orphan))
            self.store.db.execute(
                'UPDATE channel_state SET last_message_id=?, posts=?, title=?, peer_id=? WHERE name=?',
                (old['last_message_id'], old['posts'], title, peer_id, name))
            self.store.db.execute('DELETE FROM channel_state WHERE name=?', (orphan,))
        self.store.event('channel', '频道 %s 与已移除的 %s 是同一个频道，已接上原来的跟进位置'
                         '（消息 %s），不会重扫旧帖。' % (title, orphan, old['last_message_id']))
        return old['last_message_id']

    def sources(self):
        rows = {row['name']: dict(row) for row in self.store.db.execute('SELECT * FROM channel_state')}
        result = []
        for rule in self.config()['channels']:
            row = rows.get(rule['name']) or {'name': rule['name'], 'title': '', 'last_message_id': None,
                                             'checked': 0, 'state': 'new', 'error': '', 'posts': 0}
            result.append({**row, **{k: rule[k] for k in RULE_DEFAULTS}})
        return result

    def _state(self, name):
        row = self.store.db.execute('SELECT * FROM channel_state WHERE name=?', (name,)).fetchone()
        return dict(row) if row else None

    def _remember(self, name, **values):
        now = time.time()
        state = values.get('state')
        current = self._state(name) or {}
        if state == 'error':
            values['failures'] = int(current.get('failures') or 0) + 1
        elif state in ('ready', 'backfill', 'new'):
            values['failures'] = 0
        if state == 'ready':
            values['last_success'] = now
        values['checked'] = now
        with self.store.db:
            self.store.db.execute('UPDATE channel_state SET ' + ','.join(k + '=?' for k in values) + ' WHERE name=?',
                                  (*values.values(), name))

    def matches(self, rule, text):
        """正文正则：include 不命中就跳过，exclude 命中就跳过。写错了按不设规则处理。"""
        try:
            if rule['include'] and not re.search(rule['include'], text):
                return False
            if rule['exclude'] and re.search(rule['exclude'], text):
                return False
        except re.error:
            self.store.event('channel', '频道 %s 的正则无效，已按不设规则处理。' % rule['name'])
        return True

    async def _pace(self):
        wait = self._next_fetch - self.clock()
        if wait > 0:
            await self.sleep(wait)
        self._next_fetch = self.clock() + self.GAP

    async def _page(self, name, before=None):
        # 每一次请求 t.me 都过匀间隔，翻页也算，别把预览页当成自家接口。
        await self._pace()
        url = PREVIEW.format(name=name) + (('?before=%d' % before) if before else '')
        return await self.engine.http.get(url, headers={'User-Agent': USER_AGENT})

    async def refresh(self, name):
        """读一个频道，处理游标之后的新帖，返回本次入队的分享数。"""
        state = self._state(name)
        if not state:
            with self.store.db:
                self.store.db.execute('INSERT OR IGNORE INTO channel_state(name,added) VALUES(?,?)',
                                      (name, time.time()))
            state = self._state(name)
        cursor = state['last_message_id']
        backfill = self.store.db.execute('SELECT * FROM channel_backfill WHERE name=?', (name,)).fetchone()
        if backfill and backfill['cursor'] == cursor:
            pages = [json.loads(self.store.crypto.decrypt(backfill['messages'].encode()).decode())]
            oldest, title = backfill['before_id'], backfill['title']
        else:
            pages, oldest, title = [], None, ''
        has_more = False
        adopted = False
        try:
            rule_now = self.rule(name) or {}
            source = rule_now.get('source', 'preview')
            first_pages = max(1, min(20, int(rule_now.get('history_pages') or 1)))
            for attempt in range(self.MAX_PAGES):
                if source == 'session':
                    # 私密频道：用户会话读消息，产出结构与预览页一致
                    parsed = await self.engine.telegram.fetch(name, oldest)
                else:
                    response = await self._page(name, oldest)
                    if response.status_code == 429:
                        self._remember(name, state='backoff', error='Telegram 限流，稍后再试')
                        return 0
                    if response.status_code != 200:
                        self._remember(name, state='error', error='预览页返回 HTTP %d' % response.status_code)
                        return 0
                    parsed = parse_channel(response.text)
                title = parsed['title'] or title
                has_more = parsed['has_more']
                if not parsed['messages']:
                    error = ('会话里没有可读消息：机器人可能把链接放在按钮里，或你没有该群组的读取权限'
                             if source == 'session'
                             else '没有公开预览：频道不存在、未公开，或已被限制')
                    self._remember(name, title=title, state='error', error=error)
                    return 0
                if not adopted:
                    adopted = True
                    peer_id = parsed.get('peer_id', '')
                    if peer_id and state.get('peer_id') and state['peer_id'] != peer_id:
                        self._remember(name, state='error', error='此名称已指向另一个 Telegram 频道，请核对后重新添加。')
                        return 0
                    if peer_id:
                        self._remember(name, peer_id=peer_id)
                        self._mark_duplicates()
                        owner = self._duplicate_owner(name)
                        if owner and self.rule(owner)['enabled']:
                            return 0
                    inherited = self._adopt_orphan(name, title, peer_id)
                    if inherited is not None:
                        cursor = inherited
                        state = self._state(name) or state
                pages.insert(0, parsed['messages'])
                oldest = min(item['id'] for item in parsed['messages'])
                if cursor is None:
                    # 首次接入：按频道配置的页数回溯（默认 1 页 ≈ 20 条）
                    if attempt + 1 >= first_pages or not has_more:
                        break
                elif oldest <= cursor or not has_more or attempt == self.MAX_PAGES - 1:
                    break
            messages = [item for page in pages for item in page]
            # A full page budget without reaching the previous cursor must not
            # advance it: persist the fetched posts and continue next poll.
            if cursor is not None and oldest > cursor and has_more:
                with self.store.db:
                    self.store.db.execute('INSERT OR REPLACE INTO channel_backfill VALUES(?,?,?,?,?)',
                        (name, cursor, oldest, title, self.store.crypto.encrypt(json.dumps(messages, ensure_ascii=False).encode()).decode()))
                self._remember(name, title=title, state='backfill', error='频道积压，正在分批补读。')
                return 0
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self._remember(name, state='error', error='读取失败：%s' % str(exc)[:120])
            return 0

        newest = max(item['id'] for item in messages)
        # 首次接入：回溯当前预览页（约 20 条）并按规则处理一遍，之后只跟进新帖。
        first = cursor is None
        cursor = 0 if first else cursor

        fresh = sorted({item['id']: item for item in messages if item['id'] > cursor}.values(), key=lambda item: item['id'])
        queued = 0
        processed_cursor = cursor
        failed = False
        for item in fresh:
            try:
                queued += await self.consume(name, title, item)
            except (ValueError, CloudError) as exc:
                # Keep this post available for the next poll; stop before it.
                with self.store.db:
                    self.store.db.execute('DELETE FROM channel_posts WHERE name=? AND message_id=?', (name, item['id']))
                self._remember(name, state='error', error='转存失败或任务入队失败，将重试：%s' % str(exc)[:120])
                failed = True
                break
            processed_cursor = item['id']
        # 本轮 consume 里写下的错误（比如转存失败）不能被收尾的 ready 覆盖掉。
        if failed and backfill:
            processed_cursor = cursor
        if not failed and processed_cursor == newest:
            with self.store.db:
                self.store.db.execute('DELETE FROM channel_backfill WHERE name=?', (name,))
        after = self._state(name) or {}
        error = after.get('error') if failed or after.get('error') != state['error'] else ''
        self._remember(name, title=title, last_message_id=processed_cursor,
                       state='error' if error else 'ready', error=error or '',
                       posts=state['posts'] + queued)
        if first:
            self.store.event('channel', '频道 %s 首次接入：回溯当前页 %d 条，按规则入队 %d 个。'
                             % (name, len(messages), queued))
        return queued

    async def consume(self, name, title, message):
        """一条帖子：认领消息 → 正则过滤 → 解析分享 → 去重 → 按频道方式入库。"""
        rule = self.rule(name)
        if not rule['enabled']:
            return 0
        with self.store.db:
            claimed = self.store.db.execute(
                'INSERT OR IGNORE INTO channel_posts(name,message_id,created) VALUES(?,?,?)',
                (name, message['id'], time.time())).rowcount
        if not claimed:
            return 0
        text = message['text'] + '\n' + '\n'.join(message['links'])
        if not self.matches(rule, text):
            return 0
        if rule['inbox_mode'] and rule['share_mode'] == 'transfer':
            return await self._inbox(name, title, message, rule, text)
        # 磁力 / 电驴与 115 分享分开处理：一条帖子可以两者都有。
        handled = 0
        urls = []
        for token in re.split(r'[\s<>"，。]+', text):
            if token.lower().startswith(OFFLINE_PREFIX) and token not in urls:
                urls.append(token)
        skipped_offline = []
        # 关键词分流对三种落盘方式都生效：命中就用分流目录；否则用磁力/电驴各自的目录，
        # 都没配时回退到统一离线目录（磁力与电驴可以共用一个目录）。
        route_cid, route_label = route_target(
            {'routes': rule['routes'], 'target_cid': '', 'target_label': ''}, text)
        for kind, prefix in (('magnet', 'magnet:'), ('ed2k', 'ed2k://')):
            group = [url for url in urls if url.lower().startswith(prefix)]
            if not group:
                continue
            # 免转存模式只接入分享 STRM；旧目录或分流配置不能意外触发离线下载。
            if rule['share_mode'] == 'strm':
                skipped_offline.extend(group)
                continue
            if route_cid:
                cid, label = route_cid, route_label
            else:
                cid = rule[kind+'_cid']
                label = rule[kind+'_label'] or cid
            if cid:
                target_rule = {**rule, 'offline_cid': cid, 'offline_label': label}
                handled += await self._offline(name, title, message, target_rule, group)
            else:
                skipped_offline.extend(group)
        if skipped_offline:
            reason = '免转存模式不处理磁力或 ED2K' if rule['share_mode'] == 'strm' else '磁力或 ED2K 未设置目录'
            self.store.event('channel', '频道 %s：%s，已跳过 %d 个链接。'
                             % (title or name, reason, len(skipped_offline)))
        try:
            found = parse_shares(text)
        except ValueError:
            return handled
        if not found:
            return handled
        if rule['share_mode'] == 'transfer':
            route_cid, route_label = route_target(
                {'routes': rule['routes'], 'target_cid': rule['share_cid'],
                 'target_label': rule['share_label']}, text)
            if (route_cid, route_label) != (rule['share_cid'], rule['share_label']):
                rule = {**rule, 'share_cid': route_cid, 'share_label': route_label}
                self.store.event('channel', '频道 %s：关键词命中分流目录 %s。'
                                 % (title or name, route_label))
            if not rule['share_cid']:
                return handled
            return handled + await self._transfer(name, title, message, rule, found)
        return handled + await self._strm(name, title, message, rule, found)

    async def _inbox(self, name, title, message, rule, text):
        """Queue channel links through the shared resource inbox.

        Channel-specific destinations are preserved, but dedupe/retry/status
        live in one place instead of a second channel-only pipeline.
        """
        from strimkeep.app.resource_inbox import candidates
        route_cid, route_label = route_target(
            {'routes': rule['routes'], 'target_cid': '', 'target_label': ''}, text)
        queued = 0
        for key, url, kind in candidates(text):
            if kind == 'share':
                target = route_cid or rule['share_cid']
            elif kind == 'direct':
                target = route_cid or rule['offline_cid']
            else:
                target = route_cid or rule[kind + '_cid']
            if not target:
                continue
            try:
                result = self.engine.resources.add_many(
                    url, 'telegram', '%s:%s:%s' % (name, message['id'], key),
                    title, target, bool(rule['organize_after']))
            except ValueError:
                continue
            queued += result['accepted'] + result['requeued']
        if queued:
            self.store.event('channel', '频道 %s：%d 条资源进入收件箱。'
                             % (title or name, queued))
        return queued

    async def _offline(self, name, title, message, rule, urls):
        """提交磁力或 ED2K，并将当时的原帖信息和离线记录一起保存。"""
        if not urls:
            return 0
        submitted = urls[:20]
        kind = '磁力' if submitted[0].lower().startswith('magnet:') else 'ED2K'
        context = self._post_context(name, title, message, kind)
        try:
            sid = await self.engine.offline.submit(submitted, rule['offline_cid'],
                                                   rule['offline_label'] or rule['offline_cid'],
                                                   organize=bool(rule['organize_after']),
                                                   origin='channel', notice_context=context)
        except CloudError as exc:
            if exc.code == 'OFFLINE_DUPLICATE':
                self.store.event('channel', '频道 %s：%s' % (title or name, str(exc)))
                return 0
            self._remember(name, state='error', error='离线提交失败：%s' % str(exc)[:120])
            self.store.event('channel', '频道 %s 离线提交结果未确认，需人工核查，避免重复提交：%s' % (title or name, str(exc)[:120]))
            # The cursor will advance because retrying an ambiguous submission
            # can duplicate the download.  Keep every link visible in the shared
            # inbox as needs_review instead of silently losing the post.
            resources = getattr(self.engine, 'resources', None)
            if resources is not None:
                for index, url in enumerate(submitted):
                    try:
                        resources.add_review(
                            url, 'telegram', f'{name}:{message["id"]}:{index}',
                            title or name, rule['offline_cid'],
                            '频道离线提交结果未确认，请到 115 核查后决定是否重试。')
                    except ValueError:
                        continue
            if self.config()['notify']:
                self._notify(name, title, message, [], 'offline_unknown',
                             self.store.directory_label(rule['offline_cid'], rule['offline_label']),
                             resource_kind=kind, context=context, spoiler=rule.get('media_spoiler', False))
            return 0
        self.store.event('channel', '频道 %s：提交 %d 个链接到离线下载 #%s（%s）。'
                         % (title or name, len(submitted), sid, rule['offline_label'] or rule['offline_cid']))
        if self.config()['notify']:
            self._notify(name, title, message, [], 'offline',
                         self.store.directory_label(rule['offline_cid'], rule['offline_label']),
                         count=len(submitted), resource_kind=kind, omitted=len(urls)-len(submitted),
                         context=context, submission_id=sid, spoiler=rule.get('media_spoiler', False))
        return len(submitted)

    async def _strm(self, name, title, message, rule, found):
        """免转存：只把分享里的视频写成待整理 STRM。

        与「影视整理」完全对齐：定时 5 分钟轮询（share_scan_tick）或手动触发接手，
        频道本身不建整理任务，也不改云端文件。
        """
        share_service.install(self.store)
        created, pending_error = 0, None
        for secret in found:
            code = str(secret.get('share_code') or '')
            if self.store.db.execute('SELECT 1 FROM channel_cancelled_shares WHERE share_code=?', (code,)).fetchone():
                continue
            # 重试次数按「频道 + 分享码」累计：消息一失败就不会推进游标，
            # 同一个 message_id 每轮都会被重读；只按 message_id 记的话永远是第 1 次。
            attempt = self.store.db.execute(
                'SELECT attempts,skipped FROM channel_share_attempts WHERE name=? AND share_code=?'
                ' ORDER BY updated DESC LIMIT 1', (name, code)).fetchone()
            if attempt and attempt['skipped']:
                continue
            try:
                videos = await share_service.list_videos(self.engine.cloud, secret)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                # 明确已取消的分享无需重试；不能把登录、限流等临时故障当成取消。
                if isinstance(exc, CloudError) and exc.code in ('CLOUD_REJECTED', 'SHARE_NOT_FOUND') and '分享已取消' in str(exc):
                    with self.store.db:
                        self.store.db.execute('INSERT OR IGNORE INTO channel_cancelled_shares VALUES(?,?)', (code, time.time()))
                    self.store.event('channel', '频道 %s：分享 %s 已取消，已跳过，不再自动重试。' % (title or name, code))
                    continue
                detail = str(exc)[:120] or type(exc).__name__
                # 读不出来就别反复重试：提取码失效、分享已取消这类语义错误重试再多次
                # 也不会变，第一次就跳过；只有网络/限流这类临时故障才多试一次。
                tries = (attempt['attempts'] if attempt else 0) + 1
                semantic = '访问码' in detail or '提取码' in detail
                skipped = semantic or tries >= 2
                with self.store.db:
                    self.store.db.execute('DELETE FROM channel_share_attempts WHERE name=? AND share_code=?',
                                          (name, code))
                    self.store.db.execute(
                        'INSERT OR REPLACE INTO channel_share_attempts VALUES(?,?,?,?,?,?,?)',
                        (name, message['id'], code, tries, int(skipped), detail, time.time()))
                if skipped:
                    self.store.event('channel', '频道 %s：分享 %s 已跳过（%s）。若帖子里的提取码已更换，请到频道核对后手动提交。'
                                     % (title or name, code, detail))
                else:
                    self.store.event('channel', '频道 %s：分享 %s 读取失败（第 %d/4 次），稍后重试：%s' % (title or name, code, tries, detail))
                    if pending_error is None:
                        pending_error = exc if isinstance(exc, (CloudError, ValueError)) else CloudError('分享读取异常：' + type(exc).__name__)
                continue
            with self.store.db:
                self.store.db.execute('DELETE FROM channel_share_attempts WHERE name=? AND share_code=?',
                                      (name, code))
            async with getattr(self.engine, 'publication_gate', None) or nullcontext():
                result = share_service.generate(self.store, self.engine.root, secret, videos, origin='channel')
            created += len(result['created'])
        if created:
            queued=[]
            if (self.store.get('share_settings', {}) or {}).get('auto_organize', True):
                try:
                    jid=share_service.enqueue_pending_organize(self.engine, origin='channel')
                    queued=[(jid,'分享整理')]
                    self.store.event('channel', '频道 %s：生成 %d 条待整理 STRM，整理任务 %s 已入队。' % (title or name, created, jid))
                except Exception:
                    self.store.event('channel', '频道 %s：STRM 已生成，但整理入队失败；请到待整理手动执行。' % (title or name))
            else:
                self.store.event('channel', '频道 %s：生成 %d 条待整理 STRM，自动整理已关闭，等待手动整理。' % (title or name, created))
            if self.config()['notify']:
                self._notify(name, title, message, queued, 'strm', count=created,
                             spoiler=rule.get('media_spoiler', False))
        if pending_error is not None:
            raise pending_error
        return created

    async def _transfer(self, name, title, message, rule, found):
        """转存模式：链接先落进 115 目录，再交给影视整理的定时扫描跟进。"""
        fresh = []
        for secret in found:
            # 上一轮已经判定跳过（私密链接/提取码失效）的分享不再入队。
            tried = self.store.db.execute(
                'SELECT skipped FROM channel_share_attempts WHERE name=? AND share_code=?'
                ' ORDER BY updated DESC LIMIT 1', (name, secret['share_code'])).fetchone()
            if tried and tried['skipped']:
                continue
            with self.store.db:
                claimed = self.store.db.execute(
                    'INSERT OR IGNORE INTO channel_shares(share_code,name,message_id,created) VALUES(?,?,?,?)',
                    (secret['share_code'], name, message['id'], time.time())).rowcount
            if claimed:
                fresh.append(secret)
            else:
                existing = self.store.db.execute('SELECT name,message_id,job_id FROM channel_shares WHERE share_code=?',
                                                 (secret['share_code'],)).fetchone()
                if existing and existing['name'] == name and existing['message_id'] == message['id'] and existing['job_id'] is None:
                    fresh.append(secret)
        if not fresh:
            return 0
        links = ['https://115.com/s/' + secret['share_code'] +
                 ('?password=' + secret['receive_code'] if secret['receive_code'] else '')
                 for secret in fresh]
        try:
            # auto=False：转存完成后不立刻生成整理任务，交给影视整理的定时扫描接手。
            ids = await self.engine.transfer.enqueue('\n'.join(links), rule['share_cid'], bool(rule['organize_after']),
                                                     'channel', 'channel:%s:%s' % (name, message['id']))
        except (ValueError, CloudError) as exc:
            detail = str(exc)[:120]
            # 私密链接、提取码失效、分享已取消：重试多少次都一样，记成跳过就走。
            if (getattr(exc, 'code', '') == 'INTAKE_CONFLICT'
                    or any(key in detail for key in ('访问码', '提取码', '私密', '分享已取消', '不存在'))):
                with self.store.db:
                    for secret in fresh:
                        self.store.db.execute(
                            'DELETE FROM channel_share_attempts WHERE name=? AND share_code=?',
                            (name, secret['share_code']))
                        self.store.db.execute(
                            'INSERT OR REPLACE INTO channel_share_attempts VALUES(?,?,?,?,?,?,?)',
                            (name, message['id'], secret['share_code'], 1, 1, detail, time.time()))
                self.store.event('channel', '频道 %s：分享转存已跳过（%s）。若链接已更换，请到频道核对后手动提交。'
                                 % (title or name, detail))
                return 0
            self._remember(name, state='error', error='转存失败：%s' % detail)
            self.store.event('channel', '频道 %s 转存失败：%s' % (title or name, detail))
            raise
        if len(ids) != len(fresh):
            raise ValueError('分享与转存任务数量不一致，等待重新核对。')
        with self.store.db:
            for secret, job_id in zip(fresh, ids):
                self.store.db.execute('UPDATE channel_shares SET job_id=? WHERE share_code=?',
                                      (job_id, secret['share_code']))
        self.store.event('channel', '频道 %s：转存 %d 个分享到 %s，任务 %s。'
                         % (title or name, len(fresh), rule['share_cid'] or rule['share_label'], ids))
        if self.config()['notify']:
            self._notify(name, title, message, [(jid, '转存') for jid in ids], 'transfer',
                         self.store.directory_label(rule['share_cid'], rule['share_label']),
                         spoiler=rule.get('media_spoiler', False))
        return len(fresh)

    @staticmethod
    def _post_context(name, title, message, resource_kind=''):
        subject, note = channel_post_text('' if message.get('protected') else message.get('text'))
        post_id = message['id']
        post_url = ''
        if CHANNEL_NAME.fullmatch(name):
            post_url = f'https://t.me/{name}/{post_id}'
        elif re.fullmatch(r'-100[1-9]\d+', name):
            post_url = f'https://t.me/c/{name[4:]}/{post_id}'
        return {'channel': title or name, 'subject': subject, 'note': note, 'post_url': post_url,
                'resource_kind': resource_kind}

    def _notify(self, name, title, message, queued, mode, target='', count=None, resource_kind='', omitted=0,
                *, context=None, submission_id=None, spoiler=False):
        context = context or self._post_context(name, title, message)
        options = {'post_url': context.get('post_url', ''),
                   'spoiler': bool(spoiler or message.get('media_spoiler'))}
        protected = message.get('protected')
        photo = None if protected else message.get('photo_url')
        session_photo = not protected and message.get('session_photo')
        if session_photo:
            options['photo_source'] = {'channel': name, 'id': message['id']}
        if (session_photo or photo) and not options['spoiler']:
            options['copy_source'] = {'from_chat_id': '@' + name if CHANNEL_NAME.fullmatch(name) else name,
                                      'message_id': message['id']}
        notifications = self.engine.notifications
        if mode == 'offline' and submission_id is not None:
            heading, body = offline_submitted(target, count, context=context,
                                              submission_id=submission_id, omitted=omitted)
            if not notifications.stage_offline(submission_id, 'submitted', heading, body, photo=photo, telegram_options=options):
                return
            publish = notifications.flush_offline(submission_id, 'submitted')
        else:
            text = '' if protected else message.get('text', '')
            heading, body = channel_notice(title or name, text, queued, mode, target, count,
                                          resource_kind, omitted, context=context, original=True)
            job_id = queued[0][0] if queued and isinstance(queued[0][0], int) else None
            publish = notifications.publish(
                'channel:%s:%s:%s:%s' % (name, message['id'], mode, resource_kind), heading, body, job_id=job_id,
                photo=photo, telegram_options=options)
        task = asyncio.create_task(publish)
        self.engine.notice_tasks.add(task)

        def done(finished):
            self.engine.notice_tasks.discard(finished)
            if finished.cancelled():
                return
            error = finished.exception()
            if error is not None:
                self.store.event('channel', '频道通知发送失败：%s' % type(error).__name__)

        task.add_done_callback(done)

    async def tick(self, force=False):
        async with self._tick_lock:
            return await self._tick(force)

    async def _tick(self, force):
        config = self.config()
        if not config['enabled'] and not force:
            return []
        results = []
        enabled = {rule['name'] for rule in config['channels'] if rule['enabled']}
        for rule in config['channels']:
            if not rule['enabled']:
                continue
            self._mark_duplicates()
            self._mark_duplicates()
            owner = self._duplicate_owner(rule['name'])
            if owner and owner in enabled and not force:
                # 同一个频道的另一种写法（用户名 / 数字 ID），正本这轮会抓：跳过，避免重复抓取和转存。
                # 正本被禁用或已从配置里移除时不跳过，否则这个频道就谁都不抓了。
                continue
            name = rule['name']
            try:
                results.append((name, await self.refresh(name)))
            except Exception as exc:
                self._remember(name, state='error', error='频道读取失败：' + type(exc).__name__)
                results.append((name, 0))
        self._mark_duplicates()
        return results

    def _duplicate_owner(self, name):
        row = self.store.db.execute('SELECT duplicate_of FROM channel_state WHERE name=?',
                                    (name,)).fetchone()
        return row['duplicate_of'] if row else None

    def next_delay(self):
        config = self.config()
        if config['schedule_mode'] == 'cron' and config['cron']:
            try:
                now = datetime.now()
                return max(30.0, (croniter(config['cron'], now).get_next(datetime) - now).total_seconds())
            except (ValueError, KeyError):
                pass
        return float(config['interval'])

    def start(self):
        if self.task is None:
            self.task = asyncio.create_task(self.loop())

    async def close(self):
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
            self.task = None

    async def loop(self):
        while True:
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.store.event('channel', '频道轮询异常：%s' % str(exc)[:160])
            await self.sleep(self.next_delay())
