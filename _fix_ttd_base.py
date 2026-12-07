import http.cookiejar
import json
import sys
import urllib.request

base, username, password = sys.argv[1:4]
jar = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
login = urllib.request.Request(
    base + '/api/v1/auth/login',
    data=json.dumps({'username': username, 'password': password}).encode(),
    headers={'Content-Type': 'application/json'}, method='POST')
with opener.open(login, timeout=10) as response:
    session = json.load(response)
headers = {'Content-Type': 'application/json', 'X-CSRF-Token': session['csrf']}
with opener.open(base + '/api/v1/explore/resource-config', timeout=10) as response:
    config = json.load(response)
sites = config.get('sites', [])
changed = False
for site in sites:
    if site.get('kind') == 'ttd':
        site['base_url'] = 'http://127.0.0.1:12366'
        site['api_key'] = ''
        changed = True
if not changed:
    raise SystemExit('没有找到 TTD 站点')
request = urllib.request.Request(
    base + '/api/v1/explore/resource-config',
    data=json.dumps({'sites': sites, 'telegram_channels': config.get('telegram_channels', [])}).encode(),
    headers=headers, method='PUT')
with opener.open(request, timeout=10) as response:
    saved = json.load(response)
print('saved', [
    {'name': site.get('name'), 'base_url': site.get('base_url'),
     'key_configured': site.get('api_key_configured')}
    for site in saved.get('sites', []) if site.get('kind') == 'ttd'
])
request = urllib.request.Request(
    base + '/api/v1/explore/resources',
    data=json.dumps({'title': '搏击俱乐部', 'tmdb_id': 550, 'media_type': 'movie',
                     'year': '1999'}).encode(),
    headers=headers, method='POST')
with opener.open(request, timeout=80) as response:
    result = json.load(response)
print('sources', result.get('sources'))
print('ttd_items', [item for item in result.get('items', [])
                    if 'TTD' in item.get('source_names', [])][:2])
