#!/usr/bin/env python3
"""Turn every product on luckybarista.com into a schedule of keyword-optimized Pinterest Pins.

Output is Pinterest's bulk-upload .csv (Settings > Import content > Upload .csv), split into
files of at most 200 rows, with a future "Publish date" on each Pin so Pinterest schedules them.
No Pinterest API access is needed.

What it does
  1. Reads the live catalog from https://www.luckybarista.com/products.json (or --catalog file).
  2. Sorts each product into a category (frother, espresso, portable, ...).
  3. Makes several Pins per product, one per product photo, each with a different angle
     (gift / how-to / search) and a keyword from keywords.csv (seed + live Pinterest trends).
  4. Adds any creative Pins you list in creative_pins.csv (Higgsfield lifestyle stills, video pins).
  5. Spreads everything over the calendar: --per-day Pins a day, never the same product twice
     in one day, impulse-priced products more often, shop equipment least.

Copy rules (same as the TikTok system): facts come only from the listing. No invented reviews,
"best-seller" claims or prices in titles. A price band ("under $60") is computed from the live price.

Usage
  python3 build_pins.py --start 2026-12-22 --per-day 6 --out out/
  python3 build_pins.py --catalog products.json --days 30
"""
import argparse, collections, csv, datetime as dt, html, itertools, json, math, pathlib, re
import urllib.request
from urllib.parse import urlencode

STORE = "https://www.luckybarista.com"
HERE = pathlib.Path(__file__).parent
COLUMNS = ["Title", "Media URL", "Pinterest board", "Thumbnail", "Description", "Link",
           "Publish date", "Keywords"]

# Publish slots in UTC. 18:00, 23:00 and 02:00 UTC = noon, 5 p.m., 8 p.m. US Central.
SLOTS_UTC = ["02:00:00", "18:00:00", "23:00:00", "01:00:00", "20:00:00", "03:00:00"]

CATEGORY_RULES = [  # first match wins; checked against lower-case title + handle
    ("commercial", ["ditting", "fetco", "shop coffee grinder", "industrial"]),
    ("mug", ["mug"]),
    ("grinder", ["grinder"]),
    ("portable", ["portable", "wireless", "h4c", "h4a"]),
    ("capsule", ["capsule"]),
    ("frother", ["frother", "foamer", "nanofoamer", "milk jug", "whisk"]),
    ("tool", ["mirror", "scale", "dose cup", "wdt", "distribution", "thermometer", "nanoscreen"]),
    ("espresso", ["espresso", "barista", "cappuccino", "dual boiler"]),
]
# How many Pins each product gets per cycle, by category (impulse items earn the most reach).
PINS_PER_PRODUCT = {"frother": 4, "tool": 4, "mug": 4, "portable": 3, "espresso": 3,
                    "capsule": 2, "grinder": 3, "commercial": 1}
# Impulse-priced categories lead each day; shop equipment goes last.
PRIORITY = ["creative", "frother", "tool", "mug", "portable", "espresso", "grinder", "capsule",
            "commercial"]
WHAT_IT_DOES = {
    "frother": "makes cafe-style hot or cold foam for lattes and cappuccinos at home",
    "tool": "is a small barista tool that makes home espresso easier and more consistent",
    "mug": "stirs your coffee for you at the press of a button",
    "portable": "pulls espresso anywhere: the car, the office, the campsite",
    "espresso": "brings cafe-style espresso, lattes and cappuccinos to your kitchen counter",
    "capsule": "brews from several capsule types in one compact machine",
    "grinder": "grinds fresh beans for better-tasting coffee at home",
    "commercial": "is built for the volume of a busy coffee shop or roastery",
}
ANGLES = {  # title templates; {kw} is the keyword (Title Case), {name} the short product name
    "search": ["{kw}: {name}", "{name} | {kw}"],
    "gift": ["Coffee Gift Idea {band}: {name}", "{kw} {band}: {name}"],
    "howto": ["How to Make {drink} with the {name}", "{kw}: {drink}"],
}
DRINK = {"frother": "Cold Foam & Lattes at Home", "espresso": "Cafe Lattes at Home",
         "portable": "Espresso Anywhere", "capsule": "Coffee in Seconds",
         "grinder": "Better Coffee at Home", "tool": "Better Espresso at Home",
         "mug": "a Perfectly Stirred Coffee", "commercial": "Shop-Quality Coffee"}
SOFT_CTA = ["Tap to see details on Lucky Barista.", "Save this for your coffee bar ideas.",
            "Save it for your gift list.", "Shop it at Lucky Barista."]


def load_catalog(path):
    if path:
        data = json.loads(pathlib.Path(path).read_text())
    else:
        req = urllib.request.Request(f"{STORE}/products.json?limit=250",
                                     headers={"User-Agent": "Mozilla/5.0 (pin-builder)"})
        data = json.load(urllib.request.urlopen(req, timeout=30))
    return data["products"] if isinstance(data, dict) else data


def categorize(p):
    text = (p["title"] + " " + p["handle"]).lower()
    for cat, words in CATEGORY_RULES:
        if any(w in text for w in words):
            return cat
    return "tool"


def short_name(title):
    t = re.split(r"\s[–\-:|]\s|:\s", title)[0]
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) > 45:
        t = t[:45].rsplit(" ", 1)[0]
    while t.split()[-1].lower() in {"with", "and", "for", "the", "of", "semi", "&"}:
        t = t.rsplit(" ", 1)[0]
    return t


def price_band(price):
    for cap in (25, 50, 60, 75, 100, 150, 200, 300, 400, 500):
        if price <= cap:
            return f"Under ${cap}"
    return ""


def first_fact(body_html):
    text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", body_html or ""))).strip()
    sentence = re.split(r"(?<=[.!?])\s", text)[0] if text else ""
    return sentence if 20 <= len(sentence) <= 180 else ""


def jpg(url):
    return url + ("&" if "?" in url else "?") + "format=jpg&width=1000"


def link(handle, campaign, n):
    q = {"utm_source": "pinterest", "utm_medium": "organic", "utm_campaign": campaign,
         "utm_content": f"{handle}-p{n}"}
    return f"{STORE}/products/{handle}?{urlencode(q)}"


SMALL = {"a", "an", "and", "at", "for", "in", "of", "on", "or", "the", "to", "with"}


def title_case(s):
    words = s.split()
    return " ".join(w if (i and w in SMALL) else w[:1].upper() + w[1:] for i, w in enumerate(words))


def clip(s, n):
    return s if len(s) <= n else s[: n - 1].rsplit(" ", 1)[0].rstrip(",:;|-") + "…"


def load_keywords():
    by_cat = collections.defaultdict(list)
    for r in csv.DictReader((HERE / "keywords.csv").open()):
        by_cat[r["category"]].append(r)
    # Live trend rows first: they're what people are searching for right now.
    for cat in by_cat:
        by_cat[cat].sort(key=lambda r: not r["source"].startswith("trend"))
    return by_cat


def product_pins(p, cat, kws, campaign):
    available = any(v.get("available") for v in p["variants"])
    images = [i["src"] for i in p.get("images", [])]
    if not available or not images:
        return []
    price = float(p["variants"][0]["price"])
    name, band = short_name(p["title"]), price_band(price)
    fact = first_fact(p.get("body_html"))
    n_pins = min(PINS_PER_PRODUCT[cat], len(images)) if len(images) > 1 else 1
    angles = ["search", "gift", "howto", "search"] if cat != "commercial" else ["search"]
    if price > 150:
        angles = [a for a in angles if a != "gift"] + ["search"]
    pins = []
    for i in range(n_pins):
        kw_row = kws[i % len(kws)] if kws else {"keyword": "coffee", "board": "Home Coffee Bar Ideas"}
        angle = angles[i % len(angles)]
        tmpl = ANGLES[angle][(i // len(angles)) % 2]
        board = "Coffee Gift Ideas" if angle == "gift" else kw_row["board"]
        title = clip(tmpl.format(kw=title_case(kw_row["keyword"]), name=name, band=band,
                                 drink=DRINK[cat]).replace("  ", " "), 100)
        parts = [f"The {name} {WHAT_IT_DOES[cat]}."]
        if fact:
            parts.append(fact)
        if angle == "gift" and band:
            parts.append(f"An easy gift for the coffee lover in your life, {band.lower()}.")
        else:
            parts.append(f"Ideas for {kw_row['keyword']} and your home coffee setup.")
        parts.append(SOFT_CTA[i % len(SOFT_CTA)])
        keywords = [kw_row["keyword"]] + [k["keyword"] for k in kws if k is not kw_row][:4]
        pins.append({"Title": title, "Media URL": jpg(images[i]), "Pinterest board": board,
                     "Thumbnail": "", "Description": clip(" ".join(parts), 500),
                     "Link": link(p["handle"], campaign, i + 1), "Keywords": ", ".join(keywords),
                     "_handle": p["handle"], "_cat": cat})
    return pins


def load_creative(campaign):
    path = HERE / "creative_pins.csv"
    if not path.exists():
        return []
    rows = []
    for r in csv.DictReader(path.open()):
        if not r.get("media_url") or r.get("status", "").lower() not in ("approved", "ok", "yes"):
            continue
        rows.append({"Title": clip(r["title"], 100), "Media URL": r["media_url"],
                     "Pinterest board": r["board"], "Thumbnail": r.get("thumbnail", ""),
                     "Description": clip(r["description"], 500),
                     "Link": link(r["handle"], campaign, "c"), "Keywords": r.get("keywords", ""),
                     "_handle": r["handle"], "_cat": "creative"})
    return rows


def schedule(pins, start, per_day):
    """Round-robin across products so no product repeats in a day; creative Pins go first."""
    queues = collections.OrderedDict()
    for p in pins:
        queues.setdefault(p["_handle"], collections.deque()).append(p)
    order = []
    while queues:
        # One Pin per product per round; inside a round, alternate categories so a day
        # mixes frothers, machines and tools instead of seven grinders in a row.
        by_cat = collections.defaultdict(list)
        for h in list(queues):
            pin = queues[h].popleft()
            by_cat[pin["_cat"]].append(pin)
            if not queues[h]:
                del queues[h]
        cats = [by_cat[c] for c in PRIORITY if c in by_cat]
        order += [p for p in itertools.chain.from_iterable(itertools.zip_longest(*cats)) if p]
    creative = [p for p in order if p["_cat"] == "creative"]
    order = creative + [p for p in order if p["_cat"] != "creative"]
    day, out, used = 0, [], []
    for p in order:
        if len(used) >= per_day:
            day, used = day + 1, []
        if p["_handle"] in [u["_handle"] for u in used]:  # push repeats to the next day
            day, used = day + 1, []
        d = start + dt.timedelta(days=day)
        slot = SLOTS_UTC[len(used) % len(SLOTS_UTC)]
        if slot < "12:00:00":  # early-UTC slots are the previous US evening
            d = d + dt.timedelta(days=1)
        p["Publish date"] = f"{d.isoformat()}T{slot}"
        used.append(p)
        out.append(p)
    return out


def append_queue(q, pins):
    """Add Pins to pinterest_post.py's queue, skipping images already queued or posted."""
    from pinterest_post import FIELDS
    rows = list(csv.DictReader(q.open(newline=""))) if q.exists() else []
    seen = {r["media_urls"] for r in rows}
    new = [{"publish_at": p["Publish date"] + "Z", "media_type": "image", "media_urls": p["Media URL"],
            "title": p["Title"], "description": p["Description"], "link": p["Link"],
            "alt_text": p["Title"], "board": p["Pinterest board"], "keywords": p["Keywords"],
            "ai": "none", "product_handle": p["_handle"], "source": "store-photo", "status": "queued"}
           for p in pins if p["Media URL"] not in seen]
    with q.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader(); w.writerows(rows + new)
    print(f"queued {len(new)} store-photo Pins ({len(pins) - len(new)} already in the queue)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default=(dt.date.today() + dt.timedelta(days=1)).isoformat())
    ap.add_argument("--per-day", type=int, default=5)
    ap.add_argument("--campaign", default=None, help="UTM campaign, default pin-<start month>")
    ap.add_argument("--catalog", help="products.json file instead of the live store")
    ap.add_argument("--out", default=str(HERE / "out"))
    ap.add_argument("--queue", help="append to this API queue CSV (pinterest_post.py) instead of "
                                    "writing bulk-upload files")
    ap.add_argument("--limit", type=int, help="only the first N scheduled Pins")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start)
    campaign = a.campaign or f"pin-{start:%Y-%m}"

    kws = load_keywords()
    pins = []
    skipped = []
    for p in load_catalog(a.catalog):
        cat = categorize(p)
        made = product_pins(p, cat, kws.get(cat, []), campaign)
        (pins.extend(made) if made else skipped.append(p["handle"]))
    pins += load_creative(campaign)
    pins = schedule(pins, start, a.per_day)
    if a.limit:
        pins = pins[: a.limit]
    if a.queue:
        return append_queue(pathlib.Path(a.queue), pins)

    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    files = []
    for n, chunk in enumerate(itertools.zip_longest(*[iter(pins)] * 200), 1):
        rows = [r for r in chunk if r]
        f = out / f"pinterest_bulk_{start:%Y%m%d}_part{n}.csv"
        with f.open("w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=COLUMNS, extrasaction="ignore")
            w.writeheader(); w.writerows(rows)
        files.append(f)
    last = max(p["Publish date"] for p in pins)[:10]
    print(f"{len(pins)} Pins for {len({p['_handle'] for p in pins})} products, "
          f"{a.per_day}/day from {start} to {last}")
    print("boards:", dict(collections.Counter(p["Pinterest board"] for p in pins)))
    if skipped:
        print("skipped (sold out or no photo):", ", ".join(skipped))
    for f in files:
        print("wrote", f)


if __name__ == "__main__":
    main()
