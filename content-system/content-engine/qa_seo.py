#!/usr/bin/env python3
"""SEO checks for one week's post (called by qa_text.py; can run alone).

  python3 qa_seo.py WEEK_DIR

Checks the post against the Google keyword in meta.json (google_keyword, else
primary_keyword): search title, meta description, opening, headings, handle,
internal links, image alt text, sponsored marking on Amazon links, structured data
for recipes, and that no other post (calendar or existing_posts.json) already
targets the same search. SEO must not pad: the word limits in qa_text.py still apply.
Returns (hard, warn) lists; prints JSON when run alone.
"""
import csv, json, os, re, sys, html
from html.parser import HTMLParser

HERE = os.path.dirname(os.path.abspath(__file__))
STORE = 'https://www.luckybarista.com'
STOP = {'a', 'an', 'the', 'to', 'for', 'of', 'in', 'on', 'at', 'and', 'or', 'with', 'how', 'is', 'vs', 'your', 'you', 'my', 'it'}


def words(s):
    return [w for w in re.findall(r"[a-z0-9']+", s.lower()) if w not in STOP]


def stem(w):
    for suf in ('ing', 'es', 's'):
        if len(w) > 4 and w.endswith(suf):
            return w[:-len(suf)]
    return w


def covers(keyword, text):
    """True if every meaningful word of the keyword (loosely stemmed) appears in text."""
    t = {stem(w) for w in words(text)}
    return all(stem(w) in t for w in words(keyword))


class P(HTMLParser):
    def __init__(self):
        super().__init__(); self.heads = []; self.links = []; self.imgs = []; self.scripts = []
        self._h = None; self._s = None; self.first_text = ''; self._in_p = False; self.paras = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ('h1', 'h2', 'h3', 'h4'):
            self._h = [tag, '']; self.heads.append(self._h)
        if tag == 'a':
            self.links.append(a)
        if tag == 'img':
            self.imgs.append(a)
        if tag == 'script':
            self._s = [a.get('type', ''), '']; self.scripts.append(self._s)
        if tag == 'p':
            self._in_p = True; self.paras.append('')

    def handle_endtag(self, tag):
        if tag in ('h1', 'h2', 'h3', 'h4'):
            self._h = None
        if tag == 'script':
            self._s = None
        if tag == 'p':
            self._in_p = False

    def handle_data(self, d):
        if self._s is not None:
            self._s[1] += d; return
        if self._h is not None:
            self._h[1] += d
        if self._in_p and self.paras:
            self.paras[-1] += d


def other_targets(meta, d):
    """Keywords already owned by other posts: {keyword: owner}."""
    own = {}
    try:
        ex = json.load(open(os.path.join(HERE, 'seo', 'existing_posts.json')))
        for handle, kws in ex.items():
            if handle.startswith('_'):
                continue
            for k in kws:
                own[k.lower()] = f'live post {handle}'
    except FileNotFoundError:
        pass
    try:
        for r in csv.DictReader(open(os.path.join(HERE, 'calendar.csv'))):
            if str(r.get('week')) != str(meta.get('week')) and r.get('google_keyword'):
                own.setdefault(r['google_keyword'].lower(), f'calendar week {r["week"]}')
    except FileNotFoundError:
        pass
    return own


def check(d):
    raw = re.sub(r'<!--.*?-->', '', open(os.path.join(d, 'post.html')).read(), flags=re.S)
    meta = json.load(open(os.path.join(d, 'meta.json')))
    p = P(); p.feed(raw)
    hard, warn = [], []
    kw = (meta.get('google_keyword') or meta.get('primary_keyword') or '').strip().lower()
    if not kw:
        return ['meta.google_keyword missing (the Google search this post targets)'], warn

    title, desc, handle = meta.get('seo_title', ''), meta.get('meta_description', ''), meta.get('handle', '')
    if not covers(kw, title):
        hard.append(f'seo_title must contain the keyword "{kw}": "{title}"')
    if len(title) > 60:
        warn.append(f'seo_title is {len(title)} chars; Google usually cuts titles past ~60')
    if not covers(kw, desc):
        warn.append(f'meta_description doesn\'t contain the keyword "{kw}"')
    if len(desc) < 110:
        warn.append(f'meta_description is short ({len(desc)} chars; aim for 120-155)')
    if not covers(kw, meta.get('title', '') + ' ' + title):
        warn.append('article title (the H1) doesn\'t contain the keyword')

    # Opening: keyword in the first real paragraph (after the disclosure line)
    paras = [x.strip() for x in p.paras if x.strip() and 'As an Amazon Associate' not in x]
    if not paras or not covers(kw, ' '.join(paras[:2])):
        hard.append(f'the keyword "{kw}" (all its words) must appear in the first two paragraphs')

    # Headings: theme prints the title as H1, so none in the body; keep order; one H2 should echo the search
    if any(h[0] == 'h1' for h in p.heads):
        hard.append('no <h1> in the body: the theme already shows the article title as H1')
    seen_h2 = False
    for h in p.heads:
        if h[0] == 'h2':
            seen_h2 = True
        if h[0] in ('h3', 'h4') and not seen_h2:
            warn.append(f'{h[0]} "{h[1].strip()[:50]}" comes before any h2'); break
    secondaries = [s.split('(')[0].strip().lower() for s in meta.get('secondary_keywords', [])]
    h2s = ' | '.join(h[1] for h in p.heads if h[0] == 'h2')
    kw_words = {stem(w) for w in words(kw)}
    if not any(stem(w) in kw_words for w in words(h2s)) and not any(covers(s, h2s) for s in secondaries if s):
        warn.append('no H2 mentions the keyword or a secondary keyword')

    # Handle: short and on-topic
    if len(handle.split('-')) > 6:
        warn.append(f'handle has {len(handle.split("-"))} words; keep it under 6')
    if not any(stem(w) in {stem(x) for x in handle.split('-')} for w in words(kw)):
        warn.append(f'handle "{handle}" shares no word with the keyword')

    # Internal links
    posts = {l.get('href', '').split('?')[0] for l in p.links if l.get('href', '').startswith(STORE + '/blogs/')}
    prods = {l.get('href', '').split('?')[0] for l in p.links if l.get('href', '').startswith(STORE + '/products/') or l.get('href', '').startswith(STORE + '/collections/')}
    if len(posts) < 2:
        hard.append(f'needs at least 2 links to other Lucky Barista posts (has {len(posts)})')
    if not prods:
        hard.append('needs at least 1 link to a Lucky Barista product or collection')
    for l in p.links:
        h = l.get('href', '')
        if h.startswith('http') and not h.startswith(STORE) and not l.get('rel') and 'amazon.' not in h:
            pass  # plain editorial links to sources are fine without rel
        if 'amazon.' in h or 'amzn.' in h:
            rel = (l.get('rel') or '').split()
            if 'sponsored' not in rel:
                hard.append(f'Amazon link needs rel="sponsored nofollow" (Google\'s rule for paid links): {h}')
        if h.startswith(STORE) and 'utm_source=pinterest' in h:
            hard.append(f'internal link carries Pinterest UTM tags: {h}')

    # Images
    for i, img in enumerate(p.imgs):
        alt = (img.get('alt') or '').strip()
        if len(alt) > 140:
            warn.append(f'image {i + 1} alt text is {len(alt)} chars; keep under ~125')
        if re.match(r'(?i)(image|photo|picture) of', alt):
            warn.append(f'image {i + 1} alt starts with "image of"; just describe the scene')
    need = min(2, len(kw_words))
    if p.imgs and not any(len(kw_words & {stem(w) for w in words(im.get('alt') or '')}) >= need for im in p.imgs):
        warn.append('no image alt text mentions the topic')

    # Structured data: theme already outputs BlogPosting + BreadcrumbList. Recipe posts add Recipe JSON-LD.
    for typ, body in p.scripts:
        if typ == 'application/ld+json':
            try:
                data = json.loads(body)
            except Exception as e:
                hard.append(f'structured data is not valid JSON: {e}'); continue
            if data.get('@type') == 'Recipe':
                for f in ('name', 'image', 'recipeIngredient', 'recipeInstructions'):
                    if not data.get(f):
                        hard.append(f'Recipe structured data missing {f}')
                if 'aggregateRating' in data or 'review' in data:
                    hard.append('Recipe structured data must not include ratings or reviews (we have none)')
            if data.get('@type') in ('FAQPage', 'HowTo', 'Product', 'Review'):
                hard.append(f'don\'t add {data["@type"]} structured data (no rich result for this site, or not ours to claim)')
    if meta.get('recipe') and not any(t == 'application/ld+json' and '"Recipe"' in b for t, b in p.scripts):
        hard.append('meta.recipe is set but the post has no Recipe JSON-LD block')

    # Cannibalization
    owners = other_targets(meta, d)
    for k in [kw] + secondaries[:1]:
        o = owners.get(k)
        if o and not o.endswith(f' {handle}'):
            (hard if k == kw else warn).append(f'"{k}" is already targeted by {o}: pick another search or rewrite that post in place')
    return hard, warn


if __name__ == '__main__':
    h, w = check(sys.argv[1])
    print(json.dumps({'pass': not h, 'hard_fails': h, 'warnings': w}, indent=1))
    sys.exit(0 if not h else 1)
