"""Read-only resource search across configured sites and Telegram channels."""
import asyncio
import ipaddress
import json
import re
from itertools import zip_longest
from typing import Literal
from urllib.parse import urlsplit

import httpx
from fastapi import Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

from strimkeep.workers.channel_monitor import normalize_channel
from strimkeep.domain.media import normal_title
from strimkeep.app.resource_inbox import candidates
from strimkeep.adapters.telegram_session import SessionError
from strimkeep.app.transfer import shares


SETTING = 'resource_search_sources'
MAX_SITES = 8
MAX_CHANNELS = 8
MAX_RESULTS = 100
MAX_RESPONSE_BYTES = 1024 * 1024
SEARCH_TIMEOUT = 10
TTD_SOURCES = ('re0', 'guanying', 'seedhub')
TTD_DEFAULT_SOURCES = ('re0',)
PAN_TYPES = {'115': 'share', 'magnet': 'magnet', 'ed2k': 'ed2k'}
LABELS = {'share': '115 网盘', 'magnet': '磁力', 'ed2k': 'ED2K'}


def validate_base(value):
    value = value.strip().rstrip('/')
    if not value or re.search(r'[\s\\]', value):
        raise ValueError('请输入有效的服务地址。')
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError:
        raise ValueError('服务地址无效。') from None
    if (parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username is not None
            or parsed.password is not None or parsed.query or parsed.fragment
            or parsed.path or (port is not None and not 1 <= port <= 65535)):
        raise ValueError('请填写不含路径和凭据的 HTTP(S) 服务地址。')
    host = parsed.hostname.lower()
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    if address and (address.is_link_local or address.is_unspecified or address.is_multicast
                    or address.is_reserved):
        raise ValueError('请选择可访问的站点地址。')
    if parsed.scheme == 'http' and not (host == 'localhost' or
                                         (address and (address.is_private or address.is_loopback))):
        raise ValueError('公网或域名地址请使用 HTTPS。')
    try:
        return str(httpx.URL(value)).rstrip('/')
    except httpx.InvalidURL:
        raise ValueError('服务地址无效。') from None


class SearchSite(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    # Prowlarr aggregates many indexers. TTD is also supported directly for
    # TgtoDrive's documented `/api/media/resources/*` OpenAPI.
    kind: Literal['pansou', 'prowlarr', 'ttd'] = 'pansou'
    name: str = Field(min_length=1, max_length=60)
    base_url: str = Field(min_length=1, max_length=300)
    api_key: str = Field(default='', max_length=300)
    api_key_configured: bool = Field(default=False, exclude=True)
    enabled: bool = True

    @model_validator(mode='after')
    def validate_site(self):
        self.base_url = validate_base(self.base_url)
        return self


class DiscoveryConfig(BaseModel):
    model_config = ConfigDict(extra='forbid')
    telegram_channels: list[str] = Field(default_factory=list, max_length=MAX_CHANNELS)
    sites: list[SearchSite] = Field(default_factory=list, max_length=MAX_SITES)

    @model_validator(mode='after')
    def unique_sources(self):
        self.telegram_channels = list(dict.fromkeys(
            normalize_channel(channel, strict=True) for channel in self.telegram_channels))
        if (len({site.base_url for site in self.sites}) != len(self.sites)
                or len({site.name.casefold() for site in self.sites}) != len(self.sites)):
            raise ValueError('站点名称和服务地址都不能重复。')
        return self


class SearchInput(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=200)
    tmdb_id: int = Field(gt=0)
    media_type: str = Field(pattern='^(movie|tv)$')
    year: str = Field(default='', pattern='^(|[0-9]{4})$')


class SourceError(ValueError):
    pass


class ResolveInput(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    site: str = Field(default='', max_length=60)
    slug: str = Field(min_length=1, max_length=300)
    provider: str = Field(default='115', pattern='^115$')
    source: str = Field(default='re0', pattern='^(re0|guanying|seedhub)$')


def resource_items(text, title, source, *, kind=None, published_at=''):
    """Accept the link types our existing transfer and offline routes support."""
    out = []
    for key, url, link_type in candidates(text[:16000]):
        if link_type not in LABELS or (kind and kind != link_type) or len(url) > 4096:
            continue
        if link_type == 'magnet':
            if not re.fullmatch(r'magnet:[0-9a-f]{40}', key):
                continue
        elif link_type == 'ed2k' and not key.startswith('ed2k:'):
            continue
        out.append({
            'key': key, 'link': url, 'link_type': link_type, 'title': title[:200],
            'source_names': [source], 'provider_label': LABELS[link_type],
            'remark': text[:400] if kind is None else '', 'published_at': published_at[:64],
        })
    return out[:20]


def relevant_items(items, title):
    """Drop obvious cross-title noise returned by fuzzy site/channel searches.

    TTD is excluded by its caller because its result is already resolved by TMDB
    ID.  For PanSou/Prowlarr/Telegram, the title or message must contain the
    normalized query (or a meaningful query token); otherwise a search for
    "奥德赛" would surface unrelated channel posts such as "街头霸王".
    """
    query = normal_title(title)
    if not query:
        return items
    tokens = [normal_title(part) for part in re.split(r'[\s:：·\-—_/]+', title)
              if len(normal_title(part)) >= 3 and normal_title(part) not in
              ('the', 'and', 'for', 'with')]
    kept = []
    for item in items:
        haystack = normal_title(str(item.get('title') or ''))
        if query in haystack or any(token in haystack for token in tokens):
            kept.append(item)
    return kept


async def read_response(http, method, url, *, timeout=SEARCH_TIMEOUT, **kwargs):
    async with http.stream(method, url, **kwargs,
                           timeout=timeout, follow_redirects=False) as response:
        if response.status_code in (401, 403):
            raise SourceError('站点拒绝访问，请检查授权与接口权限。')
        if response.status_code != 200:
            raise SourceError(f'站点返回 HTTP {response.status_code}。')
        body = bytearray()
        async for chunk in response.aiter_bytes(chunk_size=65536):
            if len(body) + len(chunk) > MAX_RESPONSE_BYTES:
                raise SourceError('站点返回的结果过大。')
            body.extend(chunk)
    return body


async def search_pansou(http, site, title):
    payload = {'kw': title, 'res': 'merge', 'cloud_types': list(PAN_TYPES)}
    data = json.loads(await read_response(http, 'POST', site.base_url + '/api/search', json=payload))
    if isinstance(data, dict) and 'code' in data:
        data = data.get('data') if data['code'] == 0 else None
    merged = data.get('merged_by_type') if isinstance(data, dict) else None
    # Servers omit the merged field when no links match the requested disk types.
    if merged is None and isinstance(data, dict) and type(data.get('total')) is int:
        return []
    if not isinstance(merged, dict):
        raise SourceError('返回格式不符合 PanSou 搜索接口。')
    items = []
    for disk_type, kind in PAN_TYPES.items():
        entries = merged.get(disk_type)
        if not isinstance(entries, list):
            continue
        for entry in entries[:MAX_RESULTS + 1]:
            if not isinstance(entry, dict) or not isinstance(entry.get('url'), str):
                continue
            url = entry['url']
            password = entry.get('password')
            text = f'{url} 提取码：{password}' if kind == 'share' and isinstance(password, str) else url
            label = str(entry.get('note') or title)
            items.extend(resource_items(text, label, site.name, kind=kind,
                                        published_at=str(entry.get('datetime') or '')))
    return relevant_items(items, title)


async def search_prowlarr(http, site, title, year=''):
    """Search one Prowlarr instance.

    Prowlarr owns the per-indexer adapters (including TTD).  We deliberately
    accept only magnet links here: Usenet/.torrent download URLs are returned
    by Prowlarr too, but submitting them to 115 offline would create a task for
    a .torrent file rather than the video.
    """
    if not site.api_key:
        raise SourceError('Prowlarr API Key 未配置。')
    query = str(title or '').strip()
    if year and str(year) not in query:
        query = f'{query} {year}'
    payload = await read_response(
        http, 'GET', site.base_url + '/api/v1/search',
        params={'query': query, 'type': 'search', 'limit': MAX_RESULTS},
        headers={'X-Api-Key': site.api_key, 'Accept': 'application/json'})
    data = json.loads(payload)
    releases = data if isinstance(data, list) else (
        data.get('releases') or data.get('results') or [] if isinstance(data, dict) else [])
    items = []
    for release in releases[:MAX_RESULTS]:
        if not isinstance(release, dict):
            continue
        label = str(release.get('title') or title)[:200]
        link = str(release.get('magnetUrl') or '').strip()
        if not link:
            candidate = str(release.get('downloadUrl') or release.get('guid') or '').strip()
            if candidate.lower().startswith('magnet:'):
                link = candidate
        if not link.lower().startswith('magnet:'):
            continue
        items.extend(resource_items(
            link, label, site.name, kind='magnet',
            published_at=str(release.get('publishDate') or release.get('publish_date') or '')))
    return relevant_items(items, title)


def _ttd_text(item, *keys):
    for key in keys:
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()[:10000]
    return ''


def _ttd_tags(item):
    tags = []
    for key in ('resolution', 'quality', 'size'):
        value = item.get(key)
        if isinstance(value, (str, int, float)) and str(value).strip():
            tags.append(str(value).strip()[:80])
    for key in ('resource_spec_tags', 'technical_tags', 'subtitle_languages',
                'subtitle_types', 'source_tags'):
        value = item.get(key)
        if isinstance(value, list):
            tags.extend(str(entry)[:80] for entry in value[:12] if isinstance(entry, str))
    return list(dict.fromkeys(tags))[:10]


def _ttd_list(item, key):
    value = item.get(key)
    if not isinstance(value, list):
        return []
    return [str(entry)[:80] for entry in value[:12] if isinstance(entry, str)]


def _ttd_meta(item):
    """Keep the TTD fields the old resource cards exposed, without trusting types."""
    points = item.get('unlock_points')
    unlocked = item.get('unlocked_users_count')
    episode = item.get('episode') if isinstance(item.get('episode'), dict) else {}
    return {
        'validate_status': _ttd_text(item, 'validate_status')[:40],
        'validation_label': _ttd_text(item, 'validation_label')[:80],
        'validate_message': _ttd_text(item, 'validate_message')[:300],
        'is_unlocked': item.get('is_unlocked') is True,
        'unlocked_users_known': item.get('unlocked_users_known') is True,
        'unlocked_users_count': unlocked if type(unlocked) is int and 0 <= unlocked <= 10000000 else None,
        'unlock_points': points if type(points) in (int, float) and 0 <= points <= 100000 else None,
        'resource_specification': _ttd_text(item, 'resource_specification')[:300],
        'resource_spec_tags': _ttd_list(item, 'resource_spec_tags'),
        'technical_tags': _ttd_list(item, 'technical_tags'),
        'subtitle_languages': _ttd_list(item, 'subtitle_languages'),
        'subtitle_types': _ttd_list(item, 'subtitle_types'),
        'source_tags': _ttd_list(item, 'source_tags'),
        'release_group': _ttd_text(item, 'release_group')[:80],
        'channel_title': _ttd_text(item, 'channel_title')[:120],
        'is_official': item.get('is_official') is True,
        'episode': {
            key: episode.get(key) for key in ('season_num', 'episode_num', 'end_episode_num')
            if type(episode.get(key)) is int and 0 <= episode[key] <= 10000
        },
    }


def _ttd_item(raw, site, title, default_source='re0'):
    if not isinstance(raw, dict):
        return None
    source = str(raw.get('source') or default_source)[:40]
    provider = str(raw.get('provider') or '115')[:40]
    slug = str(raw.get('slug') or '')[:300]
    label = str(raw.get('title') or title or 'TTD 资源')[:200]
    remark = _ttd_text(raw, 'remark', 'message_text', 'message_body')[:400]
    published = _ttd_text(raw, 'published_at')[:64]
    text = ' '.join(_ttd_text(raw, key) for key in
                    ('message_text', 'message_body', 'url', 'share_url'))
    direct = resource_items(text, label, site.name, published_at=published)
    common = {
        'title': label,
        'source_names': [site.name],
        'remark': remark,
        'published_at': published,
        'tags': _ttd_tags(raw),
        'provider': provider,
        'source': source,
        'slug': slug,
        'size': str(raw.get('size') or '')[:80],
        'resolution': str(raw.get('resolution') or '')[:80],
        'quality': str(raw.get('quality') or '')[:80],
        'sharer': str(raw.get('sharer') or '')[:80],
        **_ttd_meta(raw),
    }
    if direct:
        item = dict(direct[0])
        item.update(common)
        item['link_type'] = item.get('link_type') or 'share'
        item['provider_label'] = item.get('provider_label') or '115 网盘'
        return item
    if provider != '115' or not slug:
        return None
    return {
        **common,
        'key': 'ttd:%s:%s:%s' % (site.name, source, slug),
        'link': '',
        'link_type': 'share',
        'provider_label': '115 网盘',
        'resolve': {'site': site.name, 'slug': slug, 'provider': '115',
                    'source': source if source in TTD_SOURCES else default_source},
    }


async def search_ttd(http, site, title, year='', tmdb_id=0, media_type='movie', sources=None):
    """Search TgtoDrive's TTD OpenAPI.

    TTD returns metadata and a slug; the 115 share link is only obtained through
    the explicit copy-link endpoint because it may consume account points.  The
    selected upstream sources are a hard filter: only those TTD providers are
    queried, so the same choice applies to both follow and backfill checks.
    """
    if not site.api_key:
        raise SourceError('TTD OpenAPI 令牌未配置。')
    if not tmdb_id:
        raise SourceError('TTD 搜索需要 TMDB ID。')
    selected = tuple(source for source in (sources or TTD_DEFAULT_SOURCES)
                     if source in TTD_SOURCES) or TTD_DEFAULT_SOURCES
    payload = {
        'title': title.strip(), 'tmdb_id': int(tmdb_id),
        'media_type': media_type if media_type in ('movie', 'tv') else 'movie',
        'year': year, 'sources': list(selected), 'aliases': [],
        'provider': '', 'preferences': {},
    }
    data = json.loads(await read_response(
        http, 'POST', site.base_url + '/api/media/resources/search',
        json=payload, headers={'Authorization': 'Bearer ' + site.api_key,
                               'Accept': 'application/json'},
        timeout=60))
    if (not isinstance(data, dict) or data.get('success') is not True
            or not isinstance(data.get('data'), dict)):
        raise SourceError('TTD 返回了无法识别的搜索结果。')
    result = data['data']
    raw_items, errors = result.get('items'), result.get('errors')
    if not isinstance(raw_items, list):
        raise SourceError('TTD 搜索结果格式不完整。')
    if not raw_items and isinstance(errors, list) and errors:
        first = errors[0]
        detail = first.get('message') if isinstance(first, dict) else first
        raise SourceError('TTD 搜索失败：' + str(detail or '上游来源不可用')[:200])
    items = []
    for raw in raw_items[:MAX_RESULTS + 1]:
        item = _ttd_item(raw, site, title)
        if item:
            items.append(item)
    return items


async def search_site(http, site, title, year='', tmdb_id=0, media_type='movie', ttd_sources=None):
    if site.kind == 'prowlarr':
        return await search_prowlarr(http, site, title, year)
    if site.kind == 'ttd':
        return await search_ttd(http, site, title, year, tmdb_id, media_type, ttd_sources)
    return await search_pansou(http, site, title)


async def search_channel(telegram, channel, source, title):
    messages = await telegram.search_channel(channel, title)
    items = []
    for message in messages:
        text = message['text']
        label = next((line.strip() for line in text.splitlines() if line.strip()), title)
        # Some channel posts only have an inline button or an embedded text link.
        content = '\n'.join([text, *message['links']])
        items.extend(resource_items(content, label, source, published_at=message['published_at']))
    return relevant_items(items, title)


async def search_source(name, search):
    try:
        async with asyncio.timeout(SEARCH_TIMEOUT):
            items = await search
        return {'name': name, 'found': len({item['key'] for item in items})}, items
    except (TimeoutError, httpx.TimeoutException):
        error = '搜索超时。'
    except SourceError as exc:
        error = str(exc)
    except SessionError as exc:
        error = str(exc)
    except (ValueError, httpx.HTTPError):
        error = '站点连接失败或返回了无法读取的结果。'
    return {'name': name, 'error': error}, []


def merge_results(groups):
    merged = {}
    truncated = False
    for row in zip_longest(*groups):
        for item in filter(None, row):
            key = item['key']
            current = merged.get(key)
            if current is not None:
                current['source_names'] = list(dict.fromkeys(current['source_names'] + item['source_names']))
                if '?password=' in item['link'] and '?password=' not in current['link']:
                    current['link'] = item['link']
            elif len(merged) < MAX_RESULTS:
                merged[key] = item
            else:
                truncated = True
    return list(merged.values()), truncated


def discovery_config(store):
    return DiscoveryConfig.model_validate(store.get(SETTING, {}))


async def resource_snapshots(store, http, telegram, title, *, year='', tmdb_id=0,
                             media_type='movie', ttd_sources=None):
    cfg = discovery_config(store)
    titles = {row['name']: row['title'] for row in
              store.db.execute('SELECT name,title FROM channel_state')}

    async def indexed(index, name, search, *args):
        return index, await search_source(name, search(*args))

    sources = [(site.name, search_site, (http, site, title, year, tmdb_id, media_type, ttd_sources))
               for site in cfg.sites if site.enabled]
    for channel in cfg.telegram_channels:
        label = titles.get(channel) or channel
        sources.append((label, search_channel, (telegram, channel, label, title)))
    tasks = [asyncio.create_task(indexed(index, name, search, *args))
             for index, (name, search, args) in enumerate(sources)]
    completed = {}
    try:
        for ready in asyncio.as_completed(tasks):
            index, result = await ready
            completed[index] = result
            status, groups = zip(*(completed[key] for key in sorted(completed)))
            items, truncated = merge_results([list(map(dict, group)) for group in groups])
            yield {'items': items, 'sources': status, 'truncated': truncated}
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def discover_resources(store, http, telegram, title, year='', *, tmdb_id=0,
                             media_type='movie', ttd_sources=None):
    snapshots = resource_snapshots(store, http, telegram, title, year=year,
                                   tmdb_id=tmdb_id, media_type=media_type,
                                   ttd_sources=ttd_sources)
    final = {'items': [], 'sources': [], 'truncated': False}
    async for final in snapshots:
        pass
    return final


def install_resource_discovery(app, store, admin):
    legacy_base = str(store.get('resource_discovery_base', '') or '').strip()
    legacy_token = str(store.get('resource_discovery_token', '') or '').strip()
    saved = store.get(SETTING, {})
    old_sites = saved.get('sites', [])
    # Retired experimental Torznab entries were not compatible with Prowlarr's
    # API shape.  Keep valid Prowlarr/PanSou/TTD entries and their encrypted keys.
    sites = [{key: value for key, value in site.items() if key != 'api_key' or value}
             for site in old_sites if site.get('kind') != 'torznab']
    if legacy_base and legacy_token and not any(site.get('kind') == 'ttd' for site in sites):
        sites.append({'kind': 'ttd', 'name': 'TTD', 'base_url': legacy_base,
                      'api_key': legacy_token, 'enabled': True})
    if 're0' in saved or sites != old_sites:
        saved.pop('re0', None)
        saved['sites'] = sites
        store.set_many({SETTING: saved})
    store.forget(('resource_discovery_base', 'resource_discovery_token'))

    def public_site(site):
        data = site.model_dump()
        data['api_key_configured'] = bool(data.pop('api_key', ''))
        data['api_key'] = ''
        return data

    def channel_options():
        monitor = app.state.organizer.channels
        titles = {row['name']: row['title'] for row in
                  store.db.execute('SELECT name,title FROM channel_state')}
        return [{'name': row['name'], 'title': titles.get(row['name']) or row['name']}
                for row in monitor.config()['channels']]

    @app.get('/api/v1/explore/resource-config', dependencies=[Depends(admin)])
    async def config():
        cfg = discovery_config(store)
        return {
            'telegram_channels': cfg.telegram_channels, 'channels': channel_options(),
            'telegram_logged_in': app.state.organizer.telegram.status()['logged_in'],
            'sites': [public_site(site) for site in cfg.sites],
        }

    @app.put('/api/v1/explore/resource-config', dependencies=[Depends(admin)])
    async def save(body: DiscoveryConfig):
        old = discovery_config(store)
        old_keys = {(site.kind, site.name, site.base_url): site.api_key for site in old.sites}
        sites = []
        for index, site in enumerate(body.sites):
            key = site.api_key.strip() or old_keys.get((site.kind, site.name, site.base_url), '')
            if not key and index < len(old.sites) and old.sites[index].kind == site.kind:
                key = old.sites[index].api_key
            if site.kind in ('prowlarr', 'ttd') and not key:
                raise HTTPException(422, 'Prowlarr 和 TTD 需要填写 API Key 或 OpenAPI 令牌。')
            sites.append(site.model_copy(update={'api_key': key}))
        payload = body.model_dump()
        payload['sites'] = []
        for site in sites:
            item = site.model_dump()
            if not item.get('api_key'):
                item.pop('api_key', None)
            payload['sites'].append(item)
        store.set_many({SETTING: payload})
        return await config()

    @app.get('/api/v1/explore/resources/events', dependencies=[Depends(admin)])
    async def search_events(title: str = Query(min_length=1, max_length=200),
                            year: str = Query(default='', pattern='^(|[0-9]{4})$'),
                            tmdb_id: int = Query(default=0, ge=0),
                            media_type: str = Query(default='movie', pattern='^(movie|tv)$')):
        async def stream():
            count = 0
            yield ': search started\n\n'
            async for result in resource_snapshots(store, app.state.http, app.state.organizer.telegram,
                                                   title.strip(), year=year, tmdb_id=tmdb_id,
                                                   media_type=media_type):
                count += 1
                yield 'event: results\ndata: ' + json.dumps(result, ensure_ascii=False) + '\n\n'
            yield 'event: done\ndata: ' + str(count) + '\n\n'

        return StreamingResponse(stream(), media_type='text/event-stream',
                                 headers={'X-Accel-Buffering': 'no', 'Cache-Control': 'no-cache, no-transform'})

    @app.post('/api/v1/explore/resources', dependencies=[Depends(admin)])
    async def search(body: SearchInput):
        results = await discover_resources(store, app.state.http, app.state.organizer.telegram,
                                           body.title, year=body.year, tmdb_id=body.tmdb_id,
                                           media_type=body.media_type)
        if not results['sources']:
            raise HTTPException(409, '请在「系统设置 → 资源来源」添加站点或选择要搜索的 Telegram 频道。')
        return results

    @app.post('/api/v1/explore/resources/resolve', dependencies=[Depends(admin)])
    async def resolve(body: ResolveInput):
        cfg = discovery_config(store)
        ttd_sites = [site for site in cfg.sites if site.kind == 'ttd' and site.enabled]
        site = next((item for item in ttd_sites if body.site and item.name == body.site), None)
        if site is None and not body.site and len(ttd_sites) == 1:
            site = ttd_sites[0]
        if site is None:
            raise HTTPException(409, '请选择已启用且名称匹配的 TTD 来源。')
        if not site.api_key:
            raise HTTPException(409, 'TTD OpenAPI 令牌未配置。')
        try:
            response = await app.state.http.post(
                site.base_url + '/api/media/resources/copy-link',
                json={'source': body.source, 'provider': body.provider, 'slug': body.slug},
                headers={'Authorization': 'Bearer ' + site.api_key,
                         'Accept': 'application/json'},
                timeout=60, follow_redirects=False)
            if response.status_code != 200:
                raise HTTPException(502, 'TTD 未返回可用链接；请先到 TTD 核查是否已经解锁，再决定是否重试。')
            payload = response.json()
        except (httpx.HTTPError, ValueError):
            raise HTTPException(502, 'TTD 取链结果未确认；请先到 TTD 核查，再决定是否重试。') from None
        data = payload.get('data') if isinstance(payload, dict) else None
        if (not isinstance(payload, dict) or payload.get('success') is not True
                or not isinstance(data, dict)):
            raise HTTPException(502, 'TTD 未返回可用链接，请先到 TTD 核查。')
        try:
            parsed = shares(str(data.get('share_url') or ''))
        except ValueError:
            parsed = []
        if len(parsed) != 1:
            raise HTTPException(502, 'TTD 未返回可用的 115 分享链接。')
        share = parsed[0]
        return {'share_url': 'https://115.com/s/' + share['share_code'] +
                ('?password=' + share['receive_code'] if share['receive_code'] else '')}
