#!/usr/bin/env python3
"""Google (US) keyword data for the content engine, via Keywords Everywhere.

  python3 seo_keywords.py volume "kw one" "kw two"      # volume/CPC, 1 credit per new keyword
  python3 seo_keywords.py related "seed" [--num 10]      # related ideas, 2 credits per result
  python3 seo_keywords.py candidates "seed" [more seeds] # seeds + related, with volumes, best first

Results are cached in seo/keywords_cache_us.json, so each keyword is paid for once.
Needs env KEYWORDS_EVERYWHERE_API_KEY. KE "competition" is ad competition (~1.0 for
almost everything), so it is not used to pick keywords.
"""
import json, os, sys, time, pathlib, urllib.request, urllib.parse

HERE = pathlib.Path(__file__).resolve().parent
CACHE = HERE / 'seo' / 'keywords_cache_us.json'
URL = 'https://api.keywordseverywhere.com/v1'

def _load():
    return json.loads(CACHE.read_text()) if CACHE.exists() else {}

def _save(c):
    CACHE.parent.mkdir(exist_ok=True)
    CACHE.write_text(json.dumps(c, indent=1))

def _post(endpoint, fields):
    key = os.environ.get('KEYWORDS_EVERYWHERE_API_KEY')
    if not key:
        raise SystemExit('KEYWORDS_EVERYWHERE_API_KEY is not set')
    body = urllib.parse.urlencode(fields, doseq=True).encode()
    req = urllib.request.Request(f'{URL}/{endpoint}', data=body, headers={
        'Authorization': f'Bearer {key}', 'Accept': 'application/json'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())

def volume(keywords):
    c = _load()
    kws = list(dict.fromkeys(k.lower().strip() for k in keywords if k.strip()))
    missing = [k for k in kws if f'us|{k}' not in c]
    for i in range(0, len(missing), 100):
        batch = missing[i:i + 100]
        data = _post('get_keyword_data', {'kw[]': batch, 'country': 'us', 'currency': 'usd', 'dataSource': 'gkp'})
        got = {d['keyword'].lower(): d for d in data.get('data', [])}
        for k in batch:
            d = got.get(k, {})
            c[f'us|{k}'] = {'vol': int(d.get('vol') or 0),
                            'cpc': float((d.get('cpc') or {}).get('value') or 0),
                            'trend': [t.get('value') for t in d.get('trend') or []]}
        _save(c)
        time.sleep(0.5)
    return {k: c[f'us|{k}'] for k in kws}

def related(seed, num=10):
    c = _load()
    ck = f'related|{seed.lower()}|{num}'
    if ck not in c:
        c[ck] = [k.lower() for k in _post('get_related_keywords', {'keyword': seed, 'num': num}).get('data', [])]
        _save(c)
    return c[ck]

def candidates(seeds, num=10):
    pool = list(seeds)
    for s in seeds:
        pool += related(s, num)
    vols = volume(pool)
    return sorted(vols.items(), key=lambda kv: -kv[1]['vol'])

if __name__ == '__main__':
    a = sys.argv[1:]
    if not a:
        print(__doc__); sys.exit(1)
    num = 10
    if '--num' in a:
        i = a.index('--num'); num = int(a[i + 1]); del a[i:i + 2]
    cmd, args = a[0], a[1:]
    if cmd == 'volume':
        for k, v in volume(args).items(): print(f"{v['vol']:>8}  {k}")
    elif cmd == 'related':
        print('\n'.join(related(args[0], num)))
    elif cmd == 'candidates':
        for k, v in candidates(args, num): print(f"{v['vol']:>8}  {k}")
    else:
        print(__doc__); sys.exit(1)
