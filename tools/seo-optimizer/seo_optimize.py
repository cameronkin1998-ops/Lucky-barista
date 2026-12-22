#!/usr/bin/env python3
"""SEO + conversion optimizer for Shopify product import CSVs.

Reads a Shopify product CSV (for example one written by tools/product-scraper),
researches keywords with the Keywords Everywhere API, pulls product performance
from the GA4 Data API, and writes:

  <out>.csv          the same Shopify CSV with SEO title, SEO description, tags,
                     type, image alt text (and optionally title, description, handle)
                     rewritten
  <out>_report.csv   one row per product: chosen keywords, volumes, GA4 numbers,
                     problems found and a priority score

Credentials come from environment variables, never from the command line:

  KEYWORDS_EVERYWHERE_API_KEY   Keywords Everywhere API key
  GA4_PROPERTY_ID               numeric GA4 property id, e.g. 123456789
  GA4_SERVICE_ACCOUNT_JSON      the service account key JSON itself, or
  GA4_SERVICE_ACCOUNT_B64       that JSON base64-encoded (for settings boxes that reject raw JSON), or
  GOOGLE_APPLICATION_CREDENTIALS  a path to that JSON file

Both data sources are optional: without them the script still audits the
listings and writes keyword-ready SEO fields from its built-in keyword map.
"""
from __future__ import annotations

import argparse
import csv
import html
import json
import os
import re
import sys
import time
from collections import Counter, OrderedDict
from pathlib import Path

STORE_NAME = "Lucky Barista"
KE_URL = "https://api.keywordseverywhere.com/v1"

# ---------------------------------------------------------------------------
# Product classes: how to recognise a product and which searches it can rank for.
# Order matters: the first match wins, so specific accessories come before
# the machines they mention ("Portafilter for H10A" is a portafilter).
# ---------------------------------------------------------------------------
CLASSES = [
    # name, title regex, shopify type, seed keywords, conversion hook (meta description)
    ("group head", r"group head", "Coffee Machine Parts",
     ["espresso machine group head", "replacement group head"],
     "A direct replacement part to keep your machine brewing"),
    ("battery", r"batter(y|ies)\b(?!.*espresso maker)", "Coffee Machine Parts",
     ["portable espresso maker battery", "espresso maker battery"],
     "Spare power so your portable espresso never runs flat"),
    ("capsule holder", r"capsule holder|organi[sz]er drawer", "Coffee Accessories",
     ["coffee pod holder", "nespresso pod holder", "coffee pod drawer", "k cup holder"],
     "Keeps pods tidy and in reach"),
    ("accessory kit", r"\bkit\b|\bstand\b|accessories for|barista ultra", "Espresso Accessories",
     ["portable espresso maker accessories", "espresso accessories kit", "bottomless portafilter kit"],
     "Turn your portable espresso maker into a home setup"),
    ("tamping station", r"tamping station|tamper holder|portafilter holder", "Espresso Accessories",
     ["tamping station", "espresso tamping station", "portafilter holder", "espresso station organizer"],
     "A tidy, stable home for your espresso tools"),
    ("coffee scale", r"\bscale\b", "Coffee Scales",
     ["coffee scale", "coffee scale with timer", "espresso scale", "digital coffee scale", "pour over scale"],
     "Weigh and time every brew for repeatable coffee"),
    ("paper filters", r"paper filter", "Espresso Accessories",
     ["espresso paper filters", "puck paper filters", "58mm paper filters"],
     "A cleaner, sweeter shot in seconds"),
    ("mini vacuum", r"vacuum", "Home Appliances",
     ["mini vacuum cleaner", "handheld vacuum cleaner", "cordless mini vacuum"],
     "Quick cleanups for counters, grinders and car seats"),
    ("wdt tool", r"\bwdt\b|distributor|distribution tool|stirrer", "Espresso Accessories",
     ["wdt tool", "espresso wdt tool", "espresso distribution tool", "espresso stirring tool", "coffee distributor"],
     "Breaks up clumps for even extraction and better crema"),
    ("tamper", r"tamper(?! holder)|tamping station|tamper holder", "Espresso Accessories",
     ["espresso tamper", "coffee tamper", "58mm tamper", "calibrated tamper", "tamping station"],
     "Consistent, level tamps for a more even shot"),
    ("tamping mat", r"tamping mat|corner tamping", "Espresso Accessories",
     ["tamping mat", "espresso tamping mat", "silicone tamping mat"],
     "Protects your counter and steadies the portafilter"),
    ("portafilter", r"portafilter|powder handle", "Espresso Accessories",
     ["bottomless portafilter", "58mm bottomless portafilter", "naked portafilter", "51mm bottomless portafilter"],
     "See your extraction and fix channeling"),
    ("dosing funnel", r"dosing funnel|\bfunnel\b", "Espresso Accessories",
     ["dosing funnel", "espresso dosing funnel", "58mm dosing funnel", "magnetic dosing funnel"],
     "No more grounds on the counter"),
    ("shower screen", r"shower screen|puck screen", "Espresso Accessories",
     ["puck screen", "espresso puck screen", "shower screen espresso", "58mm puck screen"],
     "Even water flow and a cleaner group head"),
    ("knock box", r"grounds bucket|knock box|puck waste", "Espresso Accessories",
     ["espresso knock box", "knock box", "coffee knock box"],
     "Quick, tidy puck disposal"),
    ("milk pitcher", r"milk pitcher|frothing pitcher|milk jug", "Espresso Accessories",
     ["milk frothing pitcher", "milk frothing jug", "latte art pitcher", "steaming pitcher"],
     "Better microfoam and cleaner latte art pours"),
    ("shot cup", r"shot cup|measuring pitcher|measuring cup(?!.*scale)", "Espresso Accessories",
     ["espresso shot glass", "espresso measuring cup", "espresso shot cup"],
     "Measure every shot at a glance"),
    ("spray bottle", r"spray bottle", "Espresso Accessories",
     ["coffee spray bottle", "coffee bean spray bottle", "rdt spray bottle"],
     "Cuts static and grinder mess"),
    ("capsule adapter", r"capsule adapter|adapter system", "Coffee Machine Parts",
     ["capsule adapter", "hibrew capsule adapter", "dolce gusto adapter", "nespresso adapter"],
     "Brew more capsule types with one machine"),
    ("milk frother", r"milk frother|milk warmer|frother", "Milk Frothers",
     ["milk frother", "electric milk frother", "automatic milk frother", "milk frother and steamer",
      "hot and cold milk frother", "cold foam maker"],
     "Café-style hot and cold foam at the push of a button"),
    ("manual grinder", r"manual coffee grinder|hand grinder", "Coffee Grinders",
     ["manual coffee grinder", "hand coffee grinder", "manual burr grinder"],
     "Fresh, even grounds anywhere"),
    ("portable grinder", r"portable.*grinder|wireless.*grinder|grinder.*portable", "Coffee Grinders",
     ["portable coffee grinder", "electric portable coffee grinder", "travel coffee grinder"],
     "Fresh ground coffee anywhere"),
    ("grinder", r"grinder|burr mill", "Coffee Grinders",
     ["coffee grinder", "burr coffee grinder", "espresso grinder", "electric coffee grinder",
      "single dose coffee grinder", "flat burr coffee grinder", "conical burr grinder"],
     "Fresh, consistent grounds for espresso to pour over"),
    ("ice maker", r"ice maker", "Kitchen Appliances",
     ["countertop ice maker", "portable ice maker", "ice maker machine"],
     "Fresh ice for iced coffee on demand"),
    ("turkish coffee", r"turkish coffee", "Coffee Machines",
     ["turkish coffee machine", "electric turkish coffee maker"],
     "Authentic Turkish coffee without watching the pot"),
    ("drip coffee maker", r"drip coffee", "Coffee Machines",
     ["drip coffee maker", "drip coffee machine", "small drip coffee maker"],
     "Simple, fresh drip coffee every morning"),
    ("portable espresso", r"portable|h4[abc]?\b|wireless electric|hand press", "Portable Espresso Makers",
     ["portable espresso maker", "portable espresso machine", "travel espresso maker", "battery espresso maker"],
     "Real espresso at camp, work or on the road"),
    ("single serve", r"k-?cup", "Coffee Machines",
     ["single serve coffee maker", "k cup coffee maker", "pod coffee maker"],
     "Fresh single cups in minutes"),
    ("capsule machine", r"capsule|nes\b|multi[- ]capsule|pod", "Capsule Coffee Machines",
     ["capsule coffee machine", "nespresso compatible machine", "multi capsule coffee machine",
      "pod espresso machine", "dolce gusto compatible machine"],
     "One machine for capsules and ground coffee"),
    ("super automatic", r"fully automatic|one-touch|bean to cup|super automatic", "Espresso Machines",
     ["automatic espresso machine", "super automatic espresso machine", "bean to cup coffee machine",
      "espresso machine with grinder"],
     "Bean-to-cup espresso and milk drinks at one touch"),
    ("espresso machine", r"espresso|coffee machine|coffee maker|cafetera|barista", "Espresso Machines",
     ["espresso machine", "home espresso machine", "semi automatic espresso machine",
      "espresso machine with milk frother", "espresso machine with grinder", "dual boiler espresso machine",
      "espresso machine with steam wand", "20 bar espresso machine", "15 bar espresso machine",
      "pid espresso machine", "stainless steel espresso machine", "compact espresso machine",
      "espresso machine with hot water dispenser"],
     "Café-quality espresso and lattes at home"),
    ("coffee accessory", r".", "Coffee Accessories",
     ["coffee accessories", "espresso accessories"],
     "An easy upgrade for your coffee corner"),
]
CLASS_BY_NAME = {c[0]: c for c in CLASSES}

# Classes that are machines/appliances: their model number belongs in the title.
# Accessories mention models only for compatibility ("for H10A"), so those are kept out.
MACHINE_CLASSES = {"espresso machine", "super automatic", "capsule machine", "single serve",
                   "portable espresso", "drip coffee maker", "turkish coffee", "grinder",
                   "portable grinder", "manual grinder", "milk frother", "ice maker", "mini vacuum"}
# Supplier product types that tell us the class outright.
TYPE_CLASS = {
    "semi-automatic coffee machine": "espresso machine",
    "automatic coffee machine": "super automatic",
    "capsule coffee machine": "capsule machine",
    "portable coffee machine": "portable espresso",
    "milk frother": "milk frother",
    "electronic scale": "coffee scale",
    "drip coffee maker": "drip coffee maker",
    "ice maker machine": "ice maker",
}
ACRONYMS = {"wdt": "WDT", "pid": "PID", "rdt": "RDT", "hibrew": "HiBREW"}

# Keywords that only fit when the title supports them.
KEYWORD_GUARDS = {
    "espresso machine with grinder": r"grinder|bean",
    "espresso machine with milk frother": r"frother|steam|milk",
    "dual boiler espresso machine": r"dual boiler",
    "espresso machine with steam wand": r"steam|frother|milk",
    "20 bar espresso machine": r"\b20\s?bar",
    "15 bar espresso machine": r"\b15\s?bar",
    "pid espresso machine": r"\bpid\b",
    "stainless steel espresso machine": r"stainless|inox",
    "compact espresso machine": r"compact|mini|lite",
    "espresso machine with hot water dispenser": r"hot water",
    "single dose coffee grinder": r"single[- ]dose",
    "flat burr coffee grinder": r"flat burr|\b64\s?mm|\b83\s?mm",
    "conical burr grinder": r"conical",
    "58mm bottomless portafilter": r"58",
    "51mm bottomless portafilter": r"51",
    "58mm tamper": r"58",
    "58mm dosing funnel": r"58",
    "58mm puck screen": r"58",
    "58mm paper filters": r"58",
    "magnetic dosing funnel": r"magnet",
    "calibrated tamper": r"calibrat|spring|constant",
    "tamping station": r"station|holder",
    "dolce gusto compatible machine": r"dolce|gusto|5[- ]?in[- ]?1|6[- ]?in[- ]?1",
    "nespresso compatible machine": r"nes|capsule",
    "hot and cold milk frother": r"cold",
    "cold foam maker": r"cold",
    "coffee scale with timer": r"tim",
    "battery espresso maker": r"batter|wireless|mah",
    "nespresso pod holder": r"nes",
    "k cup holder": r"k-?cup",
    "dolce gusto adapter": r"dolce|gusto",
    "nespresso adapter": r"nes",
}

SPEC_PATTERNS = [
    (r"\b(\d{1,2})\s?-?\s?bar\b", lambda m: f"{m.group(1)} Bar"),
    (r"\bdual boiler\b", lambda m: "Dual Boiler"),
    (r"\bPID\b", lambda m: "PID"),
    (r"\b(\d)\s?-?\s?in\s?-?\s?1\b", lambda m: f"{m.group(1)}-in-1"),
    (r"\b(\d{2})\s?mm\b(?=[^|]*(burr|flat|conical))", lambda m: f"{m.group(1)}mm Burrs"),
    (r"\bstepless\b", lambda m: "Stepless"),
    (r"\bwith (built-in )?grinder\b", lambda m: "Built-in Grinder"),
    (r"\b(milk frother|steam wand)\b", lambda m: m.group(1).title()),
    (r"\b(\d+)\s?(?:grind(?:ing)? (?:settings|levels)|gears|-level)\b", lambda m: f"{m.group(1)} Grind Settings"),
    (r"\b(\d{3,4})\s?w\b", lambda m: f"{m.group(1)}W"),
    (r"\b(\d{3,5})\s?mah\b", lambda m: f"{m.group(1)}mAh"),
    (r"\b(\d(?:\.\d)?)\s?l\b(?! ?ite)", lambda m: f"{m.group(1)}L Tank"),
    (r"\b0\.1\s?g\b", lambda m: "0.1g Precision"),
    (r"\b(\d{3,4})\s?g\b(?!\s?/)|\b(\d{3,4})g/", lambda m: f"{m.group(1) or m.group(2)}g Capacity"),
    (r"\b(\d{2,3})\s?ml\b", lambda m: f"{m.group(1)}ml"),
    (r"\b(5[18])\s?mm\b(?!.*\b5[18]\s?mm)", lambda m: f"{m.group(1)}mm"),
    (r"\b(auto(?:matic)? timer|timer)\b", lambda m: "Timer"),
    (r"\bmagnetic\b", lambda m: "Magnetic"),
    (r"\b(hot (?:&|and) cold|cold/hot)\b", lambda m: "Hot & Cold"),
    (r"\b(51\s?/\s?58|51mm 58mm|51 ?& ?58)\s?mm\b", lambda m: "51/58mm"),
]

MODEL_RE = re.compile(
    r"\b((?:H|G|M|V)\d{1,2}[A-Z]?(?:\s?(?:Plus|Lite|Max|Pro|mini|Touch))?|KCUP\s?\d+)\b", re.I)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def clean_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def strip_html(s: str) -> str:
    return clean_ws(html.unescape(re.sub(r"<[^>]+>", " ", s or "")))


def slugify(s: str, limit: int = 60) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    if len(s) <= limit:
        return s
    return s[:limit].rsplit("-", 1)[0]


def fit(text: str, limit: int) -> str:
    """Cut text to the limit on a word boundary, without dangling separators."""
    text = clean_ws(text)
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0]
    return cut.rstrip(" ,;:|-–&")


def kw_title(kw: str) -> str:
    small = {"and", "with", "for", "to", "of", "a"}
    out = []
    for w in kw.split():
        if w.lower() in small:
            out.append(w.lower())
        elif w.lower() in ACRONYMS:
            out.append(ACRONYMS[w.lower()])
        elif re.match(r"^\d+mm$", w):
            out.append(w)
        else:
            out.append(w[:1].upper() + w[1:])
    return " ".join(out)


def classify(title: str, ptype: str) -> tuple:
    t = clean_ws(ptype).lower()
    if t in TYPE_CLASS:
        cls = CLASS_BY_NAME[TYPE_CLASS[t]]
        # refine portable vs. manual grinders etc. inside the same family
        if cls[0] == "capsule machine" and re.search(r"k-?cup", title, re.I):
            return CLASS_BY_NAME["single serve"]
        return cls
    accessory = t in {"", "accessories"}
    for c in CLASSES:
        if accessory and c[0] in {"espresso machine", "super automatic", "capsule machine",
                                  "portable espresso", "single serve"}:
            continue
        if re.search(c[1], title, re.I):
            return c
    return CLASSES[-1]


def compat_models(title: str) -> list[str]:
    """Models an accessory fits: the machine model numbers its title mentions."""
    return list(OrderedDict.fromkeys(x.upper() for x in re.findall(r"\b[HG]\d{1,2}[A-Z]?\b", title, re.I)))


def kw_display(kw: str) -> str:
    return " ".join(ACRONYMS.get(w, w) for w in kw.split())


def find_model(title: str) -> str:
    m = MODEL_RE.search(title)
    return clean_ws(m.group(1)).upper().replace("MINI", "mini").replace("PLUS", "Plus") \
        .replace("LITE", "Lite").replace("MAX", "Max").replace("PRO", "Pro").replace("TOUCH", "Touch") if m else ""


def find_specs(title: str, description: str) -> list[str]:
    hay = f"{title} {strip_html(description)[:1500]}"
    specs: list[str] = []
    for pat, fmt in SPEC_PATTERNS:
        m = re.search(pat, hay, re.I)
        if m:
            s = fmt(m)
            if s not in specs:
                specs.append(s)
    if "51/58mm" in specs:
        specs = [x for x in specs if x not in ("51mm", "58mm")]
    return specs


def candidate_keywords(cls: tuple, title: str, brand: str, model: str) -> list[str]:
    hay = title.lower()
    out = []
    for kw in cls[3]:
        guard = KEYWORD_GUARDS.get(kw)
        if guard and not re.search(guard, hay, re.I):
            continue
        out.append(kw)
    if brand and model:
        out.append(f"{brand} {model}".lower())
        out.append(f"{brand} {model} {cls[0]}".lower())
    elif brand:
        out.append(f"{brand} {cls[0]}".lower())
    return list(OrderedDict.fromkeys(out))


# ---------------------------------------------------------------------------
# Keywords Everywhere
# ---------------------------------------------------------------------------
class KeywordsEverywhere:
    def __init__(self, api_key: str | None, cache_path: Path, country: str, currency: str,
                 dry_run: bool = False):
        self.key = api_key
        self.country = country
        self.currency = currency
        self.cache_path = cache_path
        self.dry_run = dry_run
        self.cache = json.loads(cache_path.read_text()) if cache_path.exists() else {}
        self.credits_left = None

    @property
    def enabled(self) -> bool:
        return bool(self.key)

    def _ck(self, kw: str) -> str:
        return f"{self.country}|{kw.lower()}"

    def lookup(self, keywords: list[str]) -> dict:
        """Volume/CPC/competition for each keyword; cached so credits are spent once."""
        keywords = list(OrderedDict.fromkeys(k.lower() for k in keywords))
        missing = [k for k in keywords if self._ck(k) not in self.cache]
        if missing and self.enabled:
            if self.dry_run:
                print(f"[keywords] dry run: would spend {len(missing)} credits", file=sys.stderr)
            else:
                import requests
                for i in range(0, len(missing), 100):
                    batch = missing[i:i + 100]
                    r = requests.post(
                        f"{KE_URL}/get_keyword_data",
                        headers={"Authorization": f"Bearer {self.key}", "Accept": "application/json"},
                        data={"kw[]": batch, "country": self.country, "currency": self.currency,
                              "dataSource": "gkp"},
                        timeout=60,
                    )
                    if r.status_code != 200:
                        raise SystemExit(f"Keywords Everywhere error {r.status_code}: {r.text[:300]}")
                    payload = r.json()
                    self.credits_left = payload.get("credits", self.credits_left)
                    got = {d["keyword"].lower(): d for d in payload.get("data", [])}
                    for k in batch:
                        d = got.get(k, {})
                        self.cache[self._ck(k)] = {
                            "vol": int(d.get("vol") or 0),
                            "cpc": float((d.get("cpc") or {}).get("value") or 0),
                            "competition": float(d.get("competition") or 0),
                            "trend": [t.get("value") for t in d.get("trend") or []],
                        }
                    self.save()
                    time.sleep(0.5)
        return {k: self.cache.get(self._ck(k)) for k in keywords}

    def related(self, seed: str, num: int = 10) -> list[str]:
        """Related keyword ideas (2 credits per result). Cached per seed."""
        ck = f"related|{seed.lower()}|{num}"
        if ck in self.cache:
            return self.cache[ck]
        if not self.enabled or self.dry_run:
            return []
        import requests
        r = requests.post(f"{KE_URL}/get_related_keywords",
                          headers={"Authorization": f"Bearer {self.key}", "Accept": "application/json"},
                          data={"keyword": seed, "num": num}, timeout=60)
        if r.status_code != 200:
            raise SystemExit(f"Keywords Everywhere error {r.status_code}: {r.text[:300]}")
        self.cache[ck] = [k.lower() for k in r.json().get("data", [])]
        self.save()
        return self.cache[ck]

    def save(self):
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path.write_text(json.dumps(self.cache, indent=1))


# A young store can't rank for the biggest head terms ("espresso machine", 368k/mo
# in the US), so volume above this counts for less and less. Keeps listings on
# phrases they can realistically win.
REACH_CAP = 20000


def score_keyword(kw: str, data: dict | None, brand_model: str, used: int = 0) -> float:
    """Prefer reachable volume, discount heavy competition, prefer buyer-intent phrasing.

    `used` is how many listings already target this keyword as their primary: each one
    halves the score so similar products spread over different searches instead of
    competing with each other for the same one.
    """
    if not data:
        return 0.0
    vol, comp, cpc = data["vol"], data["competition"], data["cpc"]
    reach = vol if vol <= REACH_CAP else REACH_CAP * (REACH_CAP / vol) ** 0.25
    s = reach * (1.15 - 0.6 * comp) * 0.5 ** used
    if cpc >= 0.5:  # advertisers pay for it: commercial intent
        s *= 1.15
    if brand_model and kw.startswith(brand_model):
        s *= 0.6  # brand+model searchers find us anyway; keep it as a secondary
    return s


# ---------------------------------------------------------------------------
# GA4
# ---------------------------------------------------------------------------
def ga4_product_stats(property_id: str, days: int) -> dict:
    """Per-product numbers from GA4: item views, add-to-carts, purchases, revenue
    (keyed by item name) and organic landing sessions (keyed by product handle)."""
    try:
        from google.analytics.data_v1beta import BetaAnalyticsDataClient
        from google.analytics.data_v1beta.types import (DateRange, Dimension, Filter,
                                                        FilterExpression, Metric, RunReportRequest)
    except ImportError:
        raise SystemExit("GA4 needs: pip install google-analytics-data")

    raw = load_service_account_json()
    if raw:
        from google.oauth2 import service_account
        creds = service_account.Credentials.from_service_account_info(
            json.loads(raw), scopes=["https://www.googleapis.com/auth/analytics.readonly"])
        client = BetaAnalyticsDataClient(credentials=creds)
    else:
        client = BetaAnalyticsDataClient()  # GOOGLE_APPLICATION_CREDENTIALS
    prop = f"properties/{property_id}"
    dr = [DateRange(start_date=f"{days}daysAgo", end_date="yesterday")]

    items: dict = {}
    rep = client.run_report(RunReportRequest(
        property=prop, date_ranges=dr, limit=10000,
        dimensions=[Dimension(name="itemName")],
        metrics=[Metric(name="itemsViewed"), Metric(name="itemsAddedToCart"),
                 Metric(name="itemsPurchased"), Metric(name="itemRevenue")]))
    for row in rep.rows:
        name = row.dimension_values[0].value
        v = [float(x.value or 0) for x in row.metric_values]
        items[norm_name(name)] = {"views": v[0], "carts": v[1], "purchases": v[2], "revenue": v[3]}

    pages: dict = {}
    rep = client.run_report(RunReportRequest(
        property=prop, date_ranges=dr, limit=10000,
        dimensions=[Dimension(name="landingPage"), Dimension(name="sessionDefaultChannelGroup")],
        metrics=[Metric(name="sessions"), Metric(name="engagementRate")],
        dimension_filter=FilterExpression(filter=Filter(
            field_name="landingPage",
            string_filter=Filter.StringFilter(match_type=Filter.StringFilter.MatchType.CONTAINS,
                                              value="/products/")))))
    for row in rep.rows:
        path, channel = (d.value for d in row.dimension_values)
        m = re.search(r"/products/([^/?#]+)", path)
        if not m:
            continue
        h = m.group(1).lower()
        p = pages.setdefault(h, {"sessions": 0.0, "organic_sessions": 0.0})
        sessions = float(row.metric_values[0].value or 0)
        p["sessions"] += sessions
        if channel == "Organic Search":
            p["organic_sessions"] += sessions
    return {"items": items, "pages": pages}


def load_service_account_json() -> str | None:
    """Service account JSON from GA4_SERVICE_ACCOUNT_JSON or, if that is unset or not
    valid JSON (some settings boxes mangle it), from GA4_SERVICE_ACCOUNT_B64."""
    raw = (os.environ.get("GA4_SERVICE_ACCOUNT_JSON") or "").strip()
    if raw:
        try:
            json.loads(raw)
            return raw
        except ValueError:
            print("[ga4] GA4_SERVICE_ACCOUNT_JSON is not valid JSON, trying GA4_SERVICE_ACCOUNT_B64",
                  file=sys.stderr)
    b64 = "".join((os.environ.get("GA4_SERVICE_ACCOUNT_B64") or "").split())
    if not b64:
        return None
    import base64
    try:
        raw = base64.b64decode(b64, validate=True).decode("utf-8")
        json.loads(raw)
    except Exception:
        raise SystemExit("GA4_SERVICE_ACCOUNT_B64 is not base64 of a service account JSON file. "
                         "Make it with: base64 -w0 key.json  (macOS: base64 -i key.json)")
    return raw


def norm_name(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


# ---------------------------------------------------------------------------
# Building the listing
# ---------------------------------------------------------------------------
def build_seo_title(primary: str, brand: str, model: str, specs: list[str]) -> str:
    head = kw_title(primary)
    bm = clean_ws(f"{brand} {model}")
    options = []
    if bm and bm.lower() not in primary.lower():
        options.append(f"{bm} {head} | {STORE_NAME}")
        options.append(f"{bm} {head}" + (f", {specs[0]}" if specs else ""))
        options.append(f"{bm} {head}")
    options.append(f"{head} | {STORE_NAME}")
    options.append(head)
    for o in options:
        if len(o) <= 60:
            return o
    return fit(options[-1], 60)


def build_meta(primary: str, brand: str, model: str, specs: list[str], hook: str,
               price: str, cta: str) -> str:
    bm = clean_ws(f"{brand} {model}")
    lead = f"{hook} with the {bm} {kw_display(primary)}." if bm else f"{hook}: {kw_display(primary)}."
    spec = ", ".join(specs[:3])
    parts = [lead]
    if spec:
        parts.append(spec + ".")
    if price:
        parts.append(f"${price}.")
    parts.append(cta)
    text = " ".join(parts)
    while len(text) > 155 and len(parts) > 2:
        parts.pop(-2 if parts[-2] != lead else 1)
        text = " ".join(parts)
    return fit(text, 155)


def build_title(brand: str, model: str, primary: str, specs: list[str], compat: list[str]) -> str:
    """On-page product title, <= 70 characters.
    Machines: Brand Model Keyword – spec, spec.  Accessories: Brand Keyword – spec, for H10A H13."""
    base = clean_ws(f"{brand} {model} {kw_title(primary)}")
    tail_c = f"for {' & '.join(compat[:3])}" if compat else ""
    for n in (2, 1, 0):
        bits = specs[:n] + ([tail_c] if tail_c else [])
        t = base + (" – " + ", ".join(bits) if bits else "")
        if len(t) <= 70:
            return t
    return fit(base, 70)


def price_tags(price: float) -> list[str]:
    tags = []
    if 0 < price <= 25:
        tags += ["under-25", "stocking-stuffer"]
    if 0 < price <= 50:
        tags.append("gifts-under-50")
    elif price <= 100:
        tags.append("gifts-under-100")
    if 0 < price <= 60:
        tags.append("gift-for-coffee-lovers")
    return tags


def fallback_description(primary: str, brand: str, model: str, hook: str, specs: list[str]) -> str:
    """Minimal factual block used only when the listing has no description at all.
    Flagged NEEDS COPY in the report: replace it with real copy (copy.json)."""
    bm = clean_ws(f"{brand} {model}")
    lis = "".join(f"<li>{html.escape(s)}</li>" for s in specs)
    return (f"<h2>{html.escape(hook)}</h2>"
            f"<p>The {html.escape(bm)} {html.escape(kw_display(primary))}.</p>"
            + (f"<ul>{lis}</ul>" if lis else ""))


def audit(p: dict, title: str, desc_text: str, handle: str, images: int, tags: str, ptype: str) -> list[str]:
    issues = []
    if len(title) > 70:
        issues.append(f"original title too long ({len(title)} chars)")
    if len(title) < 15:
        issues.append("original title too short / not descriptive")
    if len(desc_text) < 50:
        issues.append("NEEDS COPY: description empty")
    elif len(desc_text) < 300:
        issues.append("thin description (<300 chars)")
    if re.search(r"\b(\w+)\s+\1\b", desc_text, re.I) and "description description" in desc_text.lower():
        issues.append("duplicate 'Description Description' text")
    if len(handle) > 60:
        issues.append(f"long URL handle ({len(handle)} chars)")
    if images < 3:
        issues.append(f"only {images} image(s)")
    if not tags.strip():
        issues.append("no tags")
    if not ptype.strip():
        issues.append("no product type")
    if p["cls"][0] == "coffee accessory":
        issues.append("UNCLASSIFIED: check the product and write its keywords by hand")
    if re.search(r"220\s?-?\s?240\s?v", desc_text, re.I):
        issues.append("CHECK VOLTAGE: description says 220-240V (US needs 110-120V)")
    return issues


def clean_description(desc: str) -> str:
    d = re.sub(r"(<(div|p)>\s*(<br\s*/?>)?\s*</\2>\s*)+", "", desc or "", flags=re.I)
    d = re.sub(r"\bDescription\s+Description\b", "", d)
    return d.strip()


def qualifier(p: dict, taken: set) -> str:
    """A short word or two that tells this product apart from same-named siblings."""
    options = list(p.get("specs_used") or [])
    if p.get("compat"):
        options.append("for " + " & ".join(p["compat"][:2]))
    generic = set(re.findall(r"[a-z]+", (p["primary"] + " " + p["cls"][0] + " " + p["brand"]).lower()))
    generic |= {"coffee", "espresso", "machine", "tool", "with", "for", "and", "the", "high", "quality",
                "digital", "electronic", "portable", "professional"}
    words = [w for w in re.findall(r"\b[A-Za-z][A-Za-z&-]{2,}\b", p["title"]) if w.lower() not in generic]
    if words:
        options.append(" ".join(words[:2]).title())
    for o in options:
        if o and o not in taken:
            return o
    return ""


def dedupe_titles(plan: dict, report: list, c_title: str, c_seo_t: str):
    """Two products with the same title or SEO title compete with each other in search.
    Add a distinguishing spec, compatible model or name word to each clash."""
    by_handle = {r["handle"]: r for r in report}
    for key, col, limit in (("seo_title", c_seo_t, 60), ("new_title", c_title, 70)):
        groups: dict = {}
        for h, p in plan.items():
            if "row" in p and not p["manual"]:
                groups.setdefault(p[key].lower(), []).append(h)
        for hs in groups.values():
            if len(hs) < 2:
                continue
            taken: set = set()
            for h in hs:
                p = plan[h]
                q = qualifier(p, taken)
                taken.add(q)
                base = p[key].replace(f" | {STORE_NAME}", "").split(" – ")[0]
                new = f"{base} – {q}" if q else base
                if key == "seo_title" and len(new) + len(STORE_NAME) + 3 <= limit:
                    new += f" | {STORE_NAME}"
                new = fit(new, limit)
                p[key] = new
                if col:
                    p["row"][col] = new
                by_handle[h][key] = new
        seen: dict = {}
        for h, p in plan.items():
            if "row" in p:
                seen.setdefault(p[key].lower(), []).append(h)
        for hs in seen.values():
            if len(hs) > 1:
                for h in hs:
                    by_handle[h]["issues"] = "; ".join(filter(None, [by_handle[h]["issues"],
                                                                     f"duplicate {key.replace('_', ' ')}"]))


# ---------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv", help="Shopify product CSV to optimize")
    ap.add_argument("-o", "--out", help="output CSV (default: <input>_seo.csv)")
    ap.add_argument("--copy", help="JSON of hand-written copy per handle: "
                                   "{handle: {title, description_html, seo_title, seo_description, tags, alt}}")
    ap.add_argument("--country", default="us")
    ap.add_argument("--currency", default="usd")
    ap.add_argument("--related", type=int, default=0,
                    help="also fetch N related keyword ideas per product class (2 credits each)")
    ap.add_argument("--dry-run", action="store_true", help="show the credit cost, spend nothing")
    ap.add_argument("--ga4-days", type=int, default=90)
    ap.add_argument("--no-ga4", action="store_true")
    ap.add_argument("--rewrite-titles", action="store_true",
                    help="replace product titles with Brand Model Keyword – specs (<=70 chars)")
    ap.add_argument("--rewrite-handles", action="store_true",
                    help="shorten URL handles. Only for products NOT yet live: a new handle on a "
                         "live product breaks links unless you add a URL redirect")
    ap.add_argument("--cta", default=f"Shop at {STORE_NAME}.")
    ap.add_argument("--cache", default=str(Path(__file__).with_name(".cache") / "keywords.json"))
    args = ap.parse_args(argv)

    src = Path(args.csv)
    out = Path(args.out) if args.out else src.with_name(src.stem + "_seo.csv")
    report_path = out.with_name(out.stem + "_report.csv")
    copy = json.loads(Path(args.copy).read_text()) if args.copy else {}

    with src.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        fields = reader.fieldnames
        rows = list(reader)

    col = {k.lower(): k for k in fields}
    C = lambda name: col.get(name.lower())  # noqa: E731
    c_title, c_handle, c_desc = C("Title"), C("URL handle") or C("Handle"), C("Description") or C("Body (HTML)")
    c_vendor, c_type, c_tags = C("Vendor"), C("Type"), C("Tags")
    c_price, c_alt, c_img = C("Price") or C("Variant Price"), C("Image alt text"), C("Product image URL") or C("Image Src")
    c_seo_t, c_seo_d = C("SEO title"), C("SEO description")

    # group rows by product
    products: "OrderedDict[str, list[dict]]" = OrderedDict()
    for r in rows:
        products.setdefault(r[c_handle], []).append(r)

    # 1. classify + candidate keywords
    plan = {}
    for handle, prow in products.items():
        head = prow[0]
        title = clean_ws(head[c_title])
        brand = clean_ws(head.get(c_vendor, ""))
        cls = classify(title, head.get(c_type, ""))
        model = find_model(title) if cls[0] in MACHINE_CLASSES else ""
        plan[handle] = dict(title=title, brand=brand, model=model, cls=cls,
                            compat=compat_models(title) if cls[0] not in MACHINE_CLASSES else [],
                            specs=find_specs(title, head.get(c_desc, "")),
                            cands=candidate_keywords(cls, title, brand, model))

    # 2. keyword data
    ke = KeywordsEverywhere(os.environ.get("KEYWORDS_EVERYWHERE_API_KEY"), Path(args.cache),
                            args.country, args.currency, args.dry_run)
    if ke.enabled and args.related:
        for cname in sorted({p["cls"][0] for p in plan.values()}):
            extra = ke.related(CLASS_BY_NAME[cname][3][0], args.related)
            for p in plan.values():
                if p["cls"][0] == cname:
                    p["cands"] += [k for k in extra if k not in p["cands"]]
    all_kws = sorted({k for p in plan.values() for k in p["cands"]})
    kdata = ke.lookup(all_kws) if ke.enabled else {}
    if ke.enabled:
        uncached = sum(1 for k in all_kws if not kdata.get(k))
        print(f"[keywords] {len(all_kws)} keywords, {uncached} without data, "
              f"credits left: {ke.credits_left}", file=sys.stderr)
    else:
        print("[keywords] KEYWORDS_EVERYWHERE_API_KEY not set: using the built-in keyword order",
              file=sys.stderr)
    if args.dry_run:
        return

    # 3. GA4
    ga = {"items": {}, "pages": {}}
    if not args.no_ga4 and os.environ.get("GA4_PROPERTY_ID"):
        ga = ga4_product_stats(os.environ["GA4_PROPERTY_ID"], args.ga4_days)
        print(f"[ga4] {len(ga['items'])} items, {len(ga['pages'])} product landing pages",
              file=sys.stderr)
    else:
        print("[ga4] GA4_PROPERTY_ID not set: skipping performance data", file=sys.stderr)

    # 4. rewrite
    report = []
    primary_uses: Counter = Counter()
    for handle, prow in products.items():
        p = plan[handle]
        head = prow[0]
        cls, brand, model, specs = p["cls"], p["brand"], p["model"], p["specs"]
        bm = clean_ws(f"{brand} {model}").lower()
        if kdata:
            ranked = sorted(p["cands"], key=lambda k: score_keyword(k, kdata.get(k), bm, primary_uses[k]),
                            reverse=True)
        else:
            ranked = p["cands"]
        generic = [k for k in ranked if not (bm and k.startswith(bm))] or ranked
        primary = generic[0]
        primary_uses[primary] += 1
        secondary = [k for k in ranked if k != primary][:4]
        specs = [x for x in specs if x.lower() not in primary and not
                 (x == "Built-in Grinder" and "grinder" in primary)]
        try:
            price = float(head.get(c_price) or 0)
        except ValueError:
            price = 0.0
        price_s = f"{price:.2f}" if price else ""
        manual = copy.get(handle, {})

        desc_html = clean_description(head.get(c_desc, ""))
        desc_text = strip_html(desc_html)
        images = sum(1 for r in prow if r.get(c_img))
        issues = audit(p, p["title"], desc_text, handle, images, head.get(c_tags, ""), head.get(c_type, ""))

        new_title = manual.get("title") or (
            build_title(brand, model, primary, specs, p["compat"]) if args.rewrite_titles else p["title"])
        seo_title = manual.get("seo_title") or build_seo_title(primary, brand, model, specs)
        seo_desc = manual.get("seo_description") or build_meta(primary, brand, model, specs, cls[4],
                                                               price_s, args.cta)
        if manual.get("description_html"):
            new_desc = manual["description_html"]
            issues = [i for i in issues if "description" not in i.lower() and "COPY" not in i]
        elif len(desc_text) < 50:
            new_desc = fallback_description(primary, brand, model, cls[4], specs)
        else:
            new_desc = desc_html
        old_tags = [t.strip() for t in (head.get(c_tags) or "").split(",") if t.strip()]
        tags = list(OrderedDict.fromkeys(
            [t.lower() for t in old_tags] + [cls[0], primary] + secondary[:2]
            + ([brand.lower()] if brand else []) + ([model.lower()] if model else [])
            + price_tags(price) + manual.get("tags", [])))
        new_type = head.get(c_type) or cls[2]
        if new_type.lower() in {"accessories", "grinder", "electronic scale"} or new_type != new_type.strip():
            new_type = cls[2]
        new_handle = slugify(f"{brand} {model} {primary}" if model else f"{brand} {primary}") \
            if args.rewrite_handles else handle
        alt_base = manual.get("alt") or clean_ws(f"{brand} {model} {kw_display(primary)}")

        p.update(new_title=new_title, seo_title=seo_title, manual=bool(manual), primary=primary,
                 specs_used=specs)
        img_n = 0
        for i, r in enumerate(prow):
            r[c_handle] = new_handle
            if r.get(c_img) and c_alt:
                img_n += 1
                r[c_alt] = alt_base if img_n == 1 else f"{alt_base}, view {img_n}"
            if i == 0:
                r[c_title] = new_title
                if c_desc:
                    r[c_desc] = new_desc
                if c_tags:
                    r[c_tags] = ", ".join(tags)
                if c_type:
                    r[c_type] = new_type
                if c_seo_t:
                    r[c_seo_t] = seo_title
                p["row"] = r
                if c_seo_d:
                    r[c_seo_d] = seo_desc

        # performance + priority
        item = ga["items"].get(norm_name(p["title"]), {})
        page = ga["pages"].get(handle.lower(), {})
        views, carts = item.get("views", 0), item.get("carts", 0)
        cart_rate = carts / views if views else None
        vol = (kdata.get(primary) or {}).get("vol", 0) if kdata else None
        if views >= 50 and cart_rate is not None and cart_rate < 0.04:
            issues.append(f"CONVERSION: {views:.0f} views but {cart_rate:.1%} add-to-cart")
        if ga["pages"] and vol and vol >= 1000 and page.get("organic_sessions", 0) < 5:
            issues.append("SEO OPPORTUNITY: high-volume keyword, almost no organic traffic")
        priority = (len([i for i in issues if i.isupper() or i.split(":")[0].isupper()]) * 3
                    + len(issues) + (min(vol, 20000) / 2000 if vol else 0) + views / 100
                    + (3 if 20 <= price <= 60 else 0))
        report.append(OrderedDict(
            handle=handle, new_handle=new_handle, title=p["title"], new_title=new_title,
            product_class=cls[0], primary_keyword=primary,
            primary_volume=vol if vol is not None else "",
            primary_cpc=(kdata.get(primary) or {}).get("cpc", "") if kdata else "",
            primary_competition=(kdata.get(primary) or {}).get("competition", "") if kdata else "",
            secondary_keywords="; ".join(
                f"{k} ({kdata[k]['vol']})" if kdata and kdata.get(k) else k for k in secondary),
            seo_title=seo_title, seo_description=seo_desc, price=price_s,
            ga4_item_views=views or "", ga4_add_to_cart_rate=f"{cart_rate:.1%}" if cart_rate is not None else "",
            ga4_purchases=item.get("purchases", ""), ga4_revenue=item.get("revenue", ""),
            ga4_organic_sessions=page.get("organic_sessions", ""),
            hand_written_copy="yes" if manual else "",
            issues="; ".join(issues), priority=round(priority, 1)))

    dedupe_titles(plan, report, c_title, c_seo_t)

    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for prow in products.values():
            w.writerows(prow)
    report.sort(key=lambda r: -r["priority"])
    with report_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(report[0].keys()))
        w.writeheader()
        w.writerows(report)
    print(f"wrote {out} ({len(products)} products) and {report_path}", file=sys.stderr)


if __name__ == "__main__":
    main()
