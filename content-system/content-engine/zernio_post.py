#!/usr/bin/env python3
"""Schedule a week's approved pins on Pinterest through Zernio (zernio.com).

Usage:
  python3 zernio_post.py check                      # key works, Pinterest account + boards
  python3 zernio_post.py schedule WEEK_DIR [--dry-run]

Needs env var ZERNIO_API_KEY (a Zernio API key; never put it in a file or the repo).
Reads WEEK_DIR/pins.json, a list of pins:
  {"id": "p1", "file": "pins/p1.png", "title": "...", "description": "...",
   "link": "https://www.luckybarista.com/blogs/...?...", "board": "Home Coffee Bar Ideas",
   "publish_at": "2026-12-28T19:30:00-06:00", "status": "approved"}
Only pins with status "approved" are sent. Each pin's image is uploaded to Zernio
(converted to JPEG), then scheduled with Pinterest's "AI modified" label on.
The result (status "scheduled", zernio_post_id, media_url) is written back after
every pin, so a crash never double-posts, and an Idempotency-Key per pin makes a
retry safe as well.
Boards are matched by name; a missing board is created (public).
"""
import io, json, os, sys, urllib.request, urllib.error, uuid
from PIL import Image

API = 'https://api.zernio.com/v2'
API_V1 = 'https://zernio.com/api/v1'
UA = 'lucky-barista-content-engine/1.0'


def key():
    k = os.environ.get('ZERNIO_API_KEY')
    if not k:
        sys.exit('ZERNIO_API_KEY is not set. Add it in the cloud environment settings, then start a new session.')
    return k


def call(method, url, body=None, headers=None, raw=None):
    h = {'Authorization': f'Bearer {key()}', 'User-Agent': UA, 'Accept': 'application/json'}
    data = None
    if raw is not None:
        data = raw
    elif body is not None:
        data = json.dumps(body).encode(); h['Content-Type'] = 'application/json'
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            txt = r.read().decode()
            return r.status, (json.loads(txt) if txt else {})
    except urllib.error.HTTPError as e:
        txt = e.read().decode('utf-8', 'ignore')
        try:
            return e.code, json.loads(txt)
        except Exception:
            return e.code, {'error': {'message': txt[:500]}}


def pinterest_account():
    code, r = call('GET', f'{API}/accounts?platform=pinterest&status=connected')
    if code != 200:
        sys.exit(f'Zernio accounts call failed ({code}): {r}')
    accts = r.get('data', [])
    if not accts:
        sys.exit('No connected Pinterest account in Zernio. Connect it in the Zernio dashboard first.')
    return accts[0]


def boards(acct_id):
    out, cursor = [], None
    while True:
        url = f'{API}/accounts/{acct_id}/destinations?limit=100' + (f'&cursor={cursor}' if cursor else '')
        code, r = call('GET', url)
        if code != 200:
            sys.exit(f'Could not list boards ({code}): {r}')
        out += r.get('data', [])
        cursor = (r.get('pagination') or {}).get('nextCursor')
        if not cursor:
            return out


def board_id(acct_id, name, cache, create=True):
    if not cache:
        cache.extend(boards(acct_id))
    for b in cache:
        if (b.get('name') or b.get('title') or '').strip().lower() == name.strip().lower():
            return str(b['id'])
    if not create:
        raise RuntimeError(f'board "{name}" does not exist yet (it would be created on a real run)')
    code, r = call('POST', f'{API_V1}/accounts/{acct_id}/pinterest-boards',
                   {'name': name, 'description': f'{name} from Lucky Barista: ideas and recipes for your home coffee bar.', 'privacy': 'PUBLIC'})
    if code not in (200, 201):
        raise RuntimeError(f'could not create board "{name}" ({code}): {r}')
    b = r.get('board', r); cache.append({'id': b['id'], 'name': name})
    return str(b['id'])


def upload(path, idem):
    im = Image.open(path).convert('RGB'); buf = io.BytesIO(); im.save(buf, 'JPEG', quality=90)
    name = os.path.splitext(os.path.basename(path))[0] + '.jpg'
    boundary = uuid.uuid4().hex
    body = (f'--{boundary}\r\nContent-Disposition: form-data; name="contentType"\r\n\r\nimage/jpeg\r\n'
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\nContent-Type: image/jpeg\r\n\r\n').encode() \
        + buf.getvalue() + f'\r\n--{boundary}--\r\n'.encode()
    code, r = call('POST', f'{API}/media/uploads', raw=body,
                   headers={'Content-Type': f'multipart/form-data; boundary={boundary}', 'Idempotency-Key': idem})
    if code not in (200, 201) or not r.get('url'):
        raise RuntimeError(f'media upload failed ({code}): {r}')
    return r['url']


def cmd_check():
    a = pinterest_account()
    print(f"Pinterest account: {a.get('username') or a.get('displayName')} (id {a['id']}, status {a.get('status')})")
    for b in boards(a['id']):
        print(f"  board: {b.get('name') or b.get('title')}  id={b.get('id')}")


def cmd_schedule(week_dir, dry):
    mpath = os.path.join(week_dir, 'pins.json'); pins = json.load(open(mpath))
    a = pinterest_account(); cache = []
    for p in pins:
        if p.get('status') not in ('approved', 'post_failed'):
            print(f"skip {p['id']}: status {p.get('status')}"); continue
        idem = f"lb-{os.path.basename(os.path.normpath(week_dir))}-{p['id']}"
        try:
            bid = board_id(a['id'], p['board'], cache, create=not dry)
            media = p.get('media_url') or upload(os.path.join(week_dir, p['file']), idem + '-media')
            p['media_url'] = media
            body = {'content': p['description'],
                    'mediaItems': [{'type': 'image', 'url': media}],
                    'platforms': [{'platform': 'pinterest', 'accountId': a['id'], 'scheduledFor': p['publish_at'],
                                   'platformOptions': {'title': p['title'][:100], 'boardId': bid, 'link': p['link'], 'isAiGenerated': p.get('ai_generated', True)}}]}
            if dry:
                code, r = call('POST', f'{API}/posts/validations', body)
                print(f"validate {p['id']}: {code} {json.dumps(r)[:1200]}"); continue
            code, r = call('POST', f'{API}/posts', body, headers={'Idempotency-Key': idem})
            if code not in (200, 201, 202):
                raise RuntimeError(f'create post failed ({code}): {r}')
            post = r.get('post', r)
            p.update({'status': 'scheduled', 'zernio_post_id': post.get('id') or post.get('_id'), 'media_url': media})
            print(f"scheduled {p['id']} for {p['publish_at']} on board {p['board']}")
        except Exception as e:
            print(f"FAIL {p['id']}: {e}")
            if not dry:
                p.update({'status': 'post_failed', 'error': str(e)[:500]})
        json.dump(pins, open(mpath, 'w'), indent=1)
    if any(p.get('status') == 'post_failed' for p in pins):
        sys.exit(1)


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print(__doc__); sys.exit(2)
    if sys.argv[1] == 'check':
        cmd_check()
    elif sys.argv[1] == 'schedule':
        cmd_schedule(sys.argv[2], '--dry-run' in sys.argv)
    else:
        print(__doc__); sys.exit(2)
