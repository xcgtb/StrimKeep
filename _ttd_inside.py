from pathlib import Path

import httpx

from strimkeep.store import Store

store = Store(Path('/data'), 'admin', 'strimkeep2026')
sites = (store.get('resource_search_sources', {}) or {}).get('sites', [])
site = next((item for item in sites if item.get('kind') == 'ttd'), None)
if not site:
    raise SystemExit('no ttd site')
for sources in (['re0'], ['re0', 'guanying', 'seedhub']):
    response = httpx.post(
        str(site.get('base_url', '')).rstrip('/') + '/api/media/resources/search',
        json={'title': '搏击俱乐部', 'tmdb_id': 550, 'media_type': 'movie',
              'year': '1999', 'sources': sources, 'aliases': [],
              'provider': '', 'preferences': {}},
        headers={'Authorization': 'Bearer ' + str(site.get('api_key') or ''),
                 'Accept': 'application/json'},
        timeout=20, follow_redirects=False)
    print('sources', sources, 'status', response.status_code)
    print('body', response.text[:500])

