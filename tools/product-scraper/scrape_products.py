#!/usr/bin/env python3
"""Scrape product pages into a Shopify bulk-import CSV.

Works with:
  * Shopify stores (any URL under /products/<handle>, a /collections/<name> URL,
    or a store's home page with --all). Uses Shopify's public product JSON,
    so you get every variant, option, price and image.
  * Most other online stores, through the schema.org "Product" data
    (JSON-LD) that stores embed for Google, with an Open Graph fallback.

Examples:
  python scrape_products.py https://supplier.com/products/milk-frother -o out.csv
  python scrape_products.py --file urls.txt --markup 1.8 --vendor "Lucky Barista"
  python scrape_products.py https://supplier.com/collections/espresso --limit 50
  python scrape_products.py https://supplier.com --all

Products are written with Status "draft" by default, so nothing goes live
until you review it in Shopify admin.
"""
from __future__ import annotations

import argparse
import csv
import html
import json
import re
import sys
import time
from decimal import ROUND_HALF_UP, Decimal
from urllib.parse import urljoin, urlparse, urlunparse

import requests
from bs4 import BeautifulSoup

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)

# Column names from Shopify's current product CSV template
# (help.shopify.com/en/manual/products/import-export/using-csv).
COLUMNS = [
    "Title",
    "URL handle",
    "Description",
    "Vendor",
    "Product category",
    "Type",
    "Tags",
    "Published on online store",
    "Status",
    "SKU",
    "Barcode",
    "Option1 name",
    "Option1 value",
    "Option2 name",
    "Option2 value",
    "Option3 name",
    "Option3 value",
    "Price",
    "Compare-at price",
    "Cost per item",
    "Charge tax",
    "Inventory tracker",
    "Inventory quantity",
    "Continue selling when out of stock",
    "Weight value (grams)",
    "Weight unit for display",
    "Requires shipping",
    "Fulfillment service",
    "Product image URL",
    "Image position",
    "Image alt text",
    "Variant image URL",
    "Gift card",
    "SEO title",
    "SEO description",
]

session = requests.Session()
session.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"})


# --------------------------------------------------------------------------- utils

def slugify(text: str) -> str:
    text = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return text[:200] or "product"


def money(value, markup: Decimal = Decimal(1), round_to: str | None = None) -> str:
    """Format a price, optionally applying a markup and a .99/.95 style ending."""
    if value in (None, ""):
        return ""
    try:
        d = Decimal(str(value).replace(",", "").replace("$", "").strip())
    except Exception:
        return ""
    d = d * markup
    if round_to:
        ending = Decimal(round_to)
        d = d.to_integral_value(rounding="ROUND_FLOOR") + ending
    return str(d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def fetch(url: str, delay: float) -> requests.Response | None:
    time.sleep(delay)
    try:
        r = session.get(url, timeout=25)
    except requests.RequestException as e:
        print(f"  ! could not reach {url}: {e}", file=sys.stderr)
        return None
    if r.status_code != 200:
        print(f"  ! {url} returned HTTP {r.status_code}", file=sys.stderr)
        return None
    return r


def strip_query(url: str) -> str:
    p = urlparse(url)
    return urlunparse((p.scheme, p.netloc, p.path.rstrip("/"), "", "", ""))


def clean_html(raw: str) -> str:
    """Keep simple formatting tags, drop scripts/styles/attributes noise."""
    if not raw:
        return ""
    soup = BeautifulSoup(raw, "html.parser")
    for t in soup(["script", "style", "iframe", "noscript", "meta", "link"]):
        t.decompose()
    for t in soup.find_all(True):
        t.attrs = {k: v for k, v in t.attrs.items() if k in ("href", "src", "alt")}
    return str(soup).strip()


# ------------------------------------------------------------------ data model
# A product is a dict:
#   title, handle, body_html, vendor, type, tags(list), source,
#   options: [names], variants: [{options:[...], price, compare_at, sku,
#            barcode, grams, image}], images: [{src, alt}]

def shopify_product_to_model(p: dict, source: str) -> dict:
    options = [o["name"] if isinstance(o, dict) else o for o in p.get("options", [])]
    img_by_id = {}
    images = []
    for img in p.get("images", []):
        src = img.get("src") if isinstance(img, dict) else img
        if src and src.startswith("//"):
            src = "https:" + src
        images.append({"src": src, "alt": (img.get("alt") if isinstance(img, dict) else "") or ""})
        if isinstance(img, dict) and img.get("id"):
            img_by_id[img["id"]] = src
    variants = []
    for v in p.get("variants", []):
        vimg = ""
        if isinstance(v.get("featured_image"), dict):
            vimg = v["featured_image"].get("src", "")
        elif v.get("image_id") in img_by_id:
            vimg = img_by_id[v["image_id"]]
        price = v.get("price")
        compare = v.get("compare_at_price")
        # products.js returns cents as ints; products.json returns "19.99" strings
        if isinstance(price, int):
            price = price / 100
        if isinstance(compare, int):
            compare = compare / 100
        variants.append({
            "options": [v.get("option1"), v.get("option2"), v.get("option3")][: len(options)],
            "price": price,
            "compare_at": compare,
            "sku": v.get("sku") or "",
            "barcode": v.get("barcode") or "",
            "grams": v.get("grams") or "",
            "image": vimg,
        })
    tags = p.get("tags", [])
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",") if t.strip()]
    return {
        "title": p.get("title", ""),
        "handle": p.get("handle") or slugify(p.get("title", "")),
        "body_html": p.get("body_html") or p.get("description") or "",
        "vendor": (p.get("vendor") or "").strip(),
        "type": p.get("product_type") or p.get("type") or "",
        "tags": tags,
        "options": options,
        "variants": variants,
        "images": images,
        "source": source,
    }


def try_shopify_product(url: str, delay: float) -> dict | None:
    m = re.search(r"/products/([^/?#]+)", url)
    if not m:
        return None
    base = url[: m.end()]
    r = fetch(base + ".json", delay)
    if r is not None:
        try:
            return shopify_product_to_model(r.json()["product"], strip_query(url))
        except (ValueError, KeyError):
            pass
    return None


def iter_shopify_listing(url: str, limit: int | None, delay: float):
    """Yield products from /products.json or /collections/<x>/products.json."""
    p = urlparse(url)
    m = re.search(r"(/collections/[^/?#]+)", p.path)
    path = (m.group(1) if m else "") + "/products.json"
    root = f"{p.scheme}://{p.netloc}"
    page, count = 1, 0
    while True:
        r = fetch(f"{root}{path}?limit=250&page={page}", delay)
        if r is None:
            return
        try:
            items = r.json().get("products", [])
        except ValueError:
            print(f"  ! {root} does not look like a Shopify store", file=sys.stderr)
            return
        if not items:
            return
        for item in items:
            yield shopify_product_to_model(item, f"{root}/products/{item.get('handle')}")
            count += 1
            if limit and count >= limit:
                return
        page += 1


def _find_product_ld(data):
    if isinstance(data, list):
        for d in data:
            found = _find_product_ld(d)
            if found:
                return found
    elif isinstance(data, dict):
        t = data.get("@type")
        types = t if isinstance(t, list) else [t]
        if "Product" in types or "ProductGroup" in types:
            return data
        if "@graph" in data:
            return _find_product_ld(data["@graph"])
    return None


def _as_list(x):
    if x is None:
        return []
    return x if isinstance(x, list) else [x]


def generic_product(url: str, delay: float) -> dict | None:
    r = fetch(url, delay)
    if r is None:
        return None
    soup = BeautifulSoup(r.text, "html.parser")

    ld = None
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            ld = _find_product_ld(json.loads(tag.string or tag.get_text() or "null"))
        except (ValueError, TypeError):
            continue
        if ld:
            break

    def meta(*names):
        for n in names:
            t = soup.find("meta", attrs={"property": n}) or soup.find("meta", attrs={"name": n})
            if t and t.get("content"):
                return t["content"].strip()
        return ""

    title = (ld or {}).get("name") or meta("og:title") or (soup.title.string.strip() if soup.title and soup.title.string else "")
    if not title:
        print(f"  ! no product data found on {url}", file=sys.stderr)
        return None
    title = html.unescape(title)

    body = ""
    if ld and ld.get("description"):
        body = "<p>" + html.escape(html.unescape(ld["description"])) + "</p>"
    elif meta("og:description", "description"):
        body = "<p>" + html.escape(meta("og:description", "description")) + "</p>"

    brand = (ld or {}).get("brand")
    if isinstance(brand, dict):
        brand = brand.get("name", "")
    brand = brand or meta("og:site_name") or ""

    images = []
    for img in _as_list((ld or {}).get("image")):
        src = img.get("url") or img.get("contentUrl") if isinstance(img, dict) else img
        if src:
            images.append({"src": urljoin(url, src), "alt": title})
    if not images and meta("og:image"):
        images.append({"src": urljoin(url, meta("og:image")), "alt": title})

    variants = []
    ld_variants = _as_list((ld or {}).get("hasVariant"))
    if not ld_variants and ld:
        ld_variants = [ld]
    for v in ld_variants:
        offers = _as_list(v.get("offers"))
        offer = offers[0] if offers else {}
        if offer.get("@type") == "AggregateOffer":
            price = offer.get("lowPrice") or offer.get("price")
        else:
            price = offer.get("price")
            if price is None and isinstance(offer.get("priceSpecification"), dict):
                price = offer["priceSpecification"].get("price")
        vimg = v.get("image")
        if isinstance(vimg, list):
            vimg = vimg[0] if vimg else ""
        if isinstance(vimg, dict):
            vimg = vimg.get("url", "")
        name = v.get("name") or ""
        variants.append({
            "options": [name.replace(title, "").strip(" -–/") or name] if len(ld_variants) > 1 else [],
            "price": price,
            "compare_at": "",
            "sku": v.get("sku") or "",
            "barcode": v.get("gtin13") or v.get("gtin12") or v.get("gtin") or "",
            "grams": "",
            "image": urljoin(url, vimg) if vimg and len(ld_variants) > 1 else "",
        })
    if not variants:
        variants = [{"options": [], "price": meta("product:price:amount", "og:price:amount"),
                     "compare_at": "", "sku": "", "barcode": "", "grams": "", "image": ""}]

    return {
        "title": title,
        "handle": slugify(title),
        "body_html": body,
        "vendor": brand,
        "type": (ld or {}).get("category", "") if isinstance((ld or {}).get("category"), str) else "",
        "tags": [],
        "options": ["Option"] if len(variants) > 1 else [],
        "variants": variants,
        "images": images,
        "source": strip_query(url),
    }


# ------------------------------------------------------------------ CSV output

def product_rows(p: dict, a) -> list[dict]:
    rows = []
    markup = Decimal(str(a.markup))
    tags = list(p["tags"]) + [t.strip() for t in (a.tags or "").split(",") if t.strip()]
    body = clean_html(p["body_html"])
    options = p["options"]
    # Shopify's default single variant uses option "Title" / "Default Title"
    single_default = len(p["variants"]) <= 1 and (not options or options == ["Title"])

    for i, v in enumerate(p["variants"] or [{}]):
        orig_price = v.get("price")
        row = {c: "" for c in COLUMNS}
        row["URL handle"] = p["handle"]
        if single_default:
            row["Option1 name"], row["Option1 value"] = "Title", "Default Title"
        else:
            for n, name in enumerate(options[:3], start=1):
                row[f"Option{n} name"] = name if i == 0 else ""
                vals = v.get("options") or []
                row[f"Option{n} value"] = (vals[n - 1] if n - 1 < len(vals) else "") or ""
        row["SKU"] = v.get("sku", "")
        row["Barcode"] = v.get("barcode", "")
        row["Price"] = money(orig_price, markup, a.price_ending)
        row["Compare-at price"] = money(v.get("compare_at"), markup, a.price_ending)
        if a.cost_from_source:
            row["Cost per item"] = money(orig_price)
        row["Charge tax"] = "TRUE"
        row["Inventory tracker"] = "shopify" if a.inventory is not None else ""
        row["Inventory quantity"] = str(a.inventory) if a.inventory is not None else ""
        row["Continue selling when out of stock"] = "DENY"
        row["Weight value (grams)"] = str(v.get("grams") or "")
        row["Weight unit for display"] = "lb"
        row["Requires shipping"] = "TRUE"
        row["Fulfillment service"] = "manual"
        row["Variant image URL"] = v.get("image", "")
        if i == 0:
            row["Title"] = p["title"]
            row["Description"] = body
            row["Vendor"] = a.vendor or p["vendor"]
            row["Type"] = a.type or p["type"]
            row["Tags"] = ", ".join(dict.fromkeys(tags))
            row["Published on online store"] = "TRUE" if a.status == "active" else "FALSE"
            row["Status"] = a.status
            row["Gift card"] = "FALSE"
        if i < len(p["images"]):
            row["Product image URL"] = p["images"][i]["src"]
            row["Image position"] = str(i + 1)
            row["Image alt text"] = p["images"][i]["alt"] or p["title"]
        rows.append(row)

    # extra images beyond the number of variants get their own rows
    for j in range(len(rows), len(p["images"])):
        row = {c: "" for c in COLUMNS}
        row["URL handle"] = p["handle"]
        row["Product image URL"] = p["images"][j]["src"]
        row["Image position"] = str(j + 1)
        row["Image alt text"] = p["images"][j]["alt"] or p["title"]
        rows.append(row)
    return rows


# ------------------------------------------------------------------ main

def collect(url: str, a) -> list[dict]:
    url = url.strip()
    if not url or url.startswith("#"):
        return []
    if not url.startswith("http"):
        url = "https://" + url
    print(f"- {url}", file=sys.stderr)
    if "/products/" in url:
        p = try_shopify_product(url, a.delay) or generic_product(url, a.delay)
        return [p] if p else []
    if "/collections/" in url or a.all:
        found = list(iter_shopify_listing(url, a.limit, a.delay))
        if found:
            return found
    p = generic_product(url, a.delay)
    return [p] if p else []


def main(argv=None):
    ap = argparse.ArgumentParser(description="Scrape product pages into a Shopify import CSV.")
    ap.add_argument("urls", nargs="*", help="product, collection or store URLs")
    ap.add_argument("-f", "--file", help="text file with one URL per line")
    ap.add_argument("-o", "--output", default="products_import.csv")
    ap.add_argument("--all", action="store_true", help="for a Shopify store home page, pull every product")
    ap.add_argument("--limit", type=int, help="max products per collection/store")
    ap.add_argument("--markup", type=float, default=1.0, help="multiply scraped prices, e.g. 1.8")
    ap.add_argument("--price-ending", help='force prices to end in this, e.g. ".99" or ".95"')
    ap.add_argument("--cost-from-source", action="store_true",
                    help="put the scraped (supplier) price into Cost per item")
    ap.add_argument("--vendor", help="override Vendor for every product")
    ap.add_argument("--type", help="set Type for every product")
    ap.add_argument("--tags", help="comma-separated tags to add to every product")
    ap.add_argument("--status", default="draft", choices=["draft", "active", "archived"])
    ap.add_argument("--inventory", type=int, help="set a starting inventory quantity (tracked)")
    ap.add_argument("--delay", type=float, default=1.0, help="seconds between requests")
    a = ap.parse_args(argv)

    urls = list(a.urls)
    if a.file:
        with open(a.file, encoding="utf-8") as fh:
            urls += fh.read().splitlines()
    if not urls:
        ap.error("give at least one URL or --file")

    products, seen, seen_sources = [], set(), set()
    for u in urls:
        for p in collect(u, a):
            if p["source"] in seen_sources:
                continue  # same product listed twice in the input
            seen_sources.add(p["source"])
            has_price = any(v.get("price") not in (None, "") for v in p["variants"])
            if not has_price and not p["images"]:
                print(f"  ! skipped {p['source']}: no price or images found. The site is "
                      "probably blocking scrapers.", file=sys.stderr)
                continue
            if not has_price or not p["images"]:
                print(f"  ! {p['source']}: missing {'price' if not has_price else 'images'}; "
                      "check this row before importing.", file=sys.stderr)
            handle = p["handle"]
            if handle in seen:
                n = 2
                while f"{handle}-{n}" in seen:
                    n += 1
                p["handle"] = f"{handle}-{n}"
            seen.add(p["handle"])
            products.append(p)

    with open(a.output, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        w.writeheader()
        for p in products:
            w.writerows(product_rows(p, a))

    # Shopify's importer only wants its own columns, so the page each product
    # came from goes in a separate file for your records.
    sources = re.sub(r"\.csv$", "", a.output) + "_sources.csv"
    with open(sources, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["URL handle", "Title", "Source URL"])
        for p in products:
            w.writerow([p["handle"], p["title"], p["source"]])

    print(f"\nWrote {len(products)} products to {a.output} (sources in {sources})", file=sys.stderr)
    return 0 if products else 1


if __name__ == "__main__":
    sys.exit(main())
