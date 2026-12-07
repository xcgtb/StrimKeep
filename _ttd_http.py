import json
import sys
import urllib.error
import urllib.request

url = 'http://127.0.0.1:12366/api/media/resources/search'
body = json.dumps({'title': '搏击俱乐部', 'tmdb_id': 550, 'media_type': 'movie',
                   'year': '1999', 'sources': ['re0'], 'aliases': [],
                   'provider': '', 'preferences': {}}).encode()
for label, headers in (
    ('no-token', {'Content-Type': 'application/json'}),
    ('bad-token', {'Content-Type': 'application/json', 'Authorization': 'Bearer bad-token'}),
):
    request = urllib.request.Request(url, data=body, headers=headers, method='POST')
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            print(label, response.status, response.read().decode(errors='replace')[:1000])
    except urllib.error.HTTPError as exc:
        print(label, exc.code, exc.headers.get('WWW-Authenticate'),
              exc.read().decode(errors='replace')[:1000])
