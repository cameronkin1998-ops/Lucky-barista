#!/usr/bin/env python3
"""Pull live Pinterest search trends for coffee topics and merge them into keywords.csv.

Uses Pinterest API v5 GET /trends/keywords/{region}/top/{trend_type}. A free
Trial-access developer app is enough (scope: user_accounts:read).

Needs env var PINTEREST_ACCESS_TOKEN (set it in the cloud environment settings,
never in chat or in the repo).

Usage:
  python3 pinterest_trends.py                 # US, growing + monthly + seasonal
  python3 pinterest_trends.py --region CA --dry-run
"""
import argparse, csv, json, os, pathlib, sys, urllib.parse, urllib.request

API = "https://api.pinterest.com/v5/trends/keywords/{region}/top/{trend_type}"
HERE = pathlib.Path(__file__).parent
KEYWORDS = HERE / "keywords.csv"
TRENDS_LOG = HERE / "trends_latest.json"

# Seed words sent as include_keywords; each maps a trending keyword to a product category.
CATEGORY_WORDS = {
    "frother": ["froth", "foam", "latte", "cappuccino", "matcha"],
    "espresso": ["espresso", "coffee bar", "coffee station", "coffee corner"],
    "portable": ["camping", "travel coffee", "portable", "road trip"],
    "capsule": ["capsule", "pod", "nespresso"],
    "grinder": ["grinder", "pour over", "coffee beans"],
    "commercial": ["coffee shop", "cafe"],
    "tool": ["barista", "latte art", "coffee accessories"],
    "mug": ["mug", "desk", "coworker"],
}
BOARD = {
    "frother": "Latte Art & Milk Frothing", "espresso": "Espresso at Home",
    "portable": "Travel & Camping Coffee", "capsule": "Capsule Coffee Machines",
    "grinder": "Barista Tools & Accessories", "commercial": "Coffee Shop Equipment",
    "tool": "Barista Tools & Accessories", "mug": "Coffee Gift Ideas",
}
GIFT_WORDS = ["gift", "stocking stuffer", "christmas", "valentine", "mothers day", "fathers day"]
INCLUDE = ["coffee", "espresso", "latte", "barista", "cafe", "coffee gift"]


def fetch(token, region, trend_type):
    q = urllib.parse.urlencode(
        [("limit", 50), ("interests", "food_and_drinks"), ("interests", "home_decor"),
         ("interests", "event_planning")] + [("include_keywords", k) for k in INCLUDE])
    req = urllib.request.Request(API.format(region=region, trend_type=trend_type) + "?" + q,
                                 headers={"Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r).get("trends", [])


def categorize(keyword):
    k = keyword.lower()
    cats = [c for c, words in CATEGORY_WORDS.items() if any(w in k for w in words)]
    if any(w in k for w in GIFT_WORDS):
        cats = cats or ["frother", "tool", "mug"]  # gift searches go to impulse-priced products
        return [(c, "Coffee Gift Ideas") for c in cats]
    return [(c, BOARD[c]) for c in cats]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--region", default="US")
    p.add_argument("--types", default="growing,monthly,seasonal")
    p.add_argument("--dry-run", action="store_true", help="print, don't write keywords.csv")
    a = p.parse_args()
    token = os.environ.get("PINTEREST_ACCESS_TOKEN")
    if not token:
        sys.exit("PINTEREST_ACCESS_TOKEN is not set. See README.md, 'Connect Pinterest Trends'.")

    found = {}
    for t in a.types.split(","):
        for tr in fetch(token, a.region, t):
            kw = tr["keyword"].strip().lower()
            found.setdefault(kw, {"keyword": kw, "trend_types": [], "wow": tr.get("pct_growth_wow"),
                                  "mom": tr.get("pct_growth_mom"), "yoy": tr.get("pct_growth_yoy")})
            found[kw]["trend_types"].append(t)
    TRENDS_LOG.write_text(json.dumps(sorted(found.values(), key=lambda x: -(x["mom"] or 0)), indent=1))

    rows = list(csv.DictReader(KEYWORDS.open())) if KEYWORDS.exists() else []
    rows = [r for r in rows if r["source"] == "seed"]  # drop last run's trend rows, keep seeds
    seen = {(r["category"], r["keyword"]) for r in rows}
    added = 0
    for kw, info in found.items():
        for cat, board in categorize(kw):
            if (cat, kw) not in seen:
                rows.append({"category": cat, "keyword": kw, "board": board,
                             "source": f"trend:{'+'.join(info['trend_types'])}:mom{info['mom']}"})
                seen.add((cat, kw)); added += 1
    print(f"{len(found)} trending keywords, {added} mapped to products")
    for kw, info in list(found.items())[:25]:
        print(f"  {kw:40s} mom {info['mom']}%  {','.join(info['trend_types'])}")
    if not a.dry_run:
        with KEYWORDS.open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["category", "keyword", "board", "source"])
            w.writeheader(); w.writerows(rows)
        print(f"wrote {KEYWORDS}")


if __name__ == "__main__":
    main()
