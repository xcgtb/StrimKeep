import json

import httpx
import pytest
from fastapi.testclient import TestClient

from strimkeep.api.main import create_app
from strimkeep.app.resource_discovery import merge_results, relevant_items, resource_items, validate_base
from strimkeep.persistence.store import Store
from test_app import FakeCloud


def test_relevant_items_drops_cross_title_noise():
    items = [
        {'title': '🎬 奥德赛 (2026) 2160p', 'remark': ''},
        {'title': '🎬 街头霸王 (2026) 1080p', 'remark': '格斗游戏改编'},
        {'title': '🎬 狂野时代 (2025) 4K', 'remark': '正文里提到了奥德赛'},
        {'title': 'The Odyssey 2026 REMUX', 'remark': ''},
    ]
    assert [item['title'] for item in relevant_items(items, '奥德赛')] == [
        '🎬 奥德赛 (2026) 2160p']
    assert len(relevant_items(items, 'The Odyssey')) == 1


def test_search_normalizes_links_and_keeps_their_origins():
    assert validate_base('http://192.168.1.10:8888/') == 'http://192.168.1.10:8888'
    for value in ('', 'http://example.org', 'http://u:p@192.168.1.10', 'https://example.org/path',
                  'https://example.org\\@192.168.1.10', 'http://169.254.169.254', 'file:///tmp/x'):
        with pytest.raises(ValueError):
            validate_base(value)
    tg = resource_items(
        'https://115cdn.com/s/abc123 提取码：abcd\nhttps://example.org/details\nmagnet:?dn=movie',
        '示例片名', 'TG')
    site = resource_items('https://115.com/s/abc123', '示例片名', '盘搜')
    magnet = resource_items('magnet:?xt=urn:btih:' + 'A' * 32, '示例', '盘搜')
    same_magnet = resource_items('magnet:?xt=urn:btih:' + '0' * 40, '示例', '另一个站')
    items, truncated = merge_results([site + magnet, tg + same_magnet])
    assert not truncated
    assert [(item['key'], item['source_names']) for item in items] == [
        ('share:abc123', ['盘搜', 'TG']), ('magnet:' + '0' * 40, ['盘搜', '另一个站'])]
    assert items[0]['link'] == 'https://115.com/s/abc123?password=abcd'


def test_aggregation_and_legacy_token_removal(tmp_path, monkeypatch):
    monkeypatch.setenv('ADMIN_USERNAME', 'admin')
    monkeypatch.setenv('ADMIN_PASSWORD', 'test-password-1234')
    data = tmp_path / 'data'
    previous = Store(data, 'admin', 'test-password-1234')
    previous.set_many({'resource_discovery_base': 'https://legacy.example',
                       'resource_discovery_token': 'legacy-token'})
    previous.close()
    app = create_app(data, tmp_path / 'strm', FakeCloud)
    seen = []

    def handler(request):
        seen.append(request.url.host)
        assert request.url.path == '/api/search'
        assert 'authorization' not in request.headers
        assert json.loads(request.content) == {
            'kw': '示例片名', 'res': 'merge', 'cloud_types': ['115', 'magnet', 'ed2k']}
        if request.url.host == 'broken.example':
            return httpx.Response(302, headers={'Location': 'https://elsewhere.example'})
        return httpx.Response(200, json={'code': 0, 'data': {'total': 2, 'merged_by_type': {
            '115': [{'url': 'https://115.com/s/example', 'password': 'abcd', 'note': '示例片名 4K 版本'}],
            'magnet': [{'url': 'magnet:?xt=urn:btih:' + 'a' * 40}],
        }}})

    async def tg_search(name, title):
        assert name in ('movies_example', '-1001234567')
        assert title == '示例片名'
        return [{'text': '示例片名\n1080p 版本', 'links': ['https://115.com/s/example'],
                 'published_at': '2026-11-26T10:00:00+00:00'}]

    settings = '/api/v1/explore/resource-config'
    search = '/api/v1/explore/resources'
    body = {'title': '示例片名', 'tmdb_id': 42, 'media_type': 'movie', 'year': '2026'}
    with TestClient(app) as client:
        assert client.get(settings).status_code == 401
        login = client.post('/api/v1/auth/login', json={'username': 'admin', 'password': 'test-password-1234'})
        client.headers['X-CSRF-Token'] = login.json()['csrf']
        config = client.get(settings)
        assert config.status_code == 200
        assert [site['kind'] for site in config.json()['sites']] == ['ttd']
        assert config.json()['sites'][0]['base_url'] == 'https://legacy.example'
        assert app.state.store.get('resource_discovery_token', None) is None
        assert app.state.store.get('resource_discovery_base', None) is None
        monitor = {'channels': [{'name': 'monitored_channel', 'enabled': False}]}
        app.state.store.set_many({'channel_monitor': monitor})
        monkeypatch.setattr(app.state.organizer.telegram, 'search_channel', tg_search)
        assert client.put(settings, json={'telegram_channels': ['https://t.me/+invite']}).status_code == 422
        sites = [
            {'name': '盘搜', 'base_url': 'https://search.example'},
            {'name': '不可用', 'base_url': 'https://broken.example'},
            {'name': '已停用', 'base_url': 'https://disabled.example', 'enabled': False},
        ]
        config = client.put(settings, json={
            'sites': sites, 'telegram_channels': ['https://t.me/movies_example', '-1001234567'],
        })
        assert config.status_code == 200
        assert 'legacy' not in config.text
        assert config.json()['telegram_channels'] == ['movies_example', '-1001234567']
        assert app.state.store.get('channel_monitor') == monitor
        assert config.json()['sites'][2]['enabled'] is False
        assert client.put(settings, json={'sites': [sites[0], {**sites[0], 'name': '不同名称'}]}).status_code == 422
        original_http = app.state.http
        mock_http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        app.state.http = mock_http
        try:
            response = client.post(search, json=body)
            assert response.status_code == 200
            result = response.json()
            assert result['items'][0]['source_names'] == ['盘搜', 'movies_example', '-1001234567']
            assert result['items'][0]['link'] == 'https://115.com/s/example?password=abcd'
            assert result['items'][1]['link_type'] == 'magnet'
            assert 'HTTP 302' in result['sources'][1]['error']
            assert set(seen) == {'search.example', 'broken.example'}
        finally:
            app.state.http = original_http
            client.portal.call(mock_http.aclose)
        assert client.post(search + '/resolve', json={}).status_code == 422



def test_retired_search_sources_are_removed_without_losing_active_sources(tmp_path, monkeypatch):
    monkeypatch.setenv('ADMIN_USERNAME', 'admin')
    monkeypatch.setenv('ADMIN_PASSWORD', 'test-password-1234')
    data = tmp_path / 'data'
    retired = {'kind': 'torznab', 'name': 'Tracker', 'base_url': 'https://tracker.example/1/api',
               'api_key': 'tracker-key'}
    site = {'kind': 'pansou', 'name': '盘搜', 'base_url': 'http://127.0.0.1:8888', 'enabled': True}
    channels = ['movies_example']
    previous = Store(data, 'admin', 'test-password-1234')
    previous.set_many({'resource_search_sources': {
        'sites': [retired, {**site, 'api_key': ''}],
        'telegram_channels': channels,
        're0': {'enabled': True, 'client_id': 'retired-app', 'app_secret': 'retired-secret',
                'access_token': 'retired-token', 'refresh_token': 'retired-refresh'},
    }})
    previous.close()
    app = create_app(data, tmp_path / 'strm', FakeCloud)
    with TestClient(app) as client:
        login = client.post('/api/v1/auth/login', json={'username': 'admin', 'password': 'test-password-1234'})
        client.headers['X-CSRF-Token'] = login.json()['csrf']
        settings = '/api/v1/explore/resource-config'
        assert app.state.store.get('resource_search_sources') == {'sites': [site], 'telegram_channels': channels}
        config = client.get(settings)
        assert config.status_code == 200
        public_site = config.json()['sites'][0]
        assert {key: value for key, value in public_site.items()
                if key not in ('api_key', 'api_key_configured')} == site
        assert public_site['api_key'] == '' and public_site['api_key_configured'] is False
        assert config.json()['telegram_channels'] == channels
        assert client.put(settings, json={'sites': [retired]}).status_code == 422
        assert client.post('/api/v1/explore/re0/authorize', json={}).status_code in (404, 405)


def test_prowlarr_provider_keeps_key_and_accepts_only_magnets(tmp_path, monkeypatch):
    monkeypatch.setenv('ADMIN_USERNAME', 'admin')
    monkeypatch.setenv('ADMIN_PASSWORD', 'test-password-1234')
    app = create_app(tmp_path / 'data', tmp_path / 'strm', FakeCloud)
    seen = []

    def handler(request):
        seen.append(request)
        assert request.url.path == '/api/v1/search'
        assert request.headers['x-api-key'] == 'prowlarr-secret'
        assert request.url.params['query'] == '示例片名 2026'
        return httpx.Response(200, json=[
            {'title': '示例片名.2026.1080p', 'magnetUrl': 'magnet:?xt=urn:btih:' + 'c' * 40},
            {'title': '只有种子', 'downloadUrl': 'https://indexer.example/file.torrent'},
            {'title': '直链视频', 'downloadUrl': 'https://cdn.example/movie.mkv'},
        ])

    settings = '/api/v1/explore/resource-config'
    with TestClient(app) as client:
        login = client.post('/api/v1/auth/login', json={'username': 'admin', 'password': 'test-password-1234'})
        client.headers['X-CSRF-Token'] = login.json()['csrf']
        site = {'kind': 'prowlarr', 'name': 'Prowlarr', 'base_url': 'https://prowlarr.example',
                'api_key': 'prowlarr-secret', 'enabled': True}
        response = client.put(settings, json={'sites': [site], 'telegram_channels': []})
        assert response.status_code == 200
        public_site = response.json()['sites'][0]
        assert public_site['api_key'] == '' and public_site['api_key_configured'] is True
        assert app.state.store.get('resource_search_sources')['sites'][0]['api_key'] == 'prowlarr-secret'
        # Saving the masked form must not erase the encrypted key.
        assert client.put(settings, json={'sites': [{**site, 'api_key': ''}], 'telegram_channels': []}).status_code == 200
        assert app.state.store.get('resource_search_sources')['sites'][0]['api_key'] == 'prowlarr-secret'
        original_http = app.state.http
        mock_http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        app.state.http = mock_http
        try:
            result = client.post('/api/v1/explore/resources', json={
                'title': '示例片名', 'tmdb_id': 42, 'media_type': 'movie', 'year': '2026'})
            assert result.status_code == 200
            payload = result.json()
            assert [item['link_type'] for item in payload['items']] == ['magnet']
            assert payload['items'][0]['source_names'] == ['Prowlarr']
            assert len(seen) == 1
        finally:
            app.state.http = original_http
            client.portal.call(mock_http.aclose)
        assert client.put(settings, json={'sites': [{**site, 'api_key': ''}],
                                          'telegram_channels': []}).status_code == 200
        assert client.put(settings, json={'sites': [{**site, 'api_key': 'new-secret'}],
                                          'telegram_channels': []}).status_code == 200
        assert app.state.store.get('resource_search_sources')['sites'][0]['api_key'] == 'new-secret'


def test_ttd_provider_search_resolve_and_masked_token(tmp_path, monkeypatch):
    monkeypatch.setenv('ADMIN_USERNAME', 'admin')
    monkeypatch.setenv('ADMIN_PASSWORD', 'test-password-1234')
    app = create_app(tmp_path / 'data', tmp_path / 'strm', FakeCloud)
    seen = []

    def handler(request):
        seen.append(request)
        if request.url.path.endswith('/api/media/resources/search'):
            assert request.headers['authorization'] == 'Bearer ttd-token'
            assert json.loads(request.content) == {
                'title': '示例片名', 'tmdb_id': 42, 'media_type': 'movie',
                'year': '2026', 'sources': ['re0'],
                'aliases': [], 'provider': '', 'preferences': {},
            }
            return httpx.Response(200, json={'success': True, 'data': {'items': [{
                'title': '示例片名 2160p', 'provider': '115', 'source': 're0',
                'slug': 'ttd-slug', 'remark': '杜比视界版本', 'size': '20GB',
                'resolution': '2160p', 'resource_spec_tags': ['杜比视界'],
                'validate_status': 'valid', 'validation_label': '有效',
                'validate_message': '链接可用', 'unlock_points': 8,
                'unlocked_users_known': True, 'unlocked_users_count': 144,
                'sharer': '测试发布者', 'resource_specification': '2160p.REMUX.HDR',
                'technical_tags': ['HDR'], 'subtitle_languages': ['简英双语'],
                'subtitle_types': ['内封'], 'source_tags': ['蓝光原盘/REMUX'],
                'release_group': 'TEST', 'channel_title': '测试频道',
                'is_official': False, 'episode': {'season_num': 1, 'episode_num': 2},
            }], 'errors': []}})
        if request.url.path.endswith('/api/media/resources/copy-link'):
            assert request.headers['authorization'] == 'Bearer ttd-token'
            assert json.loads(request.content) == {
                'source': 're0', 'provider': '115', 'slug': 'ttd-slug'}
            return httpx.Response(200, json={'success': True, 'data': {
                'share_url': 'https://115.com/s/ttdshare?password=abcd'}})
        return httpx.Response(404)

    settings = '/api/v1/explore/resource-config'
    with TestClient(app) as client:
        login = client.post('/api/v1/auth/login',
                            json={'username': 'admin', 'password': 'test-password-1234'})
        client.headers['X-CSRF-Token'] = login.json()['csrf']
        site = {'kind': 'ttd', 'name': 'TTD', 'base_url': 'http://127.0.0.1:12366',
                'api_key': 'ttd-token', 'enabled': True}
        response = client.put(settings, json={'sites': [site], 'telegram_channels': []})
        assert response.status_code == 200
        public_site = response.json()['sites'][0]
        assert public_site['api_key'] == '' and public_site['api_key_configured'] is True
        assert app.state.store.get('resource_search_sources')['sites'][0]['api_key'] == 'ttd-token'
        assert client.put(settings, json={'sites': [{**site, 'api_key': ''}],
                                          'telegram_channels': []}).status_code == 200
        assert app.state.store.get('resource_search_sources')['sites'][0]['api_key'] == 'ttd-token'
        original_http = app.state.http
        mock_http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        app.state.http = mock_http
        try:
            result = client.post('/api/v1/explore/resources', json={
                'title': '示例片名', 'tmdb_id': 42, 'media_type': 'movie', 'year': '2026'})
            assert result.status_code == 200
            payload = result.json()
            assert payload['sources'][0]['name'] == 'TTD'
            item = payload['items'][0]
            assert item['title'] == '示例片名 2160p'
            assert item['link'] == '' and item['link_type'] == 'share'
            assert item['resolve'] == {'site': 'TTD', 'slug': 'ttd-slug',
                                       'provider': '115', 'source': 're0'}
            assert item['tags'] == ['2160p', '20GB', '杜比视界', 'HDR', '简英双语', '内封',
                                    '蓝光原盘/REMUX']
            assert item['validate_status'] == 'valid' and item['validation_label'] == '有效'
            assert item['unlock_points'] == 8 and item['unlocked_users_count'] == 144
            assert item['sharer'] == '测试发布者' and item['release_group'] == 'TEST'
            assert item['episode'] == {'season_num': 1, 'episode_num': 2}
            resolved = client.post('/api/v1/explore/resources/resolve', json=item['resolve'])
            assert resolved.status_code == 200
            assert resolved.json() == {
                'share_url': 'https://115.com/s/ttdshare?password=abcd'}
        finally:
            app.state.http = original_http
            client.portal.call(mock_http.aclose)
        assert [request.url.path for request in seen] == [
            '/api/media/resources/search', '/api/media/resources/copy-link']

