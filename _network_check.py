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
for path in ('/api/v1/network/config', '/api/v1/console/config'):
    request = urllib.request.Request(base + path,
                                     headers={'X-CSRF-Token': session['csrf']})
    with opener.open(request, timeout=10) as response:
        data = json.load(response)
    print(path, json.dumps({key: data.get(key) for key in
                            ('enabled', 'proxy_emby', 'proxy_configured',
                             'proxy_url', 'emby_strm_path')}, ensure_ascii=False))
