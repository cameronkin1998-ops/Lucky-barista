# SEO optimizer for Shopify product CSVs

Takes a Shopify product import CSV (for example from `tools/product-scraper`) and makes every
listing search- and conversion-ready before it goes live:

| Field | What it does |
| --- | --- |
| **SEO title** (≤60 chars) | Leads with the best keyword for the product, then brand + model |
| **SEO description** (≤155 chars) | Benefit hook + keyword + key specs + price + call to action |
| **Tags** | Product class, top keywords, brand, model and gift/price tags (`gifts-under-50`, `stocking-stuffer`) for collections and filters |
| **Type** | Cleaned up and filled in where the supplier left it blank |
| **Image alt text** | Unique, keyword-rich alt text on every image |
| **Title** (`--rewrite-titles`) | `Brand Model Keyword – spec, spec` (≤70 chars) for machines, `Brand Keyword – spec, for H10A` for accessories |
| **URL handle** (`--rewrite-handles`) | Short keyword handle. **New products only**: changing a live product's handle breaks links unless you add a redirect |
| **Description** | Strips empty supplier markup and "Description Description" junk. Products with no description get a short factual block and are flagged `NEEDS COPY` |

It also writes a **report** (`<out>_report.csv`), sorted by priority, with each product's chosen
keyword, search volume, CPC, competition, GA4 numbers and every problem found.

## Data sources (both optional)

| Source | Used for | Set up |
| --- | --- | --- |
| **Keywords Everywhere API** | Picks the keyword with the best volume vs. competition for each product | `KEYWORDS_EVERYWHERE_API_KEY`. Costs 1 credit per keyword (~250 for the 91-product HiBREW file). Results are cached in `.cache/keywords.json`, so re-runs are free |
| **GA4 Data API** | Flags products with views but few add-to-carts (fix the page), and high-volume keywords with no organic traffic (fix the SEO) | `GA4_PROPERTY_ID` + a read-only service account: `GA4_SERVICE_ACCOUNT_JSON` (the JSON itself), `GA4_SERVICE_ACCOUNT_B64` (the JSON base64-encoded, for settings boxes that reject raw JSON) or `GOOGLE_APPLICATION_CREDENTIALS` (path to it) |

GA4 setup: Google Cloud console → enable **Google Analytics Data API** → create a service account →
Keys → add JSON key. Then in GA4 → Admin → Property access management → add the service account's
email as **Viewer**. Property ID is in GA4 → Admin → Property details.

Without either key the script still audits everything and uses its built-in keyword order.

## Use

```bash
pip install -r requirements.txt

# see what the keyword lookup will cost, spend nothing
python seo_optimize.py ../product-scraper/products_import.csv --dry-run

# optimize: new CSV + report
python seo_optimize.py products_import.csv --rewrite-titles --copy copy/hibrew.json

# products not live yet: also shorten handles
python seo_optimize.py products_import.csv --rewrite-titles --rewrite-handles
```

Other options: `--related N` (pull N related keyword ideas per product class, 2 credits each),
`--country us`, `--ga4-days 90`, `--cta "Free shipping over $45."`.

## Hand-written copy (`--copy`)

Templates get the SEO basics right, but the best-selling listings deserve real copy. Put it in a
JSON file keyed by handle; anything set there wins over the generated fields:

```json
{
  "hibrew-m3a": {
    "title": "...", "seo_title": "...", "seo_description": "...",
    "description_html": "<p>...</p>", "alt": "...", "tags": ["cold foam maker"]
  }
}
```

`copy/hibrew.json` has the first five (M3A, M4A, M1A frothers, 0.1g coffee scale, Master WDT tool).

## Copy rules used

- Lead with the outcome, not the spec ("Skip the $6.50 latte"), then scannable bullets, then specs.
- Only state facts from the supplier's spec sheet. No invented ratings, policies or claims.
- One primary keyword per product, in the SEO title, first sentence, and first image's alt text.
- Impulse-priced items (under $60) get gift framing and gift tags.
