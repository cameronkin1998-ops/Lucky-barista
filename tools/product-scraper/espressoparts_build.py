"""Build a Shopify draft import CSV from scraped Espresso Parts product JSON.

Inputs, in WORK_DIR (default ./espressoparts):
  <collection>.handles   one product handle per line, read from the collection pages
  json/<handle>.json     https://www.espressoparts.com/products/<handle>.json
espressoparts.com rate-limits /products.json (429), so fetch each product's .json
one at a time, about 3 seconds apart.

  python espressoparts_build.py [out.csv] [work_dir]

Merges listings that differ only by color into one product with a Color option,
drops commercial parts/supplies, and tags each product with its source collection.
"""
import csv, json, re, sys, types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scrape_products as sp  # noqa: E402

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "espressoparts_import.csv")
EP = Path(sys.argv[2] if len(sys.argv) > 2 else "espressoparts")

COLLECTIONS = {
    "cups-and-porcelain-coffee-mugs": ("Cups & Mugs", "drinkware"),
    "coffee-espresso-gear-scales-tampers-pitchers-more": ("Barista Tools", "barista-tools"),
}

# Commercial-only, replacement parts, janitorial or bulk-pack items: not for home buyers.
EXCLUDE = re.compile(
    r"custom printing|calibration weight|button cell|CJ4000|10\" Round Brush|tongs|scissors|can opener|"
    r"ice scoop|pour spouts - 12pk|trash can|combo knock|pro-fondi|knock box drawer|receptacle drawer|"
    r"moisture guard|caf[eé] starter kit|utility cleaning brush|wide flat brush|bar towels?.*12 ct|"
    r"air pot brush|dustpan|toilet brush|replacement bar|hush gasket|rubber bar cover|"
    r"puqpress m\d|puqpress m3 bracket|open box|replacement (brush|bristles|pads)|cafe counter top brush|"
    r"foam tipped cleaning brush|cupping spoon - standard style economical|"
    # cafe-volume equipment (the commercial Ditting grinders never sold here)
    r"automatic (coffee )?tamper|cube tamp|bean doser|puqpress navigator",
    re.I,
)

COLORS = [
    "Peri Twinkle", "Stone Gray", "Stone Blue", "Ocean Blue", "Smoke Green", "Mint Chip", "Matte Black",
    "Pitch Black", "Classic Black", "Beige White", "Space Gray", "Cool White", "Matte White", "Gloss White",
    "Pearl White", "Matte Pink", "Bocote Wood", "White", "Black", "Gray", "Grey", "Smoke", "Amethyst",
    "Periwinkle", "Indigo", "Denim", "Blue", "Teal", "Mint", "Sage", "Lotus", "Emerald", "Yellow", "Canary",
    "Orange", "Papaya", "Amber", "Rhubarb", "Red", "Pink", "Brown", "Clear", "Silver", "Gold", "Cherry",
    "Turquoise", "Walnut",
]
COLOR_RE = re.compile(r"\b(" + "|".join(re.escape(c) for c in COLORS) + r")\b")


def split_color(title):
    m = COLOR_RE.search(title)
    if not m:
        return title, None
    key = (title[: m.start()] + title[m.end():])
    key = re.sub(r"\s*[-–,]\s*(?=[-–,(]|$)", "", key)       # dangling separators
    key = re.sub(r"\(\s*\)|\s{2,}", " ", key).strip(" -–,")
    key = re.sub(r"\s+,", ",", key)
    key = re.sub(r"\s*[-–]\s*\(", " (", key)
    key = re.sub(r"(\w)\(", r"\1 (", key)
    key = re.sub(r"(\d)\s?oz\b\.?", r"\1oz", key)
    return key, m.group(1).replace("Grey", "Gray")


VENDOR_NAME = {"NotNeutral": "notNeutral", "R.S.V.P.": "RSVP", "Pallö": "Pällo", "Libbey Glass": "Libbey"}
TAG_RULES = [
    (r"espresso cup|demitasse", "espresso cups"), (r"cappuccino", "cappuccino cups"),
    (r"latte cup|latte glass", "latte cups"), (r"cortado", "cortado glass"), (r"\bmug\b", "coffee mugs"),
    (r"travel mug|water bottle|carter", "travel mugs"), (r"glass", "glassware"),
    (r"double-wall", "double wall glass"), (r"shot glass|measuring glass", "shot glasses"),
    (r"pitcher|milk pot|steam kit", "milk pitchers"), (r"thermometer", "milk thermometers"),
    (r"scale", "coffee scales"), (r"tamper|tamp", "tampers"), (r"knock ?box", "knock boxes"),
    (r"distribution|wdt|leveler|dosing ring", "distribution tools"), (r"brush|towel|cleaner|rinza", "cleaning"),
    (r"timer", "shot timers"), (r"spoon|whisk", "spoons and whisks"), (r"syrup", "syrup station"),
    (r"whipper|charger", "cream whippers"), (r"shaker|jigger|muddler|strainer", "bar tools"),
]


def finish(m):
    """Clean title, add brand prefix, category tags and basic SEO fields."""
    t = re.sub(r"\s+", " ", m["title"]).strip(" -–,")
    t = re.sub(r"(\d)\s?oz\.?", r"\1oz", t)
    vendor = m["vendor"]
    shown = VENDOR_NAME.get(vendor, vendor)
    if shown.lower().replace(" ", "") not in t.lower().replace(" ", ""):
        t = f"{shown} {t}"
    t = t.replace("NotNeutral", "notNeutral")
    m["title"] = t
    m["vendor"] = shown
    low = t.lower()
    m["extra_tags"] = [tag for pat, tag in TAG_RULES if re.search(pat, low)]
    text = re.sub(r"<[^>]+>", " ", m["body_html"] or "")
    text = re.sub(r"\s+", " ", sp.html.unescape(text)).strip()
    if len(text) > 155:
        text = text[:152].rsplit(" ", 1)[0].rstrip(",.;:") + "..."
    m["seo_desc"] = text
    seo_t = f"{t} | Lucky Barista"
    m["seo_title"] = seo_t if len(seo_t) <= 70 else t[:70].rsplit(" ", 1)[0]


def main():
    coll_of = {}
    for slug in COLLECTIONS:
        for h in (EP / f"{slug}.handles").read_text().split():
            coll_of.setdefault(h, slug)

    products, skipped, missing = [], [], []
    for h, slug in coll_of.items():
        f = EP / "json" / f"{h}.json"
        if not f.exists():
            missing.append(h)
            continue
        p = json.loads(f.read_text())["product"]
        if EXCLUDE.search(p["title"]):
            skipped.append((p["title"], "commercial/parts/bulk"))
            continue
        m = sp.shopify_product_to_model(p, f"https://www.espressoparts.com/products/{h}")
        m["collection"] = slug
        products.append(m)

    # group by color
    groups = {}
    for m in products:
        key, color = split_color(m["title"])
        key = re.sub(r"^notNeutral\s+", "", key, flags=re.I)
        single = len(m["variants"]) <= 1
        gk = (m["vendor"], key) if color and single else ("__solo__", m["handle"])
        groups.setdefault(gk, []).append((color, m))

    merged = []
    for (vendor, key), items in groups.items():
        if vendor == "__solo__" or len(items) == 1:
            merged.extend(m for _, m in items)
            continue
        items.sort(key=lambda cm: COLORS.index(cm[0]) if cm[0] in COLORS else 99)
        base = items[0][1]
        imgs, seen = [], set()
        variants = []
        for color, m in items:
            first_img = m["images"][0]["src"] if m["images"] else ""
            for im in m["images"]:
                if im["src"] not in seen:
                    seen.add(im["src"])
                    imgs.append(im)
            v = dict(m["variants"][0])
            v["options"] = [color]
            v["image"] = first_img
            v["source"] = m["source"]
            variants.append(v)
        merged.append({
            **base,
            "title": key,
            "handle": sp.slugify(key),
            "options": ["Color"],
            "variants": variants,
            "images": imgs,
            "source": " | ".join(m["source"] for _, m in items),
        })

    # handle collisions
    seen_h = {}
    for m in merged:
        h = m["handle"]
        if h in seen_h:
            seen_h[h] += 1
            m["handle"] = f"{h}-{seen_h[h]}"
        else:
            seen_h[h] = 1

    rows = []
    for m in merged:
        finish(m)
        ptype, tag = COLLECTIONS[m["collection"]]
        a = types.SimpleNamespace(markup=1.0, price_ending=None, cost_from_source=False, vendor=None,
                                  type=ptype, tags=f"espresso-parts, {tag}", status="draft", inventory=None)
        m["tags"] = []  # supplier's internal tags are noise for this store
        a.tags += ", " + ", ".join(m["extra_tags"]) if m["extra_tags"] else ""
        pr = sp.product_rows(m, a)
        pr[0]["SEO title"], pr[0]["SEO description"] = m["seo_title"], m["seo_desc"]
        rows.extend(pr)

    with OUT.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=sp.COLUMNS)
        w.writeheader()
        w.writerows(rows)

    src = OUT.with_name(OUT.stem + "_sources.csv")
    with src.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["handle", "title", "vendor", "collection", "variants", "price_range", "source_urls"])
        for m in merged:
            prices = sorted(float(v["price"]) for v in m["variants"])
            w.writerow([m["handle"], m["title"], m["vendor"], COLLECTIONS[m["collection"]][0], len(m["variants"]),
                        f"{prices[0]:.2f}" + (f"-{prices[-1]:.2f}" if prices[-1] != prices[0] else ""),
                        m["source"]])

    print(f"listings scraped: {len(products)+len(skipped)}  skipped: {len(skipped)}  missing: {len(missing)}")
    print(f"products after merging colors: {len(merged)}  csv rows: {len(rows)}")
    for t, why in skipped:
        print("  skip:", t)
    if missing:
        print("missing:", missing[:20])


if __name__ == "__main__":
    main()
