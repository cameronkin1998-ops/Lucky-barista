#!/usr/bin/env python3
"""Automatic writing checks: the rule-based half of the proofreading gate.

The other half is the editorial review (a fresh reviewer reads the post and pin copy
against the rubric in RUNBOOK.md, then revises it). Copy must pass BOTH.

Usage:
  python3 qa_text.py WEEK_DIR [--links]

WEEK_DIR holds post.html and meta.json (format in RUNBOOK.md). --links also
fetches every link and fails on dead ones (store pages, sources, Amazon).
Prints a JSON report and exits 1 on any hard fail. Warnings don't block.
"""
import json, os, re, sys, html, urllib.request, urllib.error
from html.parser import HTMLParser

TAG = 'luckybarist01-20'
DISCLOSURE = 'As an Amazon Associate, Lucky Barista earns from qualifying purchases.'
WORDS_MIN, WORDS_MAX = 350, 1300
STORE = 'https://www.luckybarista.com'

# First-hand experience we can't back up (Cameron isn't a barista; nothing is lab-tested).
FIRST_HAND = [
    r'\bwe (tested|tried|use|used|love|swear by|recommend from experience)\b', r"\bI('ve| have)? (tested|tried|use|used)\b",
    r'\bin (my|our) (experience|testing|kitchen|cafe|shop)\b', r'\bour (tests?|testing|barista|baristas|team tested)\b',
    r'\bafter (testing|trying) \w+', r'\bhands-on\b', r'\bwe found that\b', r'\bwe use\b', r'\bwe tested\b',
    r'\bas a (former )?barista\b', r'\bmy go-to\b', r'\bour favorite\b', r'\bpersonally\b',
]
HYPE = [r'\bbest[- ]selling\b', r'\b#1\b', r'\bnumber one\b', r'\bguaranteed?\b', r'\bclinically\b',
        r'\bmiracle\b', r'\bscientifically proven\b', r'\bexperts agree\b', r'\beveryone (loves|agrees)\b',
        r'\b(top|award)[- ]rated\b', r'\bthe best\b']
HEALTH = [r'\bboosts? (your )?(metabolism|immunity|immune)\b', r'\bburns? fat\b', r'\bweight loss\b', r'\bdetox\b',
          r'\bcures?\b', r'\bprevents? (cancer|disease)\b', r'\banti-?aging\b']
BRANDS_AVOID = [r'\bstarbucks\b', r'\bdunkin\b', r'\b7 ?brew\b', r'\bdutch bros\b', r'\bpeet\'?s\b', r'\btim hortons\b']
PLACEHOLDERS = [r'TODO', r'TK\b', r'LINK TO ADD', r'YOURTAG', r'AMAZON_LINK', r'lorem ipsum', r'\[insert', r'XX+\b', r'\{\{']
PRICE = r'(\$\s?\d)|(\d+\s?(dollars|USD)\b)'
STAT = r'(\d+(\.\d+)?\s?%(?!\s*(milk|fat|cream|dairy))|\bpercent\b|\bstudy\b|\bstudies\b|\bresearch(ers)? (shows?|found)\b|\bscientists?\b|\baccording to\b)'


class Parse(HTMLParser):
    def __init__(self):
        super().__init__(); self.links = []; self.imgs = []; self.h2 = 0; self.blocks = []; self._cur = None; self._a = None
        self.text = []; self._script = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'script':
            self._script = True
        if tag == 'a':
            self._a = {'href': a.get('href', ''), 'rel': a.get('rel', ''), 'text': ''}; self.links.append(self._a)
        if tag == 'img':
            self.imgs.append(a)
        if tag == 'h2':
            self.h2 += 1
        if tag in ('p', 'li', 'h2', 'h3', 'td'):
            self._cur = {'tag': tag, 'text': '', 'links': []}; self.blocks.append(self._cur)
        if tag == 'a' and self._cur is not None:
            self._cur['links'].append(a.get('href', ''))

    def handle_endtag(self, tag):
        if tag == 'script':
            self._script = False
        if tag == 'a':
            self._a = None
        if tag in ('p', 'li', 'h2', 'h3', 'td'):
            self._cur = None

    def handle_data(self, data):
        if self._script:
            return
        self.text.append(data)
        if self._cur is not None:
            self._cur['text'] += data
        if self._a is not None:
            self._a['text'] += data


def find(patterns, text):
    hits = []
    for p in patterns:
        for m in re.finditer(p, text, flags=re.I):
            s = max(0, m.start() - 40); hits.append(text[s:m.end() + 40].replace('\n', ' '))
    return list(dict.fromkeys(hits))


def fetch_ok(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 Chrome/120 Safari/537.36',
                                               'Accept-Language': 'en-US,en;q=0.9'})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            body = r.read(300000).decode('utf-8', 'ignore')
            return r.status, body
    except urllib.error.HTTPError as e:
        return e.code, ''
    except Exception as e:
        return 0, str(e)


def main():
    d = sys.argv[1]; check_links = '--links' in sys.argv
    raw = open(os.path.join(d, 'post.html')).read()
    meta = json.load(open(os.path.join(d, 'meta.json')))
    body = re.sub(r'<!--.*?-->', '', raw, flags=re.S)
    p = Parse(); p.feed(body)
    text = html.unescape(' '.join(p.text)); text = re.sub(r'\s+', ' ', text)
    hard, warn = [], []

    words = len(text.split())
    if not WORDS_MIN <= words <= WORDS_MAX:
        hard.append(f'word count {words} outside {WORDS_MIN}-{WORDS_MAX}')
    if p.h2 < 2:
        hard.append('needs at least 2 H2 sections')
    for img in p.imgs:
        if not img.get('alt', '').strip():
            hard.append(f'image without alt text: {img.get("src", "")[:80]}')
    if len(p.imgs) < 2:
        hard.append('needs at least 2 images')

    amazon = [l for l in p.links if 'amazon.' in l['href'] or 'amzn.' in l['href']]
    for l in amazon:
        m = re.search(r'[?&]tag=([^&#]+)', l['href'])
        if m and m.group(1) != TAG:
            hard.append(f'Amazon link uses tracking ID {m.group(1)}, not {TAG}: {l["href"]}')
        elif not re.fullmatch(r'https://www\.amazon\.com/dp/[A-Z0-9]{10}\?tag=' + re.escape(TAG), l['href']):
            hard.append(f'Amazon link not in https://www.amazon.com/dp/ASIN?tag={TAG} form: {l["href"]}')
        if 'sponsored' not in l['rel']:
            hard.append(f'Amazon link missing rel="sponsored nofollow": {l["href"]}')
    if amazon:
        first_block = p.blocks[0]['text'].strip() if p.blocks else ''
        if DISCLOSURE not in first_block:
            hard.append('Amazon disclosure must be the first paragraph, word for word')
    asins_meta = {a['asin'] for a in meta.get('amazon_products', [])}
    asins_post = {re.search(r'/dp/([A-Z0-9]{10})', l['href']).group(1) for l in amazon if re.search(r'/dp/([A-Z0-9]{10})', l['href'])}
    if asins_post - asins_meta:
        hard.append(f'ASINs in post but not verified in meta.amazon_products: {sorted(asins_post - asins_meta)}')

    for name, pats in (('first-hand claim', FIRST_HAND), ('hype claim', HYPE), ('health claim', HEALTH),
                       ('other brand name (avoid trademarks)', BRANDS_AVOID), ('placeholder left in', PLACEHOLDERS)):
        for h in find(pats, text):
            hard.append(f'{name}: "...{h}..."')
    for h in find([PRICE], text):
        hard.append(f'price in copy (prices go stale and Amazon forbids static prices): "...{h}..."')

    # Every paragraph with a number-type claim or "study" needs an outside source link in that paragraph.
    for b in p.blocks:
        if b['tag'] in ('p', 'li') and re.search(STAT, b['text'], flags=re.I):
            ext = [u for u in b['links'] if u.startswith('http') and 'luckybarista.com' not in u and 'amazon.com' not in u]
            if not ext:
                hard.append(f'claim without a source link in the same paragraph: "{b["text"].strip()[:140]}"')
    if len(meta.get('sources', [])) < 1:
        hard.append('meta.sources is empty: every post cites at least one checkable source')

    # Metadata limits
    for key, lim in (('seo_title', 70), ('meta_description', 160)):
        v = meta.get(key, '')
        if not v:
            hard.append(f'meta.{key} missing')
        elif len(v) > lim:
            hard.append(f'meta.{key} is {len(v)} chars (max {lim})')
    if not re.fullmatch(r'[a-z0-9]+(-[a-z0-9]+)*', meta.get('handle', '')):
        hard.append(f'bad handle: {meta.get("handle")}')
    pins = meta.get('pins', [])
    if not 3 <= len(pins) <= 7:
        hard.append(f'{len(pins)} pins in meta (need 3-7: 3-5 designs with new photos, plus variants up to 7)')
    evergreen = meta.get('pins_evergreen', [])
    if len(evergreen) > 21:
        hard.append(f'{len(evergreen)} evergreen pins (max 21: morning, late and midday slots)')
    for i, pin in enumerate(pins + evergreen, 1):
        is_ever = i > len(pins)
        t, ds = pin.get('title', ''), pin.get('description', '')
        if not t or len(t) > 100:
            hard.append(f'pin {i} title length {len(t)} (1-100)')
        if not ds or len(ds) > 500:
            hard.append(f'pin {i} description length {len(ds)} (1-500)')
        blob = ' '.join([t, ds] + [json.dumps(pin.get('spec', {}))])
        for name, pats in (('first-hand claim', FIRST_HAND), ('hype claim', HYPE), ('health claim', HEALTH),
                           ('other brand name', BRANDS_AVOID), ('placeholder', PLACEHOLDERS)):
            for h in find(pats, blob):
                hard.append(f'pin {i} {name}: "...{h}..."')
        for h in find([PRICE], blob):
            hard.append(f'pin {i} price: "...{h}..."')
        if (amazon or is_ever) and 'affiliate' not in ds.lower():
            hard.append(f'pin {i} description must say the post contains affiliate links')
        if not pin.get('link', '').startswith(f'{STORE}/blogs/') or 'utm_source=pinterest' not in pin.get('link', ''):
            hard.append(f'pin {i} link must go to the blog post with utm_source=pinterest')

    # Soft signals
    prose = ' '.join(b['text'] for b in p.blocks if b['tag'] == 'p')
    long_sents = [s for s in re.split(r'(?<=[.!?])\s+', prose) if len(s.split()) > 32]
    if long_sents:
        warn.append(f'{len(long_sents)} sentences over 32 words, e.g. "{long_sents[0][:120]}"')
    if text.count('—') > 3:
        warn.append('many em dashes')
    store_links = [l for l in p.links if l['href'].startswith(STORE)]
    if not any('/products/' in l['href'] or '/collections/' in l['href'] for l in store_links):
        warn.append('no link to a Lucky Barista product or collection')

    if check_links:
        for l in p.links:
            u = html.unescape(l['href'])
            if not u.startswith('http'):
                continue
            code, page = fetch_ok(u)
            if 'amazon.com/dp/' in u:
                if code == 404:
                    hard.append(f'Amazon product gone (404): {u}')
                elif code != 200 or 'captcha' in page.lower():
                    warn.append(f'Amazon link not verifiable right now ({code}): {u}')
                elif re.search(r'Currently unavailable', page):
                    hard.append(f'Amazon product currently unavailable: {u}')
            elif code >= 400 or code == 0:
                hard.append(f'dead link ({code}): {u}')

    # SEO (qa_seo.py): keyword in title/opening/headings, internal links, alt text,
    # sponsored marking, structured data, no two posts chasing one search.
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import qa_seo
    sh, sw = qa_seo.check(d)
    hard += [f'SEO: {x}' for x in sh]; warn += [f'SEO: {x}' for x in sw]
    if words > 1000:
        warn.append(f'{words} words: SEO is not a reason to pad; cut anything that doesn\'t help the reader')

    report = {'dir': d, 'words': words, 'pass': not hard, 'hard_fails': hard, 'warnings': warn}
    print(json.dumps(report, indent=1))
    sys.exit(0 if not hard else 1)


if __name__ == '__main__':
    main()
