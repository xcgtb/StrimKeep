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
print('sites', [
    {'kind': site.get('kind'), 'name': site.get('name'), 'base_url': site.get('base_url'),
     'enabled': site.get('enabled'), 'key_configured': site.get('api_key_configured')}
    for site in config.get('sites', [])
])
request = urllib.request.Request(
    base + '/api/v1/explore/resources',
    data=json.dumps({'title': '搏击俱乐部', 'tmdb_id': 550, 'media_type': 'movie',
                     'year': '1999'}).encode(),
    headers=headers, method='POST')
try:
    with opener.open(request, timeout=80) as response:
        result = json.load(response)
    print(json.dumps(result, ensure_ascii=False, indent=2)[:8000])
except urllib.error.HTTPError as exc:
    print('search_http', exc.code, exc.read().decode(errors='replace')[:2000])
